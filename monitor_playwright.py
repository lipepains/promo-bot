# monitor_playwright.py
import os, json, time, re
from pathlib import Path
from dotenv import load_dotenv
# Carrega o .env ao lado do arquivo .py
load_dotenv(dotenv_path=Path(__file__).with_name('.env'))
HEADLESS = os.getenv("HEADLESS", "False").lower() == "true"
import requests
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout, Error as PWError

load_dotenv()

load_dotenv(dotenv_path=Path(__file__).with_name(".env"))

TELEGRAM_TOKEN   = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
KEYWORD          = os.getenv("KEYWORD", "bug").lower()
PAUSE_SECONDS    = int(os.getenv("PAUSE_SECONDS", 120))
HEADLESS         = os.getenv("HEADLESS", "True").lower() == "true"


PROFILE_DIR = Path(__file__).with_name("pw_profile")
ACCOUNTS_FILE = "accounts.txt"
STATE_FILE = "state.json"
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

def load_accounts():
    return [l.strip().lstrip("@") for l in Path(ACCOUNTS_FILE).read_text(encoding="utf-8").splitlines() if l.strip()]

# ---- Controle de últimos 10 vistos por conta ----
SEEN_LIMIT = 10  # quantos tweets recentes manter por conta

def _normalize_state_entry(entry):
    """Compat: se o state antigo era string (last_seen), converte para dict padrão."""
    if entry is None:
        return {"recent": []}
    if isinstance(entry, str):
        return {"recent": [entry]}
    if isinstance(entry, dict):
        entry.setdefault("recent", [])
        return entry
    return {"recent": []}

def get_recent_set(state, user):
    """
    Retorna um set com os últimos ids vistos (até SEEN_LIMIT) para a conta.
    Inclui o antigo 'last_seen' se vier de versões anteriores.
    """
    entry = _normalize_state_entry(state.get(user))
    return set(entry.get("recent", [])[:SEEN_LIMIT])

def update_recent(state, user, new_ids):
    """
    Atualiza a lista de últimos ids vistos (ordem: mais novo → mais antigo),
    limitando a SEEN_LIMIT. new_ids deve vir em ordem mais novo → mais antigo.
    """
    entry = _normalize_state_entry(state.get(user))
    recent = entry.get("recent", [])
    merged = []
    # coloca ids novos na frente (sem duplicar)
    for tid in new_ids:
        if tid not in merged:
            merged.append(tid)
    # completa com os que já havia, até completar o limite
    for tid in recent:
        if tid not in merged:
            merged.append(tid)
    entry["recent"] = merged[:SEEN_LIMIT]
    state[user] = entry
    save_state(state)

def load_state():
    if Path(STATE_FILE).exists():
        try:
            return json.loads(Path(STATE_FILE).read_text(encoding="utf-8"))
        except:
            return {}
    return {}

def save_state(state):
    Path(STATE_FILE).write_text(json.dumps(state, indent=2), encoding="utf-8")

def send_telegram(text: str):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("⚠️ TELEGRAM_TOKEN/CHAT_ID não configurados.")
        return
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    try:
        r = requests.post(TELEGRAM_API, data=payload, timeout=20)
        if r.status_code != 200:
            print("❌ Telegram:", r.status_code, r.text[:200])
        else:
            print("✅ Telegram enviado.")
    except Exception as e:
        print("❌ Erro Telegram:", e)

def extract_tweets_from_dom(page):
    tweets = []
    articles = page.locator("article")
    count = min(articles.count(), 50)
    for i in range(count):
        a = articles.nth(i)
        try:
            link = a.locator('a[href*="/status/"]').first
            href = link.get_attribute("href")
            if not href:
                continue
            m = re.search(r"/status/(\d+)", href)
            if not m:
                continue
            tid = m.group(1)
            text = a.inner_text().strip()
            url = href if href.startswith("http") else f"https://x.com{href}"
            tweets.append((tid, url, text))
        except Exception:
            continue
    return tweets

def crawl_user_timeline(page, user):
    url = f"https://x.com/{user}"
    print(f"🌐 Abrindo @{user} → {url}")
    page.goto(url, wait_until="domcontentloaded", timeout=90000)

    # às vezes o X mostra popups – tente fechar se aparecer
    try:
        page.locator('div[role="dialog"] button:has-text("Fechar"), div[role="button"][aria-label="Fechar"]').first.click(timeout=3000)
    except PWTimeout:
        pass
    except PWError:
        pass

    # espera artigos
    page.wait_for_selector("article", timeout=30000)

    # rolar para carregar mais
    for _ in range(6):
        page.mouse.wheel(0, 1800)
        page.wait_for_timeout(1200)

    return extract_tweets_from_dom(page)

