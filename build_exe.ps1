# =============================================================================
# Construction de l'exécutable Windows autonome (.exe) avec PyInstaller.
#
# Produit un exécutable unique (mode "onefile") dans .\dist\
# qui embarque Python et toutes les bibliothèques => utilisable sur n'importe
# quel PC Windows sans VS Code ni Python installé.
#
# Usage :
#   .\build_exe.ps1
# =============================================================================

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $root "venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $py)) {
    $py = "python"
}

Write-Host "==> Préparation de l'icône éventuelle..." -ForegroundColor Cyan

# Icône : on régénère les icônes si le script existe (sinon _internal/x)
$icon = Join-Path $root "dist\app.ico"
if (-not (Test-Path -LiteralPath $icon)) {
    $icoSrc = Join-Path $root "extension\icons"
    if (Test-Path -LiteralPath $icoSrc) {
        # Tkinter ne peut pas générer d'ico en CLI simplement ; on laisse
        # PyInstaller sans icône spécifique si aucune n'est fournie.
        Write-Host "  Aucune icône .ico trouvée - l'exe utilisera l'icône par défaut."
    }
}

Write-Host "==> Construction de l'exécutable (onefile)..." -ForegroundColor Cyan

# --hidden-imports pour les modules chargés dynamiquement (playwright, libs)
& $py -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name "TelechargeurUniversel" `
    --add-data "$root\extension;extension" `
    --hidden-import "browser_view" `
    --hidden-import "dl_engine" `
    --hidden-import "download" `
    --hidden-import "local_server" `
    --hidden-import "lm_link_utils" `
    --hidden-import "stream_dl" `
    --hidden-import "playwright.sync_api" `
    --hidden-import "PIL.Image" `
    --hidden-import "PIL.ImageTk" `
    --collect-submodules "playwright" `
    "$root\app.py"

if ($LASTEXITCODE -ne 0) {
    Write-Host "==> Échec de la construction." -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "==> Exécutable créé : .\dist\TelechargeurUniversel.exe" -ForegroundColor Green
Write-Host "    Copiez ce fichier unique sur n'importe quel PC Windows 10/11 pour l'utiliser."
