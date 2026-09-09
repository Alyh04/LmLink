# =============================================================================
# Téléchargeur Universel (LmLink) — image conteneur
#
# IMPORTANT :
#   L'application de bureau (Tkinter) est une interface graphique Windows qui
#   ne peut PAS afficher de fenêtre dans un conteneur Linux/Docker (Docker est
#   headless). Cette image fournit donc :
#     1. la variante LIGNE DE COMMANDE (headless) configurable via la commande
#        `python cli.py download|convert ...` ;
#     2. un environnement reproductible pour exécuter les tests / le lint dans
#        la CI et préparer un build.
#
#   Le fichier .exe Windows autonome est produit sur une machine Windows avec
#   le script `build_exe.ps1` (PyInstaller) — c'est lui qui rend l'application
#   "prête à l'emploi sur n'importe quel PC Windows".
# =============================================================================

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# Dépendances système : navigateur Playwright + outils de build/audio
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        libnss3 \
        libnspr4 \
        libatk1.0-0 \
        libatk-bridge2.0-0 \
        libcups2 \
        libdrm2 \
        libdbus-1-3 \
        libxkbcommon0 \
        libatspi2.0-0 \
        libxcomposite1 \
        libxdamage1 \
        libxfixes3 \
        libxrandr2 \
        libgbm1 \
        libpango-1.0-0 \
        libcairo2 \
        libasound2 \
        xdg-utils \
        fonts-liberation \
        ca-certificates \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dépendances Python
COPY requirements.txt requirements-dev.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt \
    && python -m pip install -r requirements-dev.txt

# Navigateur Chromium Playwright (pour l'extraction de flux HLS en ligne de commande)
RUN python -m playwright install chromium --with-deps \
    && python -m playwright install-deps chromium

# Code source de l'application
COPY . .

# la variante GUI ne peut pas tourner dans un conteneur : la commande par
# défaut affiche l'aide de la variante CLI.
CMD ["python", "cli.py", "--help"]
