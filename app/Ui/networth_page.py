#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Patrimoine - valeur nette consolidée, évolution, répartition et comparaison à un indice
"""

import tkinter as tk
from datetime import date, timedelta
from typing import List, Optional, Tuple

from app.Ui.base_page import BasePage
from app.Ui.charts import DonutChart, LineChart, bar_rows, short_money
from app.Ui.theme import theme
from app.Ui.widgets import (
    Badge, Button, Card, ScrollFrame, Segmented, StatCard, display_name, lbl,
)
from app.backend.history import (
    NetWorthSeries, build_series, compute_benchmark, take_snapshot,
)
from app.backend.networth import CONCENTRATION_ALERT, NetWorth, compute_networth

RANGES = [('1M', "1 mois", 31), ('3M', "3 mois", 92), ('1A', "1 an", 366), ('3A', "3 ans", 1096),
          ('ALL', "Tout", None)]
BENCHMARKS = [('IWDA.AS', "MSCI World (IWDA)"), ('^GSPC', "S&P 500"), ('^STOXX50E', "Euro Stoxx 50")]
DIMENSIONS = [('class', "Classe d'actifs"), ('currency', "Devise"), ('platform', "Plateforme"),
              ('portfolio', "Portefeuille")]


class NetWorthPage(BasePage):
    """Vue d'ensemble du patrimoine"""

    def __init__(self, parent_frame: tk.Frame, page_manager=None):
        self.page_manager = page_manager
        self._range = '1A'
        self._dimension = 'class'
        self.nw: Optional[NetWorth] = None
        self.series: Optional[NetWorthSeries] = None
        super().__init__(parent_frame)
        self.build()

    def on_show(self):
        self.rebuild()

    # ------------------------------------------------------------------
    def build(self):
        bg = theme.c('bg')
        base = theme.s['default_currency']
        self.scroll = ScrollFrame(self.frame, max_width=1500)
        self.scroll.pack(fill=tk.BOTH, expand=True)
        page = tk.Frame(self.scroll.inner, bg=bg)
        page.pack(fill=tk.X, padx=theme.pad(36), pady=theme.pad(28))

        self.nw = compute_networth(base)
        self.series = build_series(base, self.nw)
        if not self.nw.partial:
            take_snapshot(self.nw)

        self._header(page, base)
        self._warnings(page)
        self._kpis(page, base)
        self._history_card(page, base)
        row = tk.Frame(page, bg=bg)
        row.pack(fill=tk.X, pady=(theme.pad(16), 0))
        row.grid_columnconfigure(0, weight=3, uniform='alloc')
        row.grid_columnconfigure(1, weight=2, uniform='alloc')
        self._allocation_card(row, base).grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        self._concentration_card(row, base).grid(row=0, column=1, sticky='nsew', padx=(8, 0))
        self._benchmark_card(page, base)

    # ------------------------------------------------------------------
    def _header(self, parent, base: str):
        bg = theme.c('bg')
        head = tk.Frame(parent, bg=bg)
        head.pack(fill=tk.X)
        left = tk.Frame(head, bg=bg)
        left.pack(side=tk.LEFT)
        lbl(left, "Patrimoine", 28, 'bold').pack(anchor='w')
        lbl(left, f"Valeur nette consolidée en {base}  ·  actifs − dettes", 12,
            color='text_muted').pack(anchor='w')
        right = tk.Frame(head, bg=bg)
        right.pack(side=tk.RIGHT, anchor='n')
        status = self.page_manager.price_status if self.page_manager else ''
        lbl(right, status, 10, color='text_muted').pack(side=tk.LEFT, padx=(0, 10))
        Button(right, "↻  Actualiser", self._refresh, variant='secondary').pack(side=tk.LEFT)

    def _refresh(self):
        if self.page_manager:
            self.page_manager.refresh_prices(manual=True)

    def _warnings(self, parent):
        messages = []
        if self.nw.missing_currencies:
            messages.append("Taux de change indisponible pour " + ", ".join(self.nw.missing_currencies) +
                            " : ces montants sont exclus du total. Cliquez sur Actualiser.")
        if self.nw.price_missing:
            messages.append(f"{self.nw.price_missing} actif(s) coté(s) sans prix : valorisés à leur coût.")
        for text in messages:
            card = Card(parent, padding=12, bg=theme.c('danger_soft'), border=theme.c('danger'))
            card.pack(fill=tk.X, pady=(theme.pad(14), 0))
            lbl(card.body, "⚠  " + text, 11, color='danger', wraplength=1100, justify='left').pack(anchor='w')

    def _kpis(self, parent, base: str):
        bg = theme.c('bg')
        nw = self.nw
        grid = tk.Frame(parent, bg=bg)
        grid.pack(fill=tk.X, pady=(theme.pad(20), 0))
        for i in range(4):
            grid.grid_columnconfigure(i, weight=1, uniform='nwk')

        change_txt, change_color = "Pas encore d'historique", 'text_muted'
        past = self._value_at(date.today() - timedelta(days=30))
        if past is not None and abs(past) > 1e-6:
            delta = nw.net_worth - past
            change_txt = (f"{theme.money_signed(delta, base)} ({theme.pct(delta / abs(past) * 100)}) sur 30 jours")
            change_color = theme.pnl_color(delta)

        StatCard(grid, "Valeur nette", theme.money(nw.net_worth, base), change_txt,
                 color=theme.c('accent'), sub_color=change_color).grid(
            row=0, column=0, sticky='nsew', padx=(0, 8))
        StatCard(grid, "Actifs", theme.money(nw.assets, base), f"{nw.n_assets} actif(s)",
                 color=theme.c('success')).grid(row=0, column=1, sticky='nsew', padx=8)
        StatCard(grid, "Dettes", theme.money(nw.debt, base),
                 f"liées {short_money(nw.asset_debt)}  ·  libres {short_money(nw.liabilities)}",
                 color=theme.c('danger')).grid(row=0, column=2, sticky='nsew', padx=8)
        StatCard(grid, "Revenus passifs", theme.money(nw.income_12m, base),
                 f"12 derniers mois  ·  ≈ {theme.money(nw.income_12m / 12, base)} / mois",
                 color=theme.c('warning')).grid(row=0, column=3, sticky='nsew', padx=(8, 0))

    def _value_at(self, target: date) -> Optional[float]:
        """Valeur nette du point de la série le plus proche d'une date passée (None sans historique)"""
        points = self.series.points if self.series else []
        if not points or points[0][0] > target:
            return None
        return min(points, key=lambda p: abs((p[0] - target).days))[1]

    # ------------------------------------------------------------------
    def _history_card(self, parent, base: str):
        card = Card(parent, padding=20)
        card.pack(fill=tk.X, pady=(theme.pad(16), 0))
        body = card.body
        head = tk.Frame(body, bg=card.card_bg)
        head.pack(fill=tk.X, pady=(0, 10))
        lbl(head, "Évolution de la valeur nette", 15, 'bold').pack(side=tk.LEFT)
        Segmented(head, [(k, label) for k, label, _ in RANGES], self._range,
                  self._on_range).pack(side=tk.RIGHT)

        points = self._range_points()
        chart = LineChart(body, height=300)
        chart.pack(fill=tk.X)
        boundary = self.series.real_from
        chart.set_data([
            {'name': "Valeur nette", 'color': theme.c('accent'), 'width': 3,
             'points': [(d, net) for d, net, _, _ in points], 'dash_before': boundary},
            {'name': "Actifs", 'color': theme.c('success'), 'width': 1,
             'points': [(d, a) for d, _, a, _ in points], 'dash_before': boundary},
            {'name': "Dettes", 'color': theme.c('danger'), 'width': 1,
             'points': [(d, debt) for d, _, _, debt in points], 'dash_before': boundary},
        ], base)
        if self.series.reconstructed:
            lbl(body, f"Avant le {boundary.strftime('%d/%m/%Y')}, la courbe (pointillés) est estimée à partir de vos "
                      "ordres, des cours Yahoo, des taux d'intérêt et de l'amortissement des prêts. "
                      "À partir de maintenant, un instantané réel est enregistré chaque jour.",
                10, color='text_muted', wraplength=1100, justify='left').pack(anchor='w', pady=(10, 0))

    def _on_range(self, key: str):
        self._range = key
        self.rebuild()

    def _range_points(self) -> List[Tuple[date, float, float, float]]:
        points = self.series.points
        days = next(d for k, _, d in RANGES if k == self._range)
        if days is not None:
            cutoff = date.today() - timedelta(days=days)
            kept = [p for p in points if p[0] >= cutoff]
            before = [p for p in points if p[0] < cutoff]
            if before and kept:
                kept.insert(0, before[-1])
            points = kept or points[-2:]
        return points

    # ------------------------------------------------------------------
    def _allocation_card(self, parent, base: str) -> Card:
        card = Card(parent, padding=20)
        body = card.body
        head = tk.Frame(body, bg=card.card_bg)
        head.pack(fill=tk.X, pady=(0, 12))
        lbl(head, "Répartition des actifs", 15, 'bold').pack(side=tk.LEFT)
        Segmented(head, DIMENSIONS, self._dimension, self._on_dimension).pack(side=tk.RIGHT)

        slices = getattr(self.nw, {'class': 'by_class', 'currency': 'by_currency',
                                   'platform': 'by_platform', 'portfolio': 'by_portfolio'}[self._dimension])
        total = sum(s.value for s in slices)
        if total <= 0:
            lbl(body, "Aucun actif à répartir pour l'instant.", 11, color='text_muted').pack(anchor='w', pady=30)
            return card
        row = tk.Frame(body, bg=card.card_bg)
        row.pack(fill=tk.X)
        donut = DonutChart(row, size=200, thickness=30)
        donut.pack(side=tk.LEFT, padx=(0, 24))
        donut.set_data([(s.label, s.value, s.color) for s in slices],
                       short_money(total, base), "actifs bruts")
        items = []
        for s in slices[:8]:
            label = display_name(s.label) if self._dimension == 'portfolio' else s.label
            items.append((label, s.value, s.color, s.value / total * 100))
        bar_rows(row, items, lambda v: theme.money(v, base)).pack(side=tk.LEFT, fill=tk.X, expand=True)
        return card

    def _on_dimension(self, key: str):
        self._dimension = key
        self.rebuild()

    def _concentration_card(self, parent, base: str) -> Card:
        card = Card(parent, padding=20)
        body = card.body
        lbl(body, "Plus grosses positions", 15, 'bold').pack(anchor='w', pady=(0, 12))
        holdings = self.nw.holdings[:8]
        if not holdings:
            lbl(body, "Aucune position.", 11, color='text_muted').pack(anchor='w', pady=30)
            return card
        items = [(h.name, h.value, h.color, h.weight) for h in holdings]
        bar_rows(body, items, lambda v: theme.money(v, base)).pack(fill=tk.X)
        top = holdings[0]
        top3 = sum(h.weight for h in holdings[:3])
        if top.weight >= CONCENTRATION_ALERT:
            Badge(body, f"⚠ {top.name} pèse {theme.pct(top.weight, 0, signed=False)} de vos actifs",
                  'warning').pack(anchor='w', pady=(12, 0))
        lbl(body, f"Les 3 premières positions représentent {theme.pct(top3, 0, signed=False)} des actifs.",
            10, color='text_muted').pack(anchor='w', pady=(8, 0))
        return card

    # ------------------------------------------------------------------
    def _benchmark_card(self, parent, base: str):
        card = Card(parent, padding=20)
        card.pack(fill=tk.X, pady=(theme.pad(16), 0))
        body = card.body
        symbol = theme.s['benchmark']
        head = tk.Frame(body, bg=card.card_bg)
        head.pack(fill=tk.X, pady=(0, 6))
        lbl(head, "Vos actifs cotés vs un indice", 15, 'bold').pack(side=tk.LEFT)
        options = list(BENCHMARKS)
        if symbol not in dict(options):
            options.append((symbol, symbol))
        Segmented(head, options, symbol, self._on_benchmark).pack(side=tk.RIGHT)
        lbl(body, "Chaque achat et chaque vente d'action, d'ETF ou de crypto est rejoué dans l'indice au même jour. "
                  "Immobilier, épargne et liquidités sont exclus.",
            10, color='text_muted', wraplength=1100, justify='left').pack(anchor='w', pady=(0, 12))

        result = compute_benchmark(base, symbol)
        if not result.available:
            lbl(body, result.reason or "Comparaison indisponible.", 11, color='text_muted').pack(anchor='w', pady=16)
            return
        diff = result.difference
        verdict = "au-dessus" if diff > 0 else "en dessous"
        tiles = tk.Frame(body, bg=card.card_bg)
        tiles.pack(fill=tk.X, pady=(0, 10))
        for i in range(4):
            tiles.grid_columnconfigure(i, weight=1, uniform='bm')
        data = [
            ("Votre valeur", theme.money(result.actual_value, base), f"depuis le {result.since.strftime('%d/%m/%Y')}", 'text'),
            ("Même flux dans l'indice", theme.money(result.index_value, base), f"{result.n_flows} opération(s)", 'text'),
            ("Écart", theme.money_signed(diff, base), f"vous êtes {verdict} de l'indice", theme.pnl_color(diff)),
            ("Rendement annualisé",
             f"{theme.pct(result.actual_irr * 100 if result.actual_irr is not None else None, 1)}",
             f"indice : {theme.pct(result.index_irr * 100 if result.index_irr is not None else None, 1)}",
             theme.pnl_color(result.actual_irr)),
        ]
        for i, (label, value, sub, color) in enumerate(data):
            cell = tk.Frame(tiles, bg=card.card_bg)
            cell.grid(row=0, column=i, sticky='nw', padx=(0, 12))
            lbl(cell, label.upper(), 9, 'bold', 'text_muted').pack(anchor='w')
            lbl(cell, value, 16, 'bold', color).pack(anchor='w', pady=(2, 0))
            lbl(cell, sub, 10, color='text_muted').pack(anchor='w')

        chart = LineChart(body, height=260)
        chart.pack(fill=tk.X)
        chart.set_data([
            {'name': "Vos actifs cotés", 'color': theme.c('accent'), 'width': 3,
             'points': [(d, a) for d, a, _ in result.points]},
            {'name': "Si placé dans l'indice", 'color': theme.c('warning'), 'width': 2,
             'points': [(d, i) for d, _, i in result.points]},
        ], base)

    def _on_benchmark(self, key: str):
        theme.set(notify=False, benchmark=key)
        if self.page_manager:
            self.page_manager.refresh_prices()      # télécharge l'historique du nouvel indice
        self.rebuild()
