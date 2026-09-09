"""Interface en ligne de commande (headless) de l'application.

Permet d'utiliser les fonctionnalités de l'application sans interface
graphique — utile notamment pour exécuter le projet dans un conteneur Docker
(les applications de bureau à interface graphique ne peuvent pas afficher de
fenêtre dans un conteneur Linux).
"""

import argparse
import os
import subprocess
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOADS_DIR = os.path.join(os.path.expanduser("~"), "Downloads")


def find_ffmpeg():
    import shutil
    found = shutil.which("ffmpeg")
    if found:
        return found
    import lm_link_utils
    return lm_link_utils.find_ffmpeg()


def cmd_download(url, outdir):
    import lm_link_utils
    lm_link_utils.enable_doh(verbose=False)
    os.makedirs(outdir, exist_ok=True)
    sys.path.insert(0, APP_DIR)
    import downloader
    downloader.enable_doh()
    old = os.getcwd()
    os.chdir(outdir)
    try:
        ok = downloader.download_video(url)
    finally:
        os.chdir(old)
    return 0 if ok else 1


def cmd_convert(src, bitrate):
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print("Erreur : ffmpeg introuvable.", file=sys.stderr)
        return 1
    out = os.path.join(DOWNLOADS_DIR, os.path.splitext(os.path.basename(src))[0] + ".mp3")
    print(f"ffmpeg : {ffmpeg}")
    print(f"Conversion : {src} -> {out} (débit {bitrate})")
    proc = subprocess.run(
        [ffmpeg, "-y", "-i", src, "-vn", "-acodec", "libmp3lame", "-b:a", bitrate, out],
        stdout=subprocess.DEVNULL if not __debug__ else None)
    if os.path.exists(out) and proc.returncode == 0:
        print("Terminé :", out)
        return 0
    print("Erreur lors de la conversion.", file=sys.stderr)
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="lmlink-cli",
        description="Téléchargeur Universel — variante ligne de commande (headless).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_dl = sub.add_parser("download", help="Télécharger une vidéo depuis une URL")
    p_dl.add_argument("url", help="URL de la vidéo")
    p_dl.add_argument("--outdir", default=DOWNLOADS_DIR, help="Dossier de sortie (défaut : dossier Téléchargements)")

    p_cv = sub.add_parser("convert", help="Convertir une vidéo en MP3")
    p_cv.add_argument("src", help="Fichier vidéo source")
    p_cv.add_argument("--bitrate", default="192k", choices=["128k", "192k", "256k", "320k"],
                      help="Débit de sortie (défaut : 192k)")

    sub.add_parser("ffmpeg", help="Afficher le chemin de ffmpeg détecté")

    args = parser.parse_args(argv)

    if args.command == "download":
        return cmd_download(args.url, args.outdir)
    if args.command == "convert":
        return cmd_convert(args.src, args.bitrate)
    if args.command == "ffmpeg":
        print(find_ffmpeg() or "introuvable")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
