# Dockerfile
# Imagem com Python + Playwright + browsers já instalados
FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy

WORKDIR /app
COPY . /app

RUN pip install --no-cache-dir -r requirements.txt

# Se precisar: RUN playwright install --with-deps chromium
CMD ["python", "monitor_playwright.py"]
