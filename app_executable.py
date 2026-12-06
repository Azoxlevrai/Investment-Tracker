#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Génération de l'exécutable Investment Tracker

Lance PyInstaller sur main.py et produit un .exe autonome (interface
graphique, aucune console) dans dist/ à la racine du projet.

Utilisation :
    python app_executable.py

Prérequis :
    - PyInstaller (installé automatiquement s'il manque)
    - Le projet est en bibliothèque standard + tkinter : aucun autre
      paquet n'est nécessaire à la compilation.

Le résultat est dist/InvestmentTracker.exe, avec data/App-Logo.png comme
icône (convertie en .ico via Pillow si disponible). Au premier lancement,
l'exe crée un dossier data/ à côté de lui pour y stocker les données
utilisateur (voir app/utils/json_utils.py).
"""

import os
import subprocess
import sys

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
EXE_NAME = "InvestmentTracker"
ENTRY_POINT = os.path.join(PROJECT_DIR, "main.py")
LOGO_PATH = os.path.join(PROJECT_DIR, "data", "App-Logo.png")


def ensure_pyinstaller() -> None:
    """Installe PyInstaller via pip s'il n'est pas présent."""
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller absent, installation en cours...")
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "pyinstaller"]
        )


def prepare_icon(build_dir: str):
    """
    Prépare l'icône de l'exécutable à partir de data/App-Logo.png.

    Renvoie le chemin d'une icône (.ico si possible), ou None si le logo
    est absent. PyInstaller sur Windows attend un .ico : le PNG est
    converti avec Pillow s'il est installé, sinon le PNG est passé tel
    quel (PyInstaller saura le convertir, ou le build retentera sans icône).
    """
    if not os.path.exists(LOGO_PATH):
        print(f"Logo introuvable ({LOGO_PATH}), build sans icône.")
        return None

    try:
        from PIL import Image
    except ImportError:
        print("Pillow absent : le PNG sera passé directement à PyInstaller.")
        return LOGO_PATH

    ico_path = os.path.join(build_dir, "App-Logo.ico")
    os.makedirs(build_dir, exist_ok=True)
    img = Image.open(LOGO_PATH)
    img.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Icône convertie : {ico_path}")
    return ico_path


def build() -> str:
    """Compile main.py en exécutable et renvoie le chemin du .exe."""
    if not os.path.exists(ENTRY_POINT):
        sys.exit(f"Point d'entrée introuvable : {ENTRY_POINT}")

    dist_dir = os.path.join(PROJECT_DIR, "dist")
    build_dir = os.path.join(PROJECT_DIR, "build")
    icon = prepare_icon(build_dir)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",          # écrase un build précédent
        "--clean",              # repart d'un cache PyInstaller vide
        "--onefile",            # un seul .exe autonome
        "--windowed",           # pas de console en arrière-plan
        "--name", EXE_NAME,
        "--distpath", dist_dir,
        "--workpath", build_dir,
        "--specpath", PROJECT_DIR,
    ]
    if icon:
        cmd += ["--icon", icon]
    cmd.append(ENTRY_POINT)

    print("Commande :", " ".join(cmd))
    try:
        subprocess.check_call(cmd)
    except subprocess.CalledProcessError:
        if icon and icon.endswith(".png"):
            print("\nÉchec avec l'icône PNG, nouvelle tentative sans icône...")
            retry = [c for i, c in enumerate(cmd)
                     if c != "--icon" and cmd[max(i - 1, 0)] != "--icon"]
            print("Commande :", " ".join(retry))
            subprocess.check_call(retry)
        else:
            raise

    exe_path = os.path.join(dist_dir, f"{EXE_NAME}.exe")
    if not os.path.exists(exe_path):
        sys.exit("PyInstaller s'est terminé sans produire l'exécutable.")
    print(f"\nExécutable créé : {exe_path}")
    return exe_path


if __name__ == "__main__":
    ensure_pyinstaller()
    try:
        build()
    except subprocess.CalledProcessError as err:
        sys.exit(f"Échec de la compilation (code {err.returncode}).")
