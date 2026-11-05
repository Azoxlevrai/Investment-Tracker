#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Installation des dépendances de Investment Tracker

Ce script :
  1. vérifie la version de Python ;
  2. vérifie tkinter (l'interface) et propose de l'installer sur Linux si besoin ;
  3. installe les paquets Python nécessaires (yfinance, cryptography) ;
  4. si le système interdit l'installation globale (Linux récent), crée un environnement virtuel ;
  5. vérifie que tout fonctionne : imports, chiffrement AES-256 et import de l'application.

Utilisation :
    python install_dependencies.py              installation (avec questions si nécessaire)
    python install_dependencies.py --yes        répond « oui » à toutes les questions
    python install_dependencies.py --venv       installe dans un environnement virtuel .venv
    python install_dependencies.py --check      vérifie seulement, n'installe rien
    python install_dependencies.py --upgrade    met à jour les paquets vers la dernière version
    python install_dependencies.py --check-network   teste aussi l'accès aux prix Yahoo

Les autres modules utilisés (json, csv, zipfile, threading, hashlib...) font partie de Python.
"""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
MIN_PYTHON = (3, 9)

# (module importé, nom pip, version minimale, rôle dans l'application)
REQUIREMENTS: List[Tuple[str, str, str, str]] = [
    ("yfinance", "yfinance", "0.2.40", "prix de marché, taux de change et historique des cours (installe aussi pandas et numpy)"),
    ("cryptography", "cryptography", "41.0", "chiffrement AES-256 des exports CSV"),
]

# Fichiers sans lesquels l'application ne démarre pas
PROJECT_FILES = ["main.py", "app/Ui/accueil.py", "app/backend/portfolio.py", "app/utils/asset_utils.py",
                 "Market/yfinance.py"]

# Un fichier portant ce nom à la racine masquerait le vrai paquet
SHADOWING_NAMES = ["yfinance.py", "cryptography.py", "pandas.py", "numpy.py", "tkinter.py"]


# ----------------------------------------------------------------------
# Affichage
# ----------------------------------------------------------------------
def _setup_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def title(text: str):
    print(f"\n=== {text} ===")


def ok(text: str):
    print(f"  [OK]        {text}")


def info(text: str):
    print(f"  [..]        {text}")


def warn(text: str):
    print(f"  [ATTENTION] {text}")


def fail(text: str):
    print(f"  [ERREUR]    {text}")


def ask(question: str, assume_yes: bool, default: bool = True) -> bool:
    if assume_yes:
        info(f"{question} -> oui (--yes)")
        return True
    if not sys.stdin or not sys.stdin.isatty():
        info(f"{question} -> non (pas de terminal interactif ; relancez avec --yes pour accepter)")
        return False
    answer = input(f"  [?]         {question} [{'O/n' if default else 'o/N'}] ").strip().lower()
    return default if not answer else answer in ("o", "oui", "y", "yes")


def tail(text: str, lines: int = 12) -> str:
    return "\n".join("              " + l for l in (text or "").strip().splitlines()[-lines:])


# ----------------------------------------------------------------------
# Python et système
# ----------------------------------------------------------------------
def version_tuple(version: str) -> Tuple[int, ...]:
    parts = []
    for piece in re.split(r"[.\-+]", version or ""):
        if piece.isdigit():
            parts.append(int(piece))
        else:
            match = re.match(r"\d+", piece)
            if match:
                parts.append(int(match.group()))
            break
    return tuple(parts)


def check_python() -> bool:
    title("Python")
    current = sys.version_info[:3]
    text = f"Python {current[0]}.{current[1]}.{current[2]} ({platform.system()} {platform.machine()})"
    if current < MIN_PYTHON:
        fail(f"{text} : l'application demande Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} ou plus récent.")
        print("              Téléchargez-le sur https://www.python.org/downloads/")
        return False
    ok(text)
    return True


def tkinter_status(python: str) -> Tuple[bool, str]:
    """tkinter est-il utilisable avec cet interpréteur ? (sans ouvrir de fenêtre : fonctionne sans écran)"""
    code = "import tkinter; print(tkinter.Tcl().eval('info patchlevel'))"
    result = subprocess.run([python, "-c", code], capture_output=True, text=True)
    if result.returncode == 0:
        return True, f"Tcl/Tk {result.stdout.strip()}"
    return False, (result.stderr or result.stdout).strip().splitlines()[-1] if (result.stderr or result.stdout) else "inconnu"


def linux_tk_command() -> Optional[List[str]]:
    managers = [
        ("apt-get", ["apt-get", "install", "-y", "python3-tk"]),
        ("dnf", ["dnf", "install", "-y", "python3-tkinter"]),
        ("yum", ["yum", "install", "-y", "python3-tkinter"]),
        ("pacman", ["pacman", "-S", "--noconfirm", "tk"]),
        ("zypper", ["zypper", "install", "-y", "python3-tk"]),
        ("apk", ["apk", "add", "python3-tkinter"]),
    ]
    for binary, command in managers:
        if shutil.which(binary):
            if hasattr(os, "geteuid") and os.geteuid() != 0 and shutil.which("sudo"):
                command = ["sudo"] + command
            return command
    return None


def ensure_tkinter(python: str, assume_yes: bool, allow_system: bool) -> bool:
    title("tkinter (interface graphique)")
    present, detail = tkinter_status(python)
    if present:
        ok(detail)
        return True
    warn(f"tkinter est introuvable ({detail}).")
    system = platform.system()
    if system == "Windows":
        fail("Relancez l'installeur de Python (python.org) > Modify, et cochez « tcl/tk and IDLE ».")
    elif system == "Darwin":
        v = f"{sys.version_info.major}.{sys.version_info.minor}"
        fail(f"Installez-le avec Homebrew : brew install python-tk@{v}  (ou utilisez Python depuis python.org).")
    else:
        command = linux_tk_command()
        if command and allow_system and ask("Installer tkinter avec le gestionnaire de paquets du système "
                                            f"({' '.join(command)}) ?", assume_yes):
            info("Installation de tkinter (mot de passe administrateur possible)…")
            result = subprocess.run(command)
            present, detail = tkinter_status(python)
            if result.returncode == 0 and present:
                ok(detail)
                return True
            fail("L'installation n'a pas fonctionné.")
        elif command:
            fail("Installez tkinter puis relancez : " + " ".join(command))
        else:
            fail("Installez le paquet tkinter de votre distribution (python3-tk / python3-tkinter / tk).")
    return False


# ----------------------------------------------------------------------
# Paquets Python
# ----------------------------------------------------------------------
def installed_versions(python: str) -> Dict[str, Optional[str]]:
    code = (
        "import importlib.metadata as m, json\n"
        f"names = {[pip for _, pip, _, _ in REQUIREMENTS]!r}\n"
        "out = {}\n"
        "for n in names:\n"
        "    try: out[n] = m.version(n)\n"
        "    except m.PackageNotFoundError: out[n] = None\n"
        "print(json.dumps(out))\n"
    )
    result = subprocess.run([python, "-c", code], capture_output=True, text=True)
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except Exception:
        return {pip: None for _, pip, _, _ in REQUIREMENTS}


def missing_requirements(python: str, upgrade: bool) -> List[str]:
    """Spécifications pip à installer (absentes, trop anciennes, ou toutes avec --upgrade)"""
    versions = installed_versions(python)
    todo = []
    for module, pip_name, minimum, purpose in REQUIREMENTS:
        have = versions.get(pip_name)
        if have and version_tuple(have) >= version_tuple(minimum) and not upgrade:
            ok(f"{pip_name} {have} déjà installé — {purpose}")
            continue
        if have and version_tuple(have) < version_tuple(minimum):
            warn(f"{pip_name} {have} est trop ancien (minimum {minimum}).")
        elif have:
            info(f"{pip_name} {have} sera mis à jour.")
        else:
            info(f"{pip_name} sera installé — {purpose}")
        todo.append(f"{pip_name}>={minimum}")
    return todo


def ensure_pip(python: str) -> bool:
    if subprocess.run([python, "-m", "pip", "--version"], capture_output=True).returncode == 0:
        return True
    info("pip est absent : tentative avec ensurepip…")
    return subprocess.run([python, "-m", "ensurepip", "--upgrade"], capture_output=True).returncode == 0


def pip_install(python: str, specs: List[str], upgrade: bool) -> Tuple[bool, str]:
    command = [python, "-m", "pip", "install", "--disable-pip-version-check"]
    if upgrade:
        command.append("--upgrade")
    command += specs
    info("Téléchargement et installation (une minute environ la première fois)…")
    result = subprocess.run(command, capture_output=True, text=True)
    return result.returncode == 0, (result.stdout + "\n" + result.stderr)


def in_virtualenv() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def venv_python() -> Path:
    return VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def create_venv() -> Optional[str]:
    if venv_python().exists():
        ok(f"Environnement virtuel existant : {VENV_DIR}")
        return str(venv_python())
    info(f"Création de l'environnement virtuel dans {VENV_DIR}…")
    result = subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], capture_output=True, text=True)
    if result.returncode != 0 or not venv_python().exists():
        fail("Impossible de créer l'environnement virtuel.")
        print(tail(result.stderr or result.stdout))
        if platform.system() == "Linux":
            print("              Sous Debian/Ubuntu : sudo apt install python3-venv")
        return None
    ok("Environnement virtuel créé.")
    return str(venv_python())


def install_packages(python: str, upgrade: bool, assume_yes: bool, force_venv: bool) -> Optional[str]:
    """Installe les paquets ; renvoie l'interpréteur à utiliser pour lancer l'application (None si échec)"""
    title("Paquets Python")
    if force_venv and not in_virtualenv():
        python = create_venv()
        if python is None:
            return None
    if not ensure_pip(python):
        fail("pip est introuvable. Installez-le (python -m ensurepip) puis relancez.")
        return None
    specs = missing_requirements(python, upgrade)
    if not specs:
        return python
    success, output = pip_install(python, specs, upgrade)
    if not success and "externally-managed-environment" in output:
        warn("Ce Python est géré par le système (PEP 668) : l'installation globale est interdite.")
        if ask("Créer un environnement virtuel local (.venv) et y installer les paquets ?", assume_yes):
            python = create_venv()
            if python is None or not ensure_pip(python):
                return None
            specs = missing_requirements(python, upgrade)
            success, output = pip_install(python, specs, upgrade) if specs else (True, "")
        else:
            fail("Relancez avec --venv, ou installez avec : pip install --break-system-packages "
                 + " ".join(specs))
            return None
    if not success:
        fail("L'installation a échoué. Dernières lignes de pip :")
        print(tail(output, 15))
        if "Permission" in output or "denied" in output.lower():
            print("              Essayez : python install_dependencies.py --venv")
        return None
    ok("Paquets installés.")
    return python


# ----------------------------------------------------------------------
# Vérifications
# ----------------------------------------------------------------------
VERIFY_CODE = r"""
import json, sys
out = {"errors": []}
def version(name):
    import importlib.metadata as m
    return m.version(name)
for module, pip in (("yfinance", "yfinance"), ("pandas", "pandas"), ("numpy", "numpy"), ("cryptography", "cryptography")):
    try:
        __import__(module)
        out[module] = version(pip)
    except Exception as e:
        out["errors"].append(f"{module} : {type(e).__name__}: {e}")
try:
    import tkinter
    out["tk"] = tkinter.Tcl().eval("info patchlevel")
except Exception as e:
    out["errors"].append(f"tkinter : {e}")
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    key = Scrypt(salt=b"0" * 16, length=32, n=2 ** 14, r=8, p=1).derive(b"test")
    nonce = b"1" * 12
    sealed = AESGCM(key).encrypt(nonce, b"investment", b"hdr")
    assert AESGCM(key).decrypt(nonce, sealed, b"hdr") == b"investment"
    out["crypto"] = "AES-256-GCM + scrypt OK"
except Exception as e:
    out["errors"].append(f"chiffrement : {type(e).__name__}: {e}")
print(json.dumps(out))
"""


def verify(python: str) -> bool:
    title("Vérification")
    result = subprocess.run([python, "-c", VERIFY_CODE], capture_output=True, text=True)
    try:
        data = json.loads(result.stdout.strip().splitlines()[-1])
    except Exception:
        fail("La vérification a échoué :")
        print(tail(result.stderr or result.stdout))
        return False
    for name, label in (("yfinance", "yfinance"), ("pandas", "pandas"), ("numpy", "numpy"),
                        ("cryptography", "cryptography"), ("tk", "Tcl/Tk")):
        if data.get(name):
            ok(f"{label} {data[name]}")
    if data.get("crypto"):
        ok(data["crypto"])
    for error in data.get("errors", []):
        fail(error)
    return not data.get("errors")


def check_project() -> bool:
    title("Fichiers du projet")
    good = True
    for relative in PROJECT_FILES:
        if (ROOT / relative).exists():
            ok(relative)
        else:
            fail(f"{relative} est introuvable : lancez ce script depuis la racine du projet.")
            good = False
    for name in SHADOWING_NAMES:
        if (ROOT / name).exists():
            warn(f"{name} à la racine masquerait le vrai module du même nom : renommez ce fichier.")
            good = False
    data_dir = ROOT / "data"
    try:
        data_dir.mkdir(exist_ok=True)
        probe = data_dir / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        ok("dossier data/ accessible en écriture")
    except OSError as e:
        fail(f"dossier data/ non accessible en écriture : {e}")
        good = False
    return good


def smoke_test_app(python: str) -> bool:
    """Importe toute l'application (sans ouvrir de fenêtre) avec l'interpréteur choisi"""
    title("Import de l'application")
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "import app.utils, app.math.calculators, app.backend.calculators, app.backend.portfolio, "
        "app.backend.data_io, app.Ui\n"
        "print('ok')\n" % str(ROOT)
    )
    result = subprocess.run([python, "-c", code], capture_output=True, text=True, cwd=str(ROOT))
    if result.returncode == 0 and "ok" in result.stdout:
        ok("tous les modules de l'application se chargent")
        return True
    fail("L'application ne se charge pas :")
    print(tail(result.stderr or result.stdout, 14))
    return False


def check_network(python: str) -> bool:
    title("Accès aux prix (Yahoo)")
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "from Market.yfinance import get_last_prices\n"
        "r = get_last_prices(['AAPL'])['AAPL']\n"
        "print(r.get('price') or r.get('error'))\n" % str(ROOT)
    )
    try:
        result = subprocess.run([python, "-c", code], capture_output=True, text=True, timeout=60, cwd=str(ROOT))
    except subprocess.TimeoutExpired:
        warn("Délai dépassé : vérifiez votre connexion Internet.")
        return False
    last = (result.stdout.strip().splitlines() or [""])[-1]
    try:
        ok(f"cours reçu pour AAPL : {float(last):.2f}")
        return True
    except ValueError:
        warn(f"Pas de prix reçu ({last or result.stderr.strip()[-120:]}). L'application fonctionne hors ligne "
             "avec les derniers prix connus.")
        return False


# ----------------------------------------------------------------------
def main() -> int:
    _setup_console()
    parser = argparse.ArgumentParser(description="Installe les dépendances de Investment Tracker.")
    parser.add_argument("-y", "--yes", action="store_true", help="répond oui à toutes les questions")
    parser.add_argument("--venv", action="store_true", help="installe dans un environnement virtuel .venv")
    parser.add_argument("--check", action="store_true", help="vérifie seulement, n'installe rien")
    parser.add_argument("--upgrade", action="store_true", help="met les paquets à jour")
    parser.add_argument("--no-system", action="store_true", help="n'essaie pas d'installer de paquet système")
    parser.add_argument("--check-network", action="store_true", help="teste aussi l'accès aux prix Yahoo")
    args = parser.parse_args()

    print("Investment Tracker - installation des dépendances")
    if not check_python():
        return 1
    python = sys.executable
    if args.check and VENV_DIR.exists() and not in_virtualenv():
        python = str(venv_python())          # on contrôle l'environnement local s'il existe
        info(f"Contrôle de l'environnement virtuel {VENV_DIR}")

    tk_ok = ensure_tkinter(python, args.yes, allow_system=not args.check and not args.no_system)

    if args.check:
        title("Paquets Python")
        todo = missing_requirements(python, upgrade=False)
        pkgs_ok = not todo
    else:
        chosen = install_packages(python, args.upgrade, args.yes, args.venv)
        pkgs_ok = chosen is not None
        python = chosen or python

    project_ok = check_project()
    verified = verify(python) if pkgs_ok else False
    app_ok = smoke_test_app(python) if (verified and project_ok) else False
    if args.check_network and verified:
        check_network(python)

    title("Résumé")
    success = tk_ok and pkgs_ok and project_ok and verified and app_ok
    if success:
        ok("Tout est prêt.")
        launch = python if python != sys.executable or in_virtualenv() else "python"
        if Path(python) == venv_python():
            launch = os.path.relpath(python, ROOT)
        print(f"\n  Lancez l'application avec :   {launch} main.py\n")
        return 0
    fail("Certains éléments sont à corriger (voir les messages ci-dessus), puis relancez ce script.")
    return 1


if __name__ == "__main__":
    sys.exit(main())