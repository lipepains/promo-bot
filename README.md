# Promo Bot (Twitter/X → Telegram)


Monitor de contas do X (Twitter) em busca de uma palavra-chave (ex.: `bug`) e envio de alerta no Telegram.


## ✨ Funcionalidades
- Monitora múltiplas contas (definidas em `accounts.txt`)
- Procura por uma palavra-chave (via `KEYWORD` no `.env`) ou regex (opcional)
- Envia alerta no Telegram com link e trecho do tweet
- Evita duplicados salvando o último tweet lido por conta (`state.json`)
- Tenta fechar popups da UI do X e se auto-recupera em caso de erro


## 📦 Requisitos
- Python 3.9+
- Playwright e browsers (instalação guiada abaixo)


## 🔧 Instalação (Windows – local)
```powershell
# 1) Vá até a pasta do projeto
data "C:\\Users\\ACER\\PyCharmProjects\\promo_bot"


# 2) Crie/ative o venv (PowerShell)
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python -m venv venv
venv\\Scripts\\Activate.ps1


# 3) Instale dependências
python -m pip install -r requirements.txt
python -m playwright install chrome


# 4) Configure o .env
# Edite .env e preencha TELEGRAM_TOKEN/TELEGRAM_CHAT_ID/KEYWORD/PAUSE_SECONDS


# 5) Adicione contas em accounts.txt (um por linha, sem @)


# (Opcional) Faça login 1x localmente
python login_once.py


# 6) Rode o bot
python monitor_playwright.py