def launch_context(p):
    """
    Abre o contexto usando o **Google Chrome** (não Chromium) com perfil persistente.
    - channel="chrome" força o executável do Chrome instalado.
    - usa PROFILE_DIR para reaproveitar a sessão (login).
    """
    return p.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE_DIR),
        channel="chrome",                 # <-- Chrome real
        headless=HEADLESS,               # deixe False para ver, True para background
        viewport={"width": 1366, "height": 800},
        args=[
            "--disable-blink-features=AutomationControlled",
            "--start-maximized",
            "--disable-dev-shm-usage",
            "--no-sandbox",
        ],
    )

def main():
    """
    Loop principal:
    - Usa Chrome com perfil persistente (launch_context)
    - Abre uma ÚNICA aba por vez (fecha e reabre a cada conta)
    - Para cada conta:
        * lê SOMENTE as 10 postagens mais recentes
        * percorre do mais novo -> mais antigo
        * SE encontrar um tweet que já estava entre os últimos 10 vistos, PARA e vai para a próxima conta
        * envia alerta se achar a KEYWORD
        * atualiza state.json mantendo no máximo 10 últimos IDs vistos por conta
    """
    accounts = load_accounts()
    if not accounts:
        print("Adicione usuários em accounts.txt (um por linha).")
        return
    if not Path(PROFILE_DIR).exists():
        print("⚠️ Sessão não encontrada. Rode primeiro: python login_once.py")
        return

    state = load_state()

    with sync_playwright() as p:
        ctx = None
        page = None
        # anti-duplicata na MESMA execução (caso o DOM repinte o mesmo tweet)
        seen_now = {u: set() for u in accounts}

        def ensure_browser():
            nonlocal ctx
            # se já existe e está saudável, mantém
            if ctx and len(ctx.pages) > 0:
                try:
                    _ = ctx.pages[0].title()  # sanity check
                    return
                except PWError:
                    pass
            # recria contexto (Chrome real com perfil persistente)
            if ctx:
                try:
                    ctx.close()
                except:
                    pass
            ctx = launch_context(p)

        print("🚀 Monitor Playwright iniciado para:", accounts)

        while True:
            try:
                ensure_browser()

                for user in accounts:
                    try:
                        # fecha a aba anterior (se houver) e cria uma nova limpa
                        if page and not page.is_closed():
                            try:
                                page.close()
                            except:
                                pass
                        page = ctx.new_page()

                        # Carrega a timeline e COLETA
                        items = crawl_user_timeline(page, user)

                        # 1) Só as 10 mais recentes (items[0] é a mais nova)
                        recent_slice = items[:10]

                        # 2) conjunto dos últimos 10 vistos anteriormente (compatível com state antigo)
                        already_seen = get_recent_set(state, user)

                        # 3) percorre do mais novo -> mais antigo; PARA ao bater em um já visto
                        # --- Estatísticas da varredura ---
                        visited_now = []  # tweets novos analisados
                        alerts_sent = 0  # contagem de alertas enviados
                        stopped_by_repeat = False  # flag para indicar se parou por tweet repetido

                        for tid, url, text in recent_slice:
                            # Se já encontrou um tweet repetido (já visto), interrompe a leitura e vai pra próxima conta
                            if tid in already_seen:
                                stopped_by_repeat = True
                                print(
                                    f"⏭️  @{user}: encontrou tweet já visto ({tid}) nos 10 anteriores — interrompendo varredura desta conta.")
                                break

                            # Evita duplicata dentro da mesma execução
                            if tid in seen_now[user]:
                                continue

                            # Verifica se contém a palavra-chave
                            if KEYWORD in text.lower():
                                msg = (f"🚨 <b>BUG detectado</b>\n\n"
                                       f"Conta: @{user}\n"
                                       f"Link: {url}\n\n"
                                       f"📝 Trecho:\n{text[:800]}")
                                send_telegram(msg)
                                print(f"🔔 Alerta enviado (@{user}): {tid}")
                                alerts_sent += 1
                                seen_now[user].add(tid)

                            visited_now.append(tid)

                        # --- Atualização de estado ---
                        if visited_now:
                            update_recent(state, user, visited_now)
                        elif recent_slice:
                            update_recent(state, user, [recent_slice[0][0]])

                        # --- Log final da conta ---
                        print(f"✅ @{user}: analisados {len(visited_now)} tweets novos, {alerts_sent} alertas enviados."
                              f"{' (interrompeu ao encontrar repetido)' if stopped_by_repeat else ''}")
                        print("➡️  Indo para a próxima conta...\n")


                    except (PWError, PWTimeout) as e:
                        print(f"❌ Erro em @{user}:", e)
                        # força recriar o browser na próxima iteração
                        try:
                            ctx.close()
                        except:
                            pass
                        ctx = None
                        time.sleep(3)

                print(f"⏳ Aguardando {PAUSE_SECONDS}s…\n")
                time.sleep(PAUSE_SECONDS)

            except (PWError, PWTimeout) as e:
                print("💥 Erro no ciclo principal:", e, "→ reiniciando contexto…")
                try:
                    ctx.close()
                except:
                    pass
                ctx = None
                time.sleep(5)



if __name__ == "__main__":
    main()
