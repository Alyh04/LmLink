# Téléchargeur Universel (LmLink)

Application de bureau **Python / Tkinter** permettant de télécharger des vidéos
et de l'audio depuis de nombreuses plateformes (YouTube, TikTok, Facebook,
Instagram, X, sites de streaming…), de **convertir** des fichiers vidéo en MP3,
et de **détecter la tonalité (clé)** et le **BPM** d'une chanson.

> 🇫🇷 Interface en français · Disponible sur Windows.

---

## Sommaire

1. [Description du projet](#description-du-projet)
2. [Fonctionnalités](#fonctionnalités)
3. [Prérequis](#prérequis)
4. [Installation](#installation)
5. [Utilisation](#utilisation)
6. [Structure des dossiers](#structure-des-dossiers)
7. [Technologies utilisées](#technologies-utilisées)
8. [Commandes Git principales](#commandes-git-principales)
9. [Tests & Qualité de code](#tests--qualité-de-code)
10. [Intégration continue](#intégration-continue)

---

## Description du projet

**LmLink — Téléchargeur Universel** est un outil graphique qui centralise :

- le **téléchargement de vidéos** et d'audio depuis de nombreuses plateformes,
  y compris les sites de streaming protégés (extraction du flux HLS `.m3u8`
  via navigation réelle) ;
- la **conversion** de fichiers vidéo (`.mp4`, `.mkv`, …) en audio MP3 ;
- la **détection de la clé musicale** (majeure/mineure via l'algorithme de
  Krumhansl-Schmuckler) et du **BPM** d'un fichier audio/vidéo.

L'application contourne également certains blocages de fournisseurs d'accès à
Internet grâce à une résolution DNS alternative par **DoH** (DNS over HTTPS).

---

## Fonctionnalités

| Module | Fonctionnalités |
|--------|----------------|
| **Téléchargement** | Téléchargement multi-plateformes (yt-dlp), flux HLS des sites de streaming, résolution automatique des anciens liens French Stream `/123456-slug` vers le `?newsid=` actuel, choix **Vidéo (MP4)** ou **Audio MP3** avec qualité vidéo libre (240p, 1080p, 1440p…) et débit MP3 (128–320k), téléchargements multiples simultanés, progression en temps réel, vitesse, temps restant, pause/reprise des flux, gestion de la liste (supprimer, effacer les terminés) |
| **Conversion** | Conversion de tout fichier vidéo en MP3 (ffmpeg), choix du débit (128k–320k), suivi de progression par fichier |
| **Clé d'une chanson** | Détection de la tonalité majeure/mineure, affichage du BPM, visualisation du chromagramme, % de confiance |
| **Navigation (intégrée)** | Navigateur de test **intégré dans l'application** (quatrième onglet) : le Chromium persistant tourne en arrière-plan mais son affichage est rendu dans un panneau Tkinter via le protocole CDP — plus de fenêtre externe ni de nouvel onglet. Saisie d'URL, retour/avant/actualiser et interaction souris/clavier retransmise au navigateur. |

---

## Prérequis

- **Système** : Windows (l'interface Tkinter est disponible nativement).
- **Python** : 3.11 ou 3.12 recommandé (testé jusqu'à 3.14). *Tkinter est inclus.*
- **ffmpeg** : optionnel mais fortement recommandé (fusion audio/vidéo,
  conversion MP3). L'application tente de l'installer ou de le localiser
  automatiquement via `imageio-ffmpeg`.
- **Navigateur** : Chrome / Edge (pour les fonctionnalités de streaming et la
  connexion aux sites protégés via Playwright).

---

## Installation

### 1. Cloner le dépôt

```bash
git clone https://github.com/Alyh04/LmLink.git
cd LmLink
```

### 2. Créer un environnement virtuel (recommandé)

```bash
python -m venv venv
# Windows — activation :
venv\Scripts\activate
# Linux / macOS :
source venv/bin/activate
```

### 3. Installer les dépendances

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Installer le navigateur Playwright (bonus streaming)

```bash
playwright install chromium
```

### 5. Lancer l'application

```bash
python app.py
```

---

## Utilisation

1. **Onglet « Téléchargement »** : collez une URL, appuyez sur *Télécharger*.
   Le lien est analysé, puis téléchargé (pause/reprise possible).

2. **Onglet « Conversion MP4→MP3 »** : choisissez une vidéo, sélectionnez la
   qualité et lancez la conversion.

3. **Onglet « Clé d'une chanson »** : choisissez un fichier audio/vidéo et
   lancez l'analyse de la tonalité et du BPM.

4. **Onglet « Navigation »** : navigateur de test intégré. Saisissez une URL,
   cliquez sur *Aller* (ou Entrée) et naviguez : le site s'affiche **directement
   dans l'application**, sans ouvrir de fenêtre ni d'onglet externe. Les clics,
   le défilement et le clavier sont retransmis au navigateur persistant.

   Quand un téléchargement concerne un site de streaming, l'application ouvre
   la page dans cet onglet (case « Afficher le navigateur de test dans
   l'application » cochée) et lance automatiquement la lecture pour capturer le
   flux.

Les fichiers sont enregistrés dans le dossier de l'application (bouton
*Ouvrir le dossier*).

### Streaming — principe de fonctionnement

Pour les sites de streaming, l'application pilote un **navigateur Chromium
persistant** (profil `.browser_profile`, port CDP `9222`) :

1. **Audit des onglets déjà ouverts** : l'application parcourt **toutes** les
   pages **et leurs iframes** de ce navigateur. Elle récupère le flux
   `.m3u8` déjà en cours de lecture **sans ouvrir de nouvel onglet** et sans
   aucune action de l'utilisateur.
2. **Lecture automatique** (si le flux n'est pas encore actif) : l'application
   force elle-même la lecture de la vidéo (autoplay silencieux) — **aucun clic
   sur PLAY n'est requis** — puis intercepte le flux réseau.
3. **Téléchargement HLS** : dès que le flux est capté, le téléchargement
   démarre (avec pause/reprise).

> **Important** : le navigateur à utiliser pour regarder un film de streaming
> doit être **celui lancé par l'application** (le navigateur persistant), afin
> que l'app puisse y auditer et intercepter le flux. Un navigateur Chrome/Edge
> ordinaire ouvert manuellement (sans port de débogage CDP) n'est **pas**
> visible par l'application.

> **Nouveau** : par défaut, ce navigateur persistant s'affiche **dans
> l'application** (onglet « Navigation »), pas dans une fenêtre externe. Décochez
> la case « Afficher le navigateur de test dans l'application » pour revenir à
> l'ancien comportement (fenêtre séparée).

---

## Packaging : exécutable Windows (.exe)

Pour utiliser l'application sur n'importe quel PC Windows **sans Python ni
VS Code**, un exécutable autonome est fourni (tout est embarqué) :

```powershell
# Depuis un invité de commandes ou PowerShell, à la racine du projet
.\build_exe.ps1
```

Le résultat est un fichier unique : `dist\TelechargeurUniversel.exe`.
Il suffit de le copier / l'installer sur le PC cible pour l'utiliser.

> **Note streaming** : l'exécutable utilise le navigateur Chromium persistant
> ou, à défaut, un Chrome/Edge installé sur le PC. Les autres fonctionnalités
> (yt-dlp, conversion, clé d'une chanson) fonctionnent sans navigateur.

---

## Variante ligne de commande (headless) & Docker

Une interface **CLI** sans graphique est disponible :

```bash
python cli.py download "https://..." --outdir ./telechargements
python cli.py convert video.mp4 --bitrate 192k
python cli.py ffmpeg
```

Le fichier `Dockerfile` fournit une image reproductible (Python 3.12 slim +
ffmpeg + Chromium Playwright) pour exécuter cette variante CLI, lancer les
tests et préparer un build.

```bash
docker build -t telechargeur-universel .
docker run --rm -v "$PWD:/app/out" telechargeur-universel python cli.py download "URL" --outdir /app/out
```

> **Pourquoi pas l'interface graphique dans Docker ?** Docker est *headless* :
> un conteneur ne peut pas afficher simplement une fenêtre Windows/Linux. La
> portabilité de l'interface passe donc par l'exécutable **.exe** (PyInstaller),
> et le conteneur sert à la variante **CLI**.

---

## Structure des dossiers

```
LmLink/
├── app.py                  # Interface graphique Tkinter (point d'entrée)
├── browser_view.py         # Navigateur de test intégré (rendu CDP dans un panneau Tkinter)
├── cli.py                  # Variante ligne de commande (headless) : download / convert
├── dl_engine.py            # Moteur de téléchargement (navigateur persistant CDP, HLS, pause/reprise)
├── downloader.py           # Couche CLI : téléchargement universel via yt-dlp
├── stream_dl.py            # Script CLI : extraction d'un flux m3u8 via Playwright
├── local_server.py         # Serveur HTTP local (endpoint de l'extension navigateur)
├── lm_link_utils.py        # Fonctions partagées (ffmpeg, m3u8, DoH, noms de fichiers, etc.)
├── requirements.txt        # Dépendances de production
├── requirements-dev.txt    # Dépendances de développement (tests, lint)
├── Dockerfile              # Image reproductible (CLI headless + tests + build)
├── .dockerignore
├── build_exe.ps1           # Construction de l'exécutable Windows autonome (PyInstaller)
├── .flake8                 # Configuration du linter flake8
├── .gitignore              # Fichiers exclus du dépôt
├── extension/              # Extension Chrome (téléchargement direct)
│   ├── manifest.json
│   ├── background.js
│   ├── content.js
│   ├── popup.html / popup.js
│   └── icons/
├── make_icons.py           # Générateur d'icônes de l'extension
├── tests/                  # Tests unitaires
│   ├── conftest.py
│   └── test_app.py
└── .github/
    └── workflows/
        └── ci.yml          # Pipeline d'intégration continue (GitHub Actions)
```

---

## Extension Chrome « LmLink — Téléchargement direct »

Une **extension navigateur** permet de télécharger directement la vidéo d'une
page d'un simple clic, à la meilleure qualité, **sans utiliser l'interface de
l'application et sans ouvrir de nouvel onglet**.

### Installation (mode développeur)
1. Lancer l'application au moins une fois (elle démarre le serveur local
   `http://127.0.0.1:8765`).
2. Ouvrir Chrome → `chrome://extensions` → activer **Mode développeur**.
3. Cliquer **Charger l'extension non empaquetée** et sélectionner le dossier
   `extension/` du projet.
4. Épingler l'icône **LmLink** dans la barre d'outils (optionnel).

### Utilisation
- Sur une page contenant une vidéo (y compris un player hébergé dans une
  iframe), un **bouton blanc « ⬇ » rouge** apparaît en bas à droite.
- Cliquer dessus → le flux `.m3u8` est détecté et **téléchargé en meilleure
  qualité** dans le dossier de l'application.
- Via l'icône de l'extension : coller une URL (vidéo ou `.m3u8`) et cliquer
  **Télécharger**.

> Le téléchargement est effectué par l'application **LmLink** (via le serveur
> local + yt-dlp/ffmpeg). L'application doit donc être lancée.

---

## Technologies utilisées

| Technologie | Rôle |
|-------------|------|
| **Python** | Langage principal |
| **Tkinter / ttk** | Interface graphique de bureau |
| **yt-dlp** | Extraction et téléchargement vidéo multi-plateformes |
| **Playwright** | Automatisation navigateur (extraction de flux HLS sur sites streaming) |
| **ffmpeg / imageio-ffmpeg** | Fusion audio/vidéo et conversion MP4→MP3 |
| **librosa + numpy** | Analyse audio (chromagramme, détection de clé, BPM) |
| **soundfile** | Lecture de fichiers audio pour l'analyse |
| **Pillow (PIL)** | Rendu du navigateur de test intégré (captures CDP → image Tkinter) |
| **PyInstaller** | Construction de l'exécutable Windows autonome (.exe) |
| **Git / GitHub Actions** | Gestion de versions et intégration continue |

---

## Commandes Git principales

> Le projet suit le workflow **Gitflow** (voir le rapport). Les commandes
> typiques sont listées ci-dessous.

```bash
# Créer et basculer sur une branche de fonctionnalité
git checkout -b feature/ajout-export-playlist develop

# Travailler : ajouter puis valider
git add .
git commit -m "feat: ajouter l'export de la liste de téléchargement"

# Publier la branche et ouvrir une Pull Request
git push -u origin feature/ajout-export-playlist

# Rebaser sur develop pour intégrer les dernières évolutions
git fetch origin
git rebase develop

# Fusionner après validation de la PR (via GitHub)
# puis supprimer la branche locale
git branch -d feature/ajout-export-playlist
```

---

## Tests & Qualité de code

```bash
# Installer les dépendances de dev
pip install -r requirements-dev.txt

# Exécuter les tests unitaires
pytest -v

# Lancer le linter
flake8 app.py browser_view.py cli.py dl_engine.py downloader.py stream_dl.py local_server.py lm_link_utils.py
```

Résultat actuel : **55 tests, tous verts** · **flake8 : 0 erreur**.

---

## Intégration continue

Un pipeline **GitHub Actions** (`.github/workflows/ci.yml`) s'exécute à chaque
**push** et **Pull Request** :

1. **Checkout** du code ;
2. Configuration **Python** (matrice 3.11 / 3.12) ;
3. **Cache pip** pour accélérer ;
4. **Installation automatique des dépendances** ;
5. **Vérification de compilation** (`py_compile`) ;
6. **Lint** (flake8, conventions PEP8) ;
7. **Tests unitaires** (pytest) ;
8. **Build applicatif** sur `windows-latest`.

---

## Licence

Voir le fichier de licence du projet (à définir selon le souhait de l'auteur).
