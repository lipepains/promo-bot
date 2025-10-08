"""
login_once.py
-------------
Abre um navegador persistente (pw_profile/) para você fazer login no X uma única vez.
Depois, o monitor_playwright.py pode reutilizar essa sessão local.
"""
from pathlib import Path
from playwright.sync_api import sync_playwright

PROFILE_DIR = Path(__file__).with_name("pw_profile")

def main():
    PROFILE_DIR.mkdir(exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,  # visível para você logar
            viewport={"width": 1366, "height": 800},
            args=[
                "--disable-blink-features=AutomationControlled",
                "--start-maximized",
            ],
        )
        page = ctx.new_page()
        page.goto("https://x.com/login", wait_until="domcontentloaded")
        print("\n👉 Faça login no X nesta janela. Depois de logado, FECHE a janela para salvar a sessão.\n")
        try:
            page.wait_for_event("close", timeout=0)  # fica até você fechar
        except Exception:
            pass
        ctx.close()

if __name__ == "__main__":
    main()
