#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Investment Tracker - Point d'entrée principal
Lance l'application et affiche la page d'accueil
"""

import sys
import os

# Ajouter le chemin du projet pour les imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.Ui.accueil import run_app
import tkinter as tk
from tkinter import messagebox


def main():
    """Point d'entrée principal de l'application"""
    root = tk.Tk()
    
    try:
        app = run_app(root)
        root.mainloop()
    except Exception as e:
        messagebox.showerror(
            "Erreur critique",
            f"L'application a rencontré une erreur critique : {str(e)}"
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
