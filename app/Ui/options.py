#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Options - Personnalisation de l'interface

Les changements sont appliqués immédiatement et enregistrés dans
data/settings.json (voir theme.py).
"""

import tkinter as tk
from tkinter import ttk

from app.Ui.base_page import BasePage
from app.Ui.theme import theme, THEMES, ACCENTS, FONT_SCALES, DENSITIES
from app.Ui.data_dialogs import ExportDialog, ImportDialog
from app.Ui.widgets import (
    F, Badge, Button, Card, ScrollFrame, Segmented, SwatchPicker, Switch,
    TextInput, confirm, lbl, toast,
)


class OptionsPage(BasePage):
    """Page de réglages : thème, texte, affichage"""

    def __init__(self, parent_frame: tk.Frame, page_manager=None):
        self.page_manager = page_manager
        super().__init__(parent_frame)
        self.build()

    def rebuild(self):
        """Reconstruit la page en conservant la position de défilement"""
        position = 0.0
        scroll = getattr(self, 'scroll', None)
        if scroll is not None and scroll.winfo_exists():
            position = scroll.canvas.yview()[0]
        super().rebuild()
        self.frame.after(60, lambda: self.scroll.canvas.yview_moveto(position))

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def build(self):
        bg = theme.c('bg')
        self.scroll = ScrollFrame(self.frame, max_width=980)
        self.scroll.pack(fill=tk.BOTH, expand=True)
        page = tk.Frame(self.scroll.inner, bg=bg)
        page.pack(fill=tk.X, padx=theme.pad(36), pady=theme.pad(30))

        lbl(page, "Options", 28, 'bold').pack(anchor='w')
        lbl(page, "Personnalisez l'apparence de l'application. Les changements sont appliqués "
                  "immédiatement.", 12, color='text_muted').pack(anchor='w')

        self._build_appearance(page)
        self._build_text(page)
        self._build_display(page)
        self._build_data(page)
        self._build_reset(page)

    # ------------------------------------------------------------------
    # Briques de mise en page
    # ------------------------------------------------------------------
    def _section(self, parent, title: str, description: str) -> Card:
        card = Card(parent, padding=24)
        card.pack(fill=tk.X, pady=(theme.pad(22), 0))
        lbl(card.body, title, 16, 'bold').pack(anchor='w')
        lbl(card.body, description, 11, color='text_muted').pack(anchor='w', pady=(2, theme.pad(14)))
        return card

    def _row(self, card: Card, title: str, description: str = '', stacked: bool = False,
             first: bool = False):
        """Ligne de réglage ; renvoie le conteneur du contrôle"""
        bg = card.card_bg
        if not first:
            tk.Frame(card.body, bg=theme.c('border'), height=1).pack(fill=tk.X, pady=theme.pad(14))
        row = tk.Frame(card.body, bg=bg)
        row.pack(fill=tk.X)
        left = tk.Frame(row, bg=bg)
        lbl(left, title, 12, 'bold').pack(anchor='w')
        if description:
            lbl(left, description, 10, color='text_muted', wraplength=480,
                justify='left').pack(anchor='w', pady=(2, 0))
        control = tk.Frame(row, bg=bg)
        if stacked:
            left.pack(fill=tk.X)
            control.pack(anchor='w', pady=(theme.pad(12), 0))
        else:
            left.pack(side=tk.LEFT, fill=tk.X, expand=True)
            control.pack(side=tk.RIGHT, anchor='center', padx=(24, 0))
        return control

    # ------------------------------------------------------------------
    # Apparence
    # ------------------------------------------------------------------
    def _build_appearance(self, page):
        card = self._section(page, "Apparence", "Thème et couleur de l'interface")

        ctl = self._row(card, "Thème", "Choisissez l'ambiance générale de l'application.",
                        stacked=True, first=True)
        for key, info in THEMES.items():
            self._theme_tile(ctl, key, info['label']).pack(side=tk.LEFT, padx=(0, 16))

        ctl = self._row(card, "Couleur d'accentuation",
                        "Utilisée pour les boutons, la sélection et les éléments actifs.",
                        stacked=True)
        SwatchPicker(ctl, [(k, v[0], v[1]) for k, v in ACCENTS.items()],
                     theme.s['accent'], lambda k: theme.set(accent=k)).pack(anchor='w')

    def _theme_tile(self, parent, key: str, label: str) -> tk.Frame:
        """Mini-aperçu cliquable d'un thème"""
        pal = THEMES[key]['colors']
        selected = theme.s['theme'] == key
        bg = parent.cget('bg')
        box = tk.Frame(parent, bg=bg, cursor='hand2')
        cv = tk.Canvas(box, width=140, height=88, bg=pal['bg'], cursor='hand2',
                       highlightthickness=3,
                       highlightbackground=theme.c('accent') if selected else theme.c('border'),
                       highlightcolor=theme.c('accent'))
        cv.pack()
        cv.create_rectangle(0, 0, 36, 90, fill=pal['sidebar'], outline='')
        for i in range(3):
            cv.create_rectangle(8, 16 + i * 14, 28, 20 + i * 14, fill=pal['sidebar_muted'], outline='')
        cv.create_rectangle(46, 12, 130, 36, fill=pal['surface'], outline=pal['border'])
        cv.create_rectangle(46, 46, 86, 78, fill=pal['surface'], outline=pal['border'])
        cv.create_rectangle(92, 46, 130, 78, fill=theme.c('accent'), outline='')
        cv.create_rectangle(54, 20, 100, 24, fill=pal['text_muted'], outline='')
        caption = lbl(box, label, 11, 'bold' if selected else 'normal',
                      'accent_text' if selected else 'text_muted', bg=bg, anchor='center')
        caption.pack(pady=(6, 0))
        for w in (box, cv, caption):
            w.bind('<Button-1>', lambda e, k=key: theme.set(theme=k))
        return box

    # ------------------------------------------------------------------
    # Texte
    # ------------------------------------------------------------------
    def _build_text(self, page):
        card = self._section(page, "Texte", "Taille et police de caractères")

        ctl = self._row(card, "Taille du texte",
                        "Agrandit ou réduit tous les textes et les lignes des tableaux.",
                        first=True)
        Segmented(ctl, [(k, v[0]) for k, v in FONT_SCALES.items()], theme.s['font_scale'],
                  lambda k: theme.set(font_scale=k)).pack()

        ctl = self._row(card, "Police", "Seules les polices installées sur cet ordinateur sont proposées.")
        combo = ttk.Combobox(ctl, values=theme.available_fonts, state='readonly',
                             font=F(11), width=22)
        combo.set(theme.s['font_family'])
        combo.pack()
        combo.bind('<<ComboboxSelected>>', lambda e: theme.set(font_family=combo.get()))

        # Aperçu
        preview = Card(card.body, padding=18, bg=theme.c('surface_alt'))
        preview.pack(fill=tk.X, pady=(theme.pad(18), 0))
        pb = preview.body
        lbl(pb, "APERÇU", 9, 'bold', 'text_muted').pack(anchor='w')
        lbl(pb, "Investment Tracker", 18, 'bold').pack(anchor='w', pady=(4, 0))
        lbl(pb, "Voici à quoi ressemblera le texte dans toute l'application.", 11,
            color='text_muted').pack(anchor='w')
        line = tk.Frame(pb, bg=preview.card_bg)
        line.pack(anchor='w', pady=(theme.pad(10), 0))
        lbl(line, theme.money(12480.5, 'EUR'), 20, 'bold').pack(side=tk.LEFT)
        Badge(line, "PEA", theme.c('accent_text')).pack(side=tk.LEFT, padx=12)

    # ------------------------------------------------------------------
    # Affichage
    # ------------------------------------------------------------------
    def _build_display(self, page):
        card = self._section(page, "Affichage", "Densité, confidentialité et valeurs par défaut")

        ctl = self._row(card, "Densité",
                        "Compact réduit les espaces pour afficher plus de lignes à l'écran.",
                        first=True)
        Segmented(ctl, [(k, v[0]) for k, v in DENSITIES.items()], theme.s['density'],
                  lambda k: theme.set(density=k)).pack()

        ctl = self._row(card, "Masquer les montants",
                        "Remplace les montants par •••••• (pratique pour partager votre écran).")
        Switch(ctl, theme.s['hide_amounts'],
               lambda v: theme.set(hide_amounts=v)).pack()

        ctl = self._row(card, "Devise de base",
                        "Devise du patrimoine consolidé (totaux, historique, objectifs), aussi pré-remplie "
                        "lors de l'ajout d'un actif (ex. EUR, USD).")
        self.currency_input = TextInput(ctl, value=theme.s['default_currency'], width=8,
                                        on_commit=self._save_currency)
        self.currency_input.pack()

    def _save_currency(self, text: str):
        text = text.strip().upper()
        if text and text != theme.s['default_currency']:
            theme.set(notify=False, default_currency=text)
            if self.page_manager:
                self.page_manager.refresh_prices()      # taux de change vers la nouvelle devise

    # ------------------------------------------------------------------
    # Données : export / import
    # ------------------------------------------------------------------
    def _build_data(self, page):
        card = self._section(page, "Données", "Sauvegarde et restauration en CSV")
        ctl = self._row(card, "Exporter en CSV",
                        "Un seul fichier (une ligne par ordre, plus actifs, dettes, revenus, objectifs et "
                        "historique), avec chiffrement optionnel par un code de 5 mots ou un code de votre choix.",
                        first=True)
        Button(ctl, "Exporter…", lambda: ExportDialog(self.frame, theme.s['default_currency']),
               variant='primary').pack()
        ctl = self._row(card, "Importer un export",
                        "Restaure un export (CSV ou fichier chiffré) : fusion avec l'existant, ou remplacement "
                        "complet avec sauvegarde automatique avant.")
        Button(ctl, "Importer…", lambda: ImportDialog(self.frame, self.page_manager),
               variant='secondary').pack()

    # ------------------------------------------------------------------
    # Réinitialisation
    # ------------------------------------------------------------------
    def _build_reset(self, page):
        card = self._section(page, "Réinitialisation", "Revenir aux réglages d'origine")
        ctl = self._row(card, "Réinitialiser les options",
                        "Thème, couleurs, police et affichage reviennent à leur valeur par défaut. "
                        "Vos portefeuilles et vos actifs ne sont pas touchés.", first=True)
        Button(ctl, "Réinitialiser", self._ask_reset, variant='danger_ghost').pack()

    def _ask_reset(self):
        confirm(self.frame, "Réinitialiser les options",
                "Toutes les options d'affichage reviendront à leur valeur par défaut.",
                confirm_text="Réinitialiser", danger=True, on_confirm=self._do_reset)

    def _do_reset(self):
        theme.reset()
        toast(self.frame, "Options réinitialisées", 'info')
