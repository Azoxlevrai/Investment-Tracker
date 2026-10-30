#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Revenus - dividendes, intérêts, loyers encaissés et revenus passifs
"""

import tkinter as tk
from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, List, Tuple

from app.Ui.asset_dialogs import fmt_date
from app.Ui.base_page import BasePage
from app.Ui.charts import BarChart, bar_rows
from app.Ui.finance_dialogs import IncomeDialog
from app.Ui.theme import theme
from app.Ui.widgets import (
    Badge, Button, Card, ScrollFrame, Segmented, StatCard, confirm, display_name, lbl, toast,
)
from app.backend.networth import compute_networth
from app.backend.portfolio import RESERVED_PAGES
from app.backend.prices import prices
from app.math.finance import parse_date, to_float
from app.utils import INCOME_KINDS, delete_income_by_id, get_assets
from app.utils.json_utils import get_all_pages

KIND_COLORS = {'dividend': '#3b82f6', 'interest': '#10b981', 'rent': '#ec4899', 'other': '#f59e0b'}
MONTHS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']


class IncomePage(BasePage):
    def __init__(self, parent_frame: tk.Frame, page_manager=None):
        self.page_manager = page_manager
        self._filter = 'all'
        super().__init__(parent_frame)
        self.build()

    def on_show(self):
        self.rebuild()

    def _entries(self) -> List[dict]:
        """Tous les revenus, du plus récent au plus ancien, avec leur actif"""
        entries = []
        for page in get_all_pages():
            if page in RESERVED_PAGES:
                continue
            for asset in get_assets(page):
                for e in asset.get('dividends') or []:
                    d = parse_date(e.get('date'))
                    if d:
                        entries.append({'page': page, 'asset': asset, 'entry': e, 'date': d,
                                        'amount': to_float(e.get('amount')), 'kind': e.get('kind', 'dividend'),
                                        'currency': e.get('currency') or asset.get('currency') or ''})
        return sorted(entries, key=lambda x: x['date'], reverse=True)

    def _choices(self) -> List[Tuple[str, dict]]:
        result = []
        for page in get_all_pages():
            if page not in RESERVED_PAGES:
                result.extend((page, a) for a in get_assets(page) if not a.get('closed'))
        return result

    def build(self):
        bg = theme.c('bg')
        base = theme.s['default_currency']
        self.scroll = ScrollFrame(self.frame, max_width=1300)
        self.scroll.pack(fill=tk.BOTH, expand=True)
        page = tk.Frame(self.scroll.inner, bg=bg)
        page.pack(fill=tk.X, padx=theme.pad(36), pady=theme.pad(28))

        head = tk.Frame(page, bg=bg)
        head.pack(fill=tk.X)
        left = tk.Frame(head, bg=bg)
        left.pack(side=tk.LEFT)
        lbl(left, "Revenus", 28, 'bold').pack(anchor='w')
        lbl(left, "Dividendes, intérêts et loyers encaissés", 12, color='text_muted').pack(anchor='w')
        Button(head, "＋  Ajouter un revenu", self._add, variant='primary', size='lg').pack(side=tk.RIGHT)

        entries = self._entries()
        today = date.today()
        nw = compute_networth(base)

        def converted(e):
            return prices.convert(e['amount'], e['currency'], base)

        year_ago = today - timedelta(days=365)
        last12 = [(e, converted(e)) for e in entries if year_ago < e['date'] <= today]
        total12 = sum(v for _, v in last12 if v is not None)
        month_total = sum(v for e, v in last12 if v is not None and (e['date'].year, e['date'].month) == (today.year, today.month))
        yield_pct = (total12 / nw.assets * 100) if nw.assets > 0 else None
        skipped = sum(1 for _, v in last12 if v is None)

        grid = tk.Frame(page, bg=bg)
        grid.pack(fill=tk.X, pady=(theme.pad(20), theme.pad(8)))
        for i in range(4):
            grid.grid_columnconfigure(i, weight=1, uniform='ic')
        StatCard(grid, "12 derniers mois", theme.money(total12, base), f"{len(last12)} encaissement(s)",
                 color=theme.c('success'), value_color='success').grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        StatCard(grid, "Moyenne mensuelle", theme.money(total12 / 12, base), "revenus passifs / mois",
                 color=theme.c('accent')).grid(row=0, column=1, sticky='nsew', padx=8)
        StatCard(grid, "Ce mois-ci", theme.money(month_total, base), MONTHS[today.month - 1] + f" {today.year}",
                 color=theme.c('warning')).grid(row=0, column=2, sticky='nsew', padx=8)
        StatCard(grid, "Rendement des revenus", theme.pct(yield_pct, 2, signed=False),
                 "revenus 12 mois / actifs", color=theme.c('danger')).grid(row=0, column=3, sticky='nsew', padx=(8, 0))
        if skipped:
            lbl(page, f"{skipped} revenu(s) en devise sans taux de change exclus des totaux (cliquez sur Actualiser).",
                10, color='warning').pack(anchor='w')

        # graphique mensuel + répartition par type
        row = tk.Frame(page, bg=bg)
        row.pack(fill=tk.X, pady=(theme.pad(12), 0))
        row.grid_columnconfigure(0, weight=3, uniform='ir')
        row.grid_columnconfigure(1, weight=2, uniform='ir')
        chart_card = Card(row, padding=20)
        chart_card.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        lbl(chart_card.body, "Revenus par mois (12 derniers mois)", 15, 'bold').pack(anchor='w', pady=(0, 10))
        monthly: Dict[Tuple[int, int], float] = defaultdict(float)
        for e, v in last12:
            if v is not None:
                monthly[(e['date'].year, e['date'].month)] += v
        items = []
        y, m = today.year, today.month
        keys = []
        for _ in range(12):
            keys.append((y, m))
            m -= 1
            if m == 0:
                y, m = y - 1, 12
        for (y, m) in reversed(keys):
            items.append((MONTHS[m - 1], monthly.get((y, m), 0.0), theme.c('accent')))
        chart = BarChart(chart_card.body, height=210)
        chart.pack(fill=tk.X)
        chart.set_data(items)

        kind_card = Card(row, padding=20)
        kind_card.grid(row=0, column=1, sticky='nsew', padx=(8, 0))
        lbl(kind_card.body, "Par type de revenu", 15, 'bold').pack(anchor='w', pady=(0, 10))
        by_kind: Dict[str, float] = defaultdict(float)
        for e, v in last12:
            if v is not None:
                by_kind[e['kind']] += v
        if total12 > 0:
            bar_rows(kind_card.body, [(INCOME_KINDS.get(k, k), v, KIND_COLORS.get(k, '#64748b'), v / total12 * 100)
                                      for k, v in sorted(by_kind.items(), key=lambda kv: -kv[1])],
                     lambda v: theme.money(v, base)).pack(fill=tk.X)
            by_asset: Dict[str, float] = defaultdict(float)
            for e, v in last12:
                if v is not None:
                    by_asset[e['asset'].get('name', '')] += v
            top = max(by_asset.items(), key=lambda kv: kv[1])
            lbl(kind_card.body, f"Premier contributeur : {top[0]} ({theme.pct(top[1] / total12 * 100, 0, signed=False)})",
                10, color='text_muted').pack(anchor='w', pady=(10, 0))
        else:
            lbl(kind_card.body, "Aucun revenu sur les 12 derniers mois.", 11, color='text_muted').pack(anchor='w', pady=30)

        # liste
        head2 = tk.Frame(page, bg=bg)
        head2.pack(fill=tk.X, pady=(theme.pad(22), theme.pad(8)))
        lbl(head2, "Historique des revenus", 16, 'bold').pack(side=tk.LEFT)
        Segmented(head2, [('all', "Tous")] + list(INCOME_KINDS.items()), self._filter,
                  self._on_filter).pack(side=tk.RIGHT)
        shown = [e for e in entries if self._filter in ('all', e['kind'])]
        if not shown:
            empty = Card(page, padding=32)
            empty.pack(fill=tk.X)
            lbl(empty.body, "Aucun revenu enregistré", 14, 'bold', anchor='center').pack(fill=tk.X)
            lbl(empty.body, "Enregistrez un dividende, des intérêts ou un loyer : ils sont comptés dans le "
                            "rendement total de l'actif.", 11, color='text_muted', anchor='center',
                wraplength=600).pack(pady=(6, 0))
            return
        card = Card(page, padding=14)
        card.pack(fill=tk.X)
        for e in shown[:200]:
            line = tk.Frame(card.body, bg=card.card_bg)
            line.pack(fill=tk.X, pady=theme.pad(4))
            lbl(line, fmt_date(e['date']), 11, width=11).pack(side=tk.LEFT)
            Badge(line, INCOME_KINDS.get(e['kind'], e['kind']), KIND_COLORS.get(e['kind'], '#64748b')).pack(side=tk.LEFT)
            lbl(line, f"   {e['asset'].get('name', '')}", 11, 'bold').pack(side=tk.LEFT)
            lbl(line, f"  ·  {display_name(e['page'])}", 10, color='text_muted').pack(side=tk.LEFT)
            note = e['entry'].get('note')
            if note:
                lbl(line, f"  ·  {note}", 10, color='text_muted').pack(side=tk.LEFT)
            Button(line, "✕", lambda x=e: self._delete(x), variant='danger_ghost', size='sm').pack(side=tk.RIGHT)
            lbl(line, theme.money(e['amount'], e['currency']), 12, 'bold', 'success', anchor='e').pack(
                side=tk.RIGHT, padx=16)

    def _on_filter(self, key: str):
        self._filter = key
        self.rebuild()

    def _add(self):
        choices = self._choices()
        if not choices:
            toast(self.frame, "Ajoutez d'abord un actif dans un portefeuille", 'error')
            return
        IncomeDialog(self.frame, self.rebuild, choices)

    def _delete(self, e: dict):
        confirm(self.frame, "Supprimer le revenu",
                f"Supprimer ce revenu de {theme.money(e['amount'], e['currency'])} du {fmt_date(e['date'])} ?",
                confirm_text="Supprimer", danger=True, on_confirm=lambda: self._do_delete(e))

    def _do_delete(self, e: dict):
        delete_income_by_id(e['page'], e['asset']['id'], e['entry'].get('id', ''))
        self.rebuild()
        toast(self.frame, "Revenu supprimé", 'info')
