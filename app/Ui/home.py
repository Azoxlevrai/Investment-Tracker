#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Home - Tableau de bord avec gestion des portefeuilles
"""

import tkinter as tk
from typing import Dict, List

from app.Ui.base_page import BasePage
from app.Ui.theme import theme, mix
from app.Ui.uiutils import PageManager, RESERVED_PAGES
from app.Ui.widgets import (
    Avatar, Badge, Button, Card, ScrollFrame, StatCard, TextInput,
    confirm, display_name, lbl, make_clickable, toast,
)
from app.backend.networth import compute_networth
from app.backend.portfolio import load_page_metrics, summarize
from app.utils.json_utils import get_all_pages, add_page


class HomePage(BasePage):
    """Tableau de bord : vue d'ensemble + gestion des portefeuilles"""

    COLUMNS = 3

    def __init__(self, parent_frame: tk.Frame, page_manager: PageManager = None):
        self.page_manager = page_manager
        super().__init__(parent_frame)
        self.build()

    # ------------------------------------------------------------------
    # Données
    # ------------------------------------------------------------------
    def _portfolio_names(self) -> List[str]:
        names = [p for p in get_all_pages() if p not in RESERVED_PAGES]
        if self.page_manager:
            ordered = [p for p in self.page_manager.portfolio_order if p in names]
            names = ordered + [p for p in names if p not in ordered]
        return names

    def _compute_stats(self) -> dict:
        """Totaux par devise, globaux et par portefeuille (calculés depuis les ordres et les prix)"""
        per_page: Dict[str, dict] = {}
        everything = []
        for name in self._portfolio_names():
            metrics = load_page_metrics(name)
            per_page[name] = {'count': len(metrics), 'totals': summarize(metrics)}
            everything.extend(metrics)
        return {'per_page': per_page, 'totals': summarize(everything), 'n_assets': len(everything),
                'nw': compute_networth(theme.s['default_currency'])}

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def build(self):
        self.scroll = ScrollFrame(self.frame, max_width=1500)
        self.scroll.pack(fill=tk.BOTH, expand=True)
        page = tk.Frame(self.scroll.inner, bg=theme.c('bg'))
        page.pack(fill=tk.X, padx=theme.pad(36), pady=theme.pad(30))

        stats = self._compute_stats()
        self._build_header(page)
        self._build_summary(page, stats)
        self._build_portfolios(page, stats)

    def _build_header(self, parent):
        bg = theme.c('bg')
        head = tk.Frame(parent, bg=bg)
        head.pack(fill=tk.X)
        left = tk.Frame(head, bg=bg)
        left.pack(side=tk.LEFT)
        lbl(left, "Tableau de bord", 28, 'bold').pack(anchor='w')
        lbl(left, "Vue d'ensemble de vos portefeuilles", 12, color='text_muted').pack(anchor='w')

        hidden = theme.s['hide_amounts']
        Button(head, "Afficher les montants" if hidden else "Masquer les montants",
               self._toggle_amounts, variant='secondary').pack(side=tk.RIGHT, anchor='n')

    def _toggle_amounts(self):
        theme.set(hide_amounts=not theme.s['hide_amounts'])

    def _build_summary(self, parent, stats: dict):
        bg = theme.c('bg')
        grid = tk.Frame(parent, bg=bg)
        grid.pack(fill=tk.X, pady=(theme.pad(24), theme.pad(8)))
        for i in range(4):
            grid.grid_columnconfigure(i, weight=1, uniform='summary')

        totals = stats['totals']
        n_pf = len(stats['per_page'])
        n_assets = stats['n_assets']
        default = theme.s['default_currency']
        main = totals[0] if totals else None

        # --- Carte principale : valeur nette consolidée (actifs - dettes liées - dettes libres)
        nw = stats['nw']
        accent = theme.c('accent')
        faded = mix(accent, '#ffffff', .72)
        hero = Card(grid, padding=24, bg=accent, border=accent)
        hero.grid(row=0, column=0, columnspan=2, sticky='nsew', padx=(0, 8))
        lbl(hero.body, f"VALEUR NETTE TOTALE ({nw.base})", 9, 'bold', faded).pack(anchor='w')
        lbl(hero.body, theme.money(nw.net_worth, nw.base), 38, 'bold', '#ffffff').pack(
            anchor='w', pady=(theme.pad(8), theme.pad(4)))
        sub = (f"Actifs {theme.money(nw.assets, nw.base)}   ·   dettes {theme.money(nw.debt, nw.base)}"
               f"   ·   {n_pf} portefeuille(s)")
        lbl(hero.body, sub, 11, color=faded).pack(anchor='w')
        if nw.missing_currencies:
            lbl(hero.body, "⚠ Taux de change manquant : " + ", ".join(nw.missing_currencies) +
                " (cliquez sur Actualiser dans Patrimoine)", 10, 'bold', '#ffffff').pack(anchor='w', pady=(6, 0))

        # --- P&L total
        if main:
            color = theme.pnl_color(main.total_pnl)
            StatCard(grid, "P&L total", theme.money_signed(main.total_pnl, main.currency),
                     theme.pct(main.total_pnl_pct) + " du total investi",
                     color=theme.c(color if color != 'text_muted' else 'warning'),
                     value_color=color, sub_color=color).grid(row=0, column=2, sticky='nsew', padx=8)
        else:
            StatCard(grid, "P&L total", theme.money(0, default), "Aucun actif",
                     color=theme.c('warning')).grid(row=0, column=2, sticky='nsew', padx=8)

        # --- Actifs
        currencies = ", ".join(t.currency for t in totals) or "—"
        StatCard(grid, "Actifs suivis", str(n_assets), f"Devises : {currencies}",
                 color=theme.c('success')).grid(row=0, column=3, sticky='nsew', padx=(8, 0))

    def _build_portfolios(self, parent, stats: dict):
        bg = theme.c('bg')
        names = list(stats['per_page'].keys())

        # --- En-tête de section + création
        head = tk.Frame(parent, bg=bg)
        head.pack(fill=tk.X, pady=(theme.pad(26), theme.pad(8)))
        title_box = tk.Frame(head, bg=bg)
        title_box.pack(side=tk.LEFT)
        lbl(title_box, "Mes portefeuilles", 16, 'bold').pack(side=tk.LEFT)
        Badge(title_box, str(len(names))).pack(side=tk.LEFT, padx=10)

        form = tk.Frame(head, bg=bg)
        form.pack(side=tk.RIGHT)
        self.new_input = TextInput(form, placeholder="Nom du nouveau portefeuille", width=28)
        self.new_input.pack(side=tk.LEFT, padx=(0, 10))
        self.new_input.entry.bind('<Return>', lambda e: self.create_new_page(), add='+')
        Button(form, "＋  Créer", self.create_new_page, variant='primary').pack(side=tk.LEFT)

        # --- État vide
        if not names:
            empty = Card(parent, padding=40)
            empty.pack(fill=tk.X, pady=theme.pad(8))
            lbl(empty.body, "Aucun portefeuille pour l'instant", 16, 'bold',
                anchor='center').pack(fill=tk.X)
            lbl(empty.body,
                "Donnez un nom à votre premier portefeuille (PEA, Assurance-vie, Crypto…) "
                "dans le champ ci-dessus, puis ajoutez-y vos actifs.",
                11, color='text_muted', anchor='center', wraplength=560,
                justify='center').pack(pady=(8, 0))
            return

        # --- Grille de cartes
        grid = tk.Frame(parent, bg=bg)
        grid.pack(fill=tk.X)
        for i in range(self.COLUMNS):
            grid.grid_columnconfigure(i, weight=1, uniform='portfolio')
        for index, name in enumerate(names):
            row, col = divmod(index, self.COLUMNS)
            card = self._portfolio_card(grid, name, stats['per_page'][name])
            left = 0 if col == 0 else 8
            right = 0 if col == self.COLUMNS - 1 else 8
            card.grid(row=row, column=col, sticky='nsew', padx=(left, right), pady=8)

    def _portfolio_card(self, parent, name: str, info: dict) -> Card:
        card = Card(parent, padding=18)
        body = card.body
        bg = card.card_bg

        top = tk.Frame(body, bg=bg)
        top.pack(fill=tk.X)
        Avatar(top, name, size=42).pack(side=tk.LEFT)
        texts = tk.Frame(top, bg=bg)
        texts.pack(side=tk.LEFT, padx=12, fill=tk.X, expand=True)
        lbl(texts, display_name(name), 14, 'bold').pack(anchor='w')
        count = info['count']
        lbl(texts, f"{count} actif{'s' if count > 1 else ''}", 10, color='text_muted').pack(anchor='w')
        Button(top, "✕", lambda n=name: self.delete_page(n), variant='danger_ghost',
               size='sm').pack(side=tk.RIGHT, anchor='n')

        totals = info['totals']
        if totals:
            main = totals[0]
            lbl(body, theme.money(main.net_value, main.currency), 20, 'bold').pack(
                anchor='w', pady=(theme.pad(16), 0))
            color = theme.pnl_color(main.total_pnl)
            lbl(body, f"{theme.money_signed(main.total_pnl, main.currency)}  ({theme.pct(main.total_pnl_pct)})",
                10, 'bold', color).pack(anchor='w')
            if len(totals) > 1:
                lbl(body, "+ " + "   ·   ".join(theme.money(t.net_value, t.currency) for t in totals[1:]),
                    10, color='text_muted').pack(anchor='w')
        else:
            lbl(body, "Aucun actif", 14, color='text_faint').pack(anchor='w', pady=(theme.pad(16), 0))
            lbl(body, "Ouvrez le portefeuille pour en ajouter", 10,
                color='text_muted').pack(anchor='w')

        lbl(body, "Ouvrir  →", 10, 'bold', 'accent_text').pack(anchor='w', pady=(theme.pad(14), 0))

        make_clickable(card, lambda n=name: self.navigate_to_page(n))
        return card

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def on_show(self):
        """Au retour sur l'accueil, les totaux peuvent avoir changé"""
        self.rebuild()

    def focus_create(self):
        try:
            self.new_input.focus()
        except (AttributeError, tk.TclError):
            pass

    def create_new_page(self):
        """Crée un nouveau portefeuille"""
        page_name = self.new_input.get().strip()

        if not page_name:
            self.new_input.mark_error(True)
            toast(self.frame, "Veuillez entrer un nom pour le portefeuille", 'error')
            return

        existing = [p.lower() for p in get_all_pages()] + list(RESERVED_PAGES)
        if page_name.lower() in existing:
            self.new_input.mark_error(True)
            toast(self.frame, f"« {page_name} » existe déjà ou est un nom réservé", 'error')
            return

        # Le PageManager enregistre la page, crée l'entrée de la barre latérale et l'ouvre
        ok = self.page_manager.add_new_page(page_name) if self.page_manager else add_page(page_name)
        if ok:
            toast(self.frame, f"Portefeuille « {display_name(page_name)} » créé", 'success')
        else:
            toast(self.frame, "Impossible de créer le portefeuille", 'error')

    def delete_page(self, page_name: str):
        """Supprime un portefeuille après confirmation"""
        file_name = page_name.replace('_', '-')
        confirm(
            self.frame,
            "Supprimer le portefeuille",
            f"Voulez-vous vraiment supprimer « {display_name(page_name)} » ?\n\n"
            f"Les données restent conservées dans data/{file_name}.json "
            f"et pourront être restaurées plus tard.",
            confirm_text="Supprimer", danger=True,
            on_confirm=lambda: self._do_delete(page_name),
        )

    def _do_delete(self, page_name: str):
        if self.page_manager:
            self.page_manager.remove_page(page_name)
        self.rebuild()
        toast(self.frame, f"Portefeuille « {display_name(page_name)} » supprimé", 'info')

    def navigate_to_page(self, page_name: str):
        """Navigue vers un portefeuille"""
        if self.page_manager:
            self.page_manager.load_page(page_name)
