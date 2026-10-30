#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Classe de base pour toutes les pages de l'application

Chaque page implémente `build()` (création des widgets).
Quand le thème ou une option d'affichage change, `rebuild()` détruit puis
recrée simplement le contenu : aucune page n'a besoin de gérer le changement
de thème elle-même.
"""

import tkinter as tk
from app.Ui.theme import theme


class BasePage:
    """Classe de base pour toutes les pages"""

    def __init__(self, parent_frame: tk.Frame):
        self.parent_frame = parent_frame
        self.frame = tk.Frame(parent_frame, bg=theme.c('bg'))
        self.frame.pack(fill=tk.BOTH, expand=True)
        self._shown_before = False

    def build(self):
        """Crée les widgets de la page (à surcharger)"""

    def on_show(self):
        """Appelé à chaque retour sur la page, pour rafraîchir les données (à surcharger)"""

    def rebuild(self):
        """Reconstruit la page (changement de thème, de police, etc.)"""
        self.frame.configure(bg=theme.c('bg'))
        for child in self.frame.winfo_children():
            child.destroy()
        self.build()

    def show(self):
        """Affiche la page"""
        self.frame.pack(fill=tk.BOTH, expand=True)
        if self._shown_before:
            self.on_show()
        self._shown_before = True

    def hide(self):
        """Masque la page"""
        self.frame.pack_forget()
