#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Dettes - dettes indépendantes d'un actif + vue des dettes rattachées aux actifs
"""

import tkinter as tk

from app.Ui.base_page import BasePage
from app.Ui.finance_dialogs import LiabilityDialog
from app.Ui.theme import theme
from app.Ui.widgets import (
    Badge, Button, Card, ScrollFrame, StatCard, confirm, display_name, lbl, toast,
)
from app.backend.networth import compute_networth
from app.backend.portfolio import RESERVED_PAGES, load_page_metrics
from app.utils import LIABILITY_KINDS, delete_liability
from app.utils.json_utils import get_all_pages


class LiabilitiesPage(BasePage):
    def __init__(self, parent_frame: tk.Frame, page_manager=None):
        self.page_manager = page_manager
        super().__init__(parent_frame)
        self.build()

    def on_show(self):
        self.rebuild()

    def build(self):
        bg = theme.c('bg')
        base = theme.s['default_currency']
        self.scroll = ScrollFrame(self.frame, max_width=1300)
        self.scroll.pack(fill=tk.BOTH, expand=True)
        page = tk.Frame(self.scroll.inner, bg=bg)
        page.pack(fill=tk.X, padx=theme.pad(36), pady=theme.pad(28))
        nw = compute_networth(base)

        head = tk.Frame(page, bg=bg)
        head.pack(fill=tk.X)
        left = tk.Frame(head, bg=bg)
        left.pack(side=tk.LEFT)
        lbl(left, "Dettes", 28, 'bold').pack(anchor='w')
        lbl(left, "Crédit conso, prêt à un proche, carte, découvert… et vue des dettes liées aux actifs",
            12, color='text_muted').pack(anchor='w')
        Button(head, "＋  Ajouter une dette", lambda: LiabilityDialog(self.frame, self.rebuild),
               variant='primary', size='lg').pack(side=tk.RIGHT)

        monthly = sum(v.state.monthly_total for v in nw.liability_views
                      if v.state.active and v.liability.get('currency') == base)
        grid = tk.Frame(page, bg=bg)
        grid.pack(fill=tk.X, pady=(theme.pad(20), theme.pad(8)))
        for i in range(3):
            grid.grid_columnconfigure(i, weight=1, uniform='lk')
        StatCard(grid, "Dettes indépendantes", theme.money(nw.liabilities, base),
                 f"{len(nw.liability_views)} dette(s)", color=theme.c('danger')).grid(
            row=0, column=0, sticky='nsew', padx=(0, 8))
        StatCard(grid, "Dettes liées aux actifs", theme.money(nw.asset_debt, base),
                 "prêt immobilier, marge…", color=theme.c('warning')).grid(row=0, column=1, sticky='nsew', padx=8)
        StatCard(grid, "Mensualités (dettes libres)", theme.money(monthly, base),
                 f"en {base}, assurance incluse", color=theme.c('accent')).grid(
            row=0, column=2, sticky='nsew', padx=(8, 0))

        lbl(page, "Dettes indépendantes", 16, 'bold').pack(anchor='w', pady=(theme.pad(20), theme.pad(8)))
        if not nw.liability_views:
            empty = Card(page, padding=32)
            empty.pack(fill=tk.X)
            lbl(empty.body, "Aucune dette indépendante", 14, 'bold', anchor='center').pack(fill=tk.X)
            lbl(empty.body, "Ajoutez un crédit à la consommation, une carte ou un prêt d'un proche pour qu'il "
                            "soit déduit de votre patrimoine.", 11, color='text_muted', anchor='center',
                wraplength=600).pack(pady=(6, 0))
        for view in nw.liability_views:
            self._liability_card(page, view)

        linked = self._linked_debts()
        if linked:
            lbl(page, "Dettes rattachées à un actif (lecture seule)", 16, 'bold').pack(
                anchor='w', pady=(theme.pad(24), theme.pad(8)))
            card = Card(page, padding=18)
            card.pack(fill=tk.X)
            for page_name, asset_name, state, cur in linked:
                row = tk.Frame(card.body, bg=card.card_bg)
                row.pack(fill=tk.X, pady=theme.pad(4))
                lbl(row, f"{asset_name}", 12, 'bold').pack(side=tk.LEFT)
                lbl(row, f"  ·  {display_name(page_name)}  ·  {state.label or 'Dette'}", 11,
                    color='text_muted').pack(side=tk.LEFT)
                lbl(row, theme.money(state.balance, cur), 12, 'bold', 'danger', anchor='e').pack(side=tk.RIGHT)
            lbl(card.body, "Pour les modifier : ouvrez le portefeuille, puis ✎ sur l'actif.", 10,
                color='text_muted').pack(anchor='w', pady=(8, 0))

    def _linked_debts(self):
        result = []
        for name in get_all_pages():
            if name in RESERVED_PAGES:
                continue
            for m in load_page_metrics(name):
                for state in m.loans:
                    if state.balance > 0:
                        result.append((name, m.name, state, m.currency))
        return result

    def _liability_card(self, parent, view):
        l, s = view.liability, view.state
        cur = l.get('currency') or ''
        card = Card(parent, padding=18)
        card.pack(fill=tk.X, pady=(0, theme.pad(10)))
        surface = card.card_bg
        top = tk.Frame(card.body, bg=surface)
        top.pack(fill=tk.X)
        titles = tk.Frame(top, bg=surface)
        titles.pack(side=tk.LEFT)
        line = tk.Frame(titles, bg=surface)
        line.pack(anchor='w')
        lbl(line, l.get('name', ''), 14, 'bold').pack(side=tk.LEFT)
        Badge(line, LIABILITY_KINDS.get(l.get('kind'), '').split(' (')[0], 'danger').pack(side=tk.LEFT, padx=10)
        if not s.active and l.get('kind') != 'manual':
            Badge(line, "Remboursée", 'success').pack(side=tk.LEFT)
        details = []
        if l.get('kind') != 'manual':
            details.append(f"{theme.number(s.annual_rate, 2)} % · emprunté {theme.money(s.principal, cur)}")
            if s.active:
                details.append(f"mensualité {theme.money(s.monthly_total, cur)}")
            if s.months_remaining is not None and s.active:
                details.append(f"{s.months_remaining} mois restants")
            details.append(f"intérêts payés {theme.money(s.interest_paid, cur)}")
        elif s.annual_rate:
            details.append(f"{theme.number(s.annual_rate, 2)} %")
        if l.get('notes'):
            details.append(str(l['notes']))
        lbl(titles, "  ·  ".join(details), 10, color='text_muted').pack(anchor='w', pady=(4, 0))

        actions = tk.Frame(top, bg=surface)
        actions.pack(side=tk.RIGHT)
        Button(actions, "✎", lambda: LiabilityDialog(self.frame, self.rebuild, l), variant='secondary',
               size='sm').pack(side=tk.LEFT, padx=(0, 6))
        Button(actions, "✕", lambda: self._delete(l), variant='danger_ghost', size='sm').pack(side=tk.LEFT)
        lbl(top, theme.money(view.balance, cur), 18, 'bold', 'danger', anchor='e').pack(side=tk.RIGHT, padx=24)

        if l.get('kind') == 'amortizing' and s.principal > 0:
            pct = min(100.0, s.principal_repaid / s.principal * 100)
            bar = tk.Canvas(card.body, height=8, bg=surface, highlightthickness=0, bd=0)
            bar.pack(fill=tk.X, pady=(12, 2))

            def draw(event=None, c=bar, p=pct):
                c.delete('all')
                w = c.winfo_width()
                c.create_rectangle(0, 0, w, 8, fill=theme.c('surface_alt'), outline='')
                c.create_rectangle(0, 0, max(3, w * p / 100), 8, fill=theme.c('success'), outline='')

            bar.bind('<Configure>', draw)
            lbl(card.body, f"{theme.pct(pct, 0, signed=False)} remboursé", 10, color='text_muted').pack(anchor='w')

    def _delete(self, liability: dict):
        confirm(self.frame, "Supprimer la dette",
                f"Supprimer « {liability.get('name', '')} » ? Elle ne sera plus déduite de votre patrimoine.",
                confirm_text="Supprimer", danger=True,
                on_confirm=lambda: self._do_delete(liability))

    def _do_delete(self, liability: dict):
        delete_liability(liability['id'])
        self.rebuild()
        toast(self.frame, "Dette supprimée", 'info')
