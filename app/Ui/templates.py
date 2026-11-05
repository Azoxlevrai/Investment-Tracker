#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Template - Modèle pour toutes les pages de portefeuille

Cette page permet de :
- Voir la valeur, le P&L et la dette du portefeuille (indicateurs)
- Lister les actifs en grandes lignes détaillées, triables et filtrables par type
- Acheter / vendre (ou verser / retirer), modifier, supprimer chaque actif
- Déplier un actif pour voir tous ses indicateurs calculés et son carnet d'ordres

Tout est calculé à partir des ordres, des dettes et du dernier prix connu
(app/backend/portfolio.py) : aucune valeur calculée n'est stockée.
"""

import tkinter as tk
from datetime import date
from tkinter import ttk
from typing import Dict, List, Optional

from app.Ui.asset_dialogs import (
    AssetFormDialog, BalanceDialog, OrderDialog, ValueDialog, action_labels, fmt_date,
)
from app.Ui.finance_dialogs import IncomeDialog
from app.Ui.base_page import BasePage
from app.Ui.theme import theme
from app.Ui.widgets import (
    F, Avatar, Badge, Button, Card, ScrollFrame, Segmented, StatCard, TextInput,
    confirm, display_name, lbl, make_clickable, toast,
)
from app.backend.portfolio import AssetMetrics, load_page_metrics, summarize
from app.math.bonds import coupon_dates
from app.math.finance import is_buy, parse_date, parse_fees, to_float
from app.utils import (
    ASSET_TYPES, BOND_FREQUENCIES, add_income_by_id, create_dividend, delete_order_by_id, get_assets,
    remove_asset_by_id,
)

# Colonnes de la liste (largeur minimale, poids) : les mêmes pour l'en-tête et les lignes
COLS = [(230, 5), (115, 2), (125, 2), (90, 1), (95, 1), (215, 0)]

SORT_OPTIONS = [
    ('value', "Valeur actuelle"),
    ('cost', "Total investi"),
    ('pnl', "P&L total (montant)"),
    ('pnl_pct', "P&L total (%)"),
    ('annualized', "P&L annualisé (%)"),
    ('weight', "Poids dans le portefeuille"),
    ('net_value', "Valeur nette (après dette)"),
    ('name', "Nom"),
    ('date', "Date d'ouverture"),
]

SORT_FUNCS = {
    'value': lambda m: m.value,
    'cost': lambda m: m.cost_basis,
    'pnl': lambda m: m.total_pnl,
    'pnl_pct': lambda m: m.total_pnl_pct,
    'annualized': lambda m: m.annualized,
    'weight': lambda m: m.weight,
    'net_value': lambda m: m.net_value,
    'name': lambda m: m.name.lower(),
    'date': lambda m: m.first_date,
}

# En-têtes cliquables : (clé de tri, texte, alignement)
HEADERS = [
    ('name', "ACTIF", 'w'), ('value', "VALEUR", 'e'), ('pnl', "P&L TOTAL", 'e'),
    ('annualized', "ANNUALISÉ", 'e'), ('weight', "POIDS", 'e'), (None, "", 'e'),
]


def format_duration(days: int) -> str:
    if days < 31:
        return f"{days} jour{'s' if days > 1 else ''}"
    months = int(days / 30.4375)
    years, months = divmod(months, 12)
    parts = []
    if years:
        parts.append(f"{years} an{'s' if years > 1 else ''}")
    if months:
        parts.append(f"{months} mois")
    return " ".join(parts) or "1 mois"


class TemplatePage(BasePage):
    """
    Page template pour gérer un portefeuille d'assets

    Chaque instance de cette page est associée à un nom de page
    et charge ses données depuis data/<page_name>.json
    """

    def __init__(self, parent_frame: tk.Frame, page_name: str = None, page_manager=None):
        self.page_name = page_name or "template"
        self.page_manager = page_manager
        self.metrics: List[AssetMetrics] = []
        self._rows: Dict[str, dict] = {}
        self._expanded = set()
        self._query = ''
        self._type_filter = 'all'
        self._sort_key = 'value'
        self._sort_desc = True
        super().__init__(parent_frame)
        self.build()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def build(self):
        bg = theme.c('bg')
        outer = tk.Frame(self.frame, bg=bg)
        outer.pack(fill=tk.BOTH, expand=True, padx=theme.pad(36), pady=theme.pad(28))

        # --- En-tête : avatar + titre, prix, bouton d'ajout
        header = tk.Frame(outer, bg=bg)
        header.pack(fill=tk.X)
        Avatar(header, self.page_name, size=52).pack(side=tk.LEFT)
        titles = tk.Frame(header, bg=bg)
        titles.pack(side=tk.LEFT, padx=16)
        lbl(titles, display_name(self.page_name), 28, 'bold').pack(anchor='w')
        lbl(titles, "Portefeuille", 12, color='text_muted').pack(anchor='w')

        Button(header, "＋  Ajouter un actif", self.show_add_asset_dialog,
               variant='primary', size='lg').pack(side=tk.RIGHT)
        price_box = tk.Frame(header, bg=bg)
        price_box.pack(side=tk.RIGHT, padx=(0, 16))
        self.price_label = lbl(price_box, self._price_status(), 10, color='text_muted')
        self.price_label.pack(side=tk.LEFT, padx=(0, 10))
        Button(price_box, "↻  Actualiser les prix", self.refresh_prices,
               variant='secondary').pack(side=tk.LEFT)

        # --- Indicateurs
        self.kpi_frame = tk.Frame(outer, bg=bg)
        self.kpi_frame.pack(fill=tk.X, pady=(theme.pad(22), theme.pad(16)))
        for i in range(3):
            self.kpi_frame.grid_columnconfigure(i, weight=1, uniform='kpi')

        # --- Barre d'outils : ligne 1 (recherche, compteur)
        row1 = tk.Frame(outer, bg=bg)
        row1.pack(fill=tk.X, pady=(0, theme.pad(10)))
        self.search = TextInput(row1, placeholder="Rechercher un actif, un ticker, une plateforme…",
                                value=self._query, width=40, on_change=self._on_search)
        self.search.pack(side=tk.LEFT)
        self.count_label = lbl(row1, '', 11, color='text_muted')
        self.count_label.pack(side=tk.RIGHT)

        # --- Barre d'outils : ligne 2 (filtre par type, tri)
        row2 = tk.Frame(outer, bg=bg)
        row2.pack(fill=tk.X, pady=(0, theme.pad(12)))
        self.filter_holder = tk.Frame(row2, bg=bg)
        self.filter_holder.pack(side=tk.LEFT)
        sort_box = tk.Frame(row2, bg=bg)
        sort_box.pack(side=tk.RIGHT)
        lbl(sort_box, "Trier par", 11, color='text_muted').pack(side=tk.LEFT, padx=(0, 8))
        labels = [label for _, label in SORT_OPTIONS]
        self.sort_combo = ttk.Combobox(sort_box, values=labels, state='readonly', width=26, font=F(10))
        self.sort_combo.set(dict(SORT_OPTIONS)[self._sort_key])
        self.sort_combo.pack(side=tk.LEFT)
        self.sort_combo.bind('<<ComboboxSelected>>', self._on_sort_combo)
        self.dir_button = Button(sort_box, '', self._toggle_direction, variant='secondary', size='sm')
        self.dir_button.pack(side=tk.LEFT, padx=(8, 0))
        self._update_dir_button()

        # --- Liste (ou état vide)
        self.list_area = tk.Frame(outer, bg=bg)
        self.list_area.pack(fill=tk.BOTH, expand=True)
        self.scroll = ScrollFrame(self.list_area)
        self.empty_card = Card(self.list_area, padding=48)
        lbl(self.empty_card.body, "Aucun actif dans ce portefeuille", 16, 'bold',
            anchor='center').pack(fill=tk.X)
        lbl(self.empty_card.body,
            "Ajoutez une action, un ETF, un livret, un bien immobilier… avec ses éventuelles dettes.",
            11, color='text_muted', anchor='center').pack(fill=tk.X, pady=(8, 18))
        Button(self.empty_card.body, "＋  Ajouter un actif", self.show_add_asset_dialog,
               variant='primary', size='lg').pack()

        self.refresh_assets_table()

    # ------------------------------------------------------------------
    # Prix
    # ------------------------------------------------------------------
    def _price_status(self) -> str:
        return self.page_manager.price_status if self.page_manager else ''

    def set_price_status(self, text: str):
        try:
            self.price_label.config(text=text)
        except (AttributeError, tk.TclError):
            pass

    def refresh_prices(self):
        if self.page_manager:
            self.page_manager.refresh_prices(manual=True)

    # ------------------------------------------------------------------
    # Données -> affichage
    # ------------------------------------------------------------------
    def on_show(self):
        self.refresh_assets_table()

    def refresh_assets_table(self):
        """Recalcule les indicateurs puis réaffiche indicateurs, filtres et liste"""
        self.metrics = load_page_metrics(self.page_name)
        self._render_kpis()
        self._render_filters()
        self._render_list()

    def _money_lines(self, totals, attr) -> str:
        return "   ·   ".join(theme.money(getattr(t, attr), t.currency) for t in totals)

    def _render_kpis(self):
        for child in self.kpi_frame.winfo_children():
            child.destroy()
        totals = summarize(self.metrics)
        default = theme.s['default_currency']

        if totals:
            main, others = totals[0], totals[1:]
            value_txt = theme.money(main.value, main.currency)
            invested = f"Investi : {theme.money(main.cost_basis, main.currency)}"
            if others:
                invested += "   ·   + " + self._money_lines(others, 'value')
            StatCard(self.kpi_frame, "Valeur actuelle", value_txt, invested,
                     color=theme.c('accent')).grid(row=0, column=0, sticky='nsew', padx=(0, 8))

            pnl_color = theme.pnl_color(main.total_pnl)
            sub = theme.pct(main.total_pnl_pct) + " du total investi"
            if others:
                sub += "   ·   + " + "   ·   ".join(
                    theme.money_signed(t.total_pnl, t.currency) for t in others)
            StatCard(self.kpi_frame, "P&L total", theme.money_signed(main.total_pnl, main.currency),
                     sub, color=theme.c(pnl_color if pnl_color != 'text_muted' else 'warning'),
                     value_color=pnl_color, sub_color=pnl_color).grid(
                row=0, column=1, sticky='nsew', padx=8)

            has_debt = any(t.debt > 0 for t in totals)
            if has_debt:
                StatCard(self.kpi_frame, "Valeur nette (après dette)",
                         theme.money(main.net_value, main.currency),
                         f"Dette : {theme.money(main.debt, main.currency)}",
                         color=theme.c('danger')).grid(row=0, column=2, sticky='nsew', padx=(8, 0))
            else:
                n = sum(t.count for t in totals)
                StatCard(self.kpi_frame, "Actifs", str(n),
                         f"{len(totals)} devise(s)", color=theme.c('success')).grid(
                    row=0, column=2, sticky='nsew', padx=(8, 0))
        else:
            StatCard(self.kpi_frame, "Valeur actuelle", theme.money(0, default), "Aucun actif",
                     color=theme.c('accent')).grid(row=0, column=0, sticky='nsew', padx=(0, 8))
            StatCard(self.kpi_frame, "P&L total", theme.money(0, default), "—",
                     color=theme.c('warning')).grid(row=0, column=1, sticky='nsew', padx=8)
            StatCard(self.kpi_frame, "Actifs", "0", "", color=theme.c('success')).grid(
                row=0, column=2, sticky='nsew', padx=(8, 0))

    def _render_filters(self):
        """Filtre par type : seulement les types présents dans le portefeuille"""
        for child in self.filter_holder.winfo_children():
            child.destroy()
        present = [k for k in ASSET_TYPES if any(m.type == k for m in self.metrics)]
        if self._type_filter != 'all' and self._type_filter not in present:
            self._type_filter = 'all'
        if len(present) < 2:
            return
        options = [('all', "Tous")] + [(k, ASSET_TYPES[k]['short']) for k in present]
        Segmented(self.filter_holder, options, self._type_filter, self._on_filter).pack()

    def _on_filter(self, key: str):
        self._type_filter = key
        self._render_list()

    def _on_search(self, text: str):
        self._query = text.strip().lower()
        self._render_list()

    def _on_sort_combo(self, _event=None):
        label = self.sort_combo.get()
        for key, text in SORT_OPTIONS:
            if text == label:
                self._sort_key = key
                self._sort_desc = key not in ('name', 'date')
                break
        self._update_dir_button()
        self._render_list()

    def _toggle_direction(self):
        self._sort_desc = not self._sort_desc
        self._update_dir_button()
        self._render_list()

    def _update_dir_button(self):
        self.dir_button.config(text="▼  Décroissant" if self._sort_desc else "▲  Croissant")

    def _sort_by(self, key: Optional[str]):
        """Clic sur un en-tête de colonne"""
        if key is None:
            return
        if key == self._sort_key:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_key = key
            self._sort_desc = key not in ('name', 'date')
        self.sort_combo.set(dict(SORT_OPTIONS)[key])
        self._update_dir_button()
        self._render_list()

    def _visible(self) -> List[AssetMetrics]:
        rows = []
        for m in self.metrics:
            if self._type_filter != 'all' and m.type != self._type_filter:
                continue
            haystack = " ".join(str(x or '') for x in (m.name, m.ticker, m.platform, m.type_label)).lower()
            if self._query and self._query not in haystack:
                continue
            rows.append(m)
        key_fn = SORT_FUNCS[self._sort_key]
        with_value = [m for m in rows if key_fn(m) is not None]
        without = [m for m in rows if key_fn(m) is None]
        with_value.sort(key=key_fn, reverse=self._sort_desc)
        return with_value + without

    # ------------------------------------------------------------------
    # Liste
    # ------------------------------------------------------------------
    def _render_list(self):
        position = self.scroll.canvas.yview()[0] if self.scroll.winfo_ismapped() else 0.0
        inner = self.scroll.inner
        for w in inner.winfo_children():
            w.destroy()
        self._rows = {}

        if not self.metrics:
            self.scroll.pack_forget()
            self.empty_card.pack(fill=tk.X)
            self.count_label.config(text='')
            return
        self.empty_card.pack_forget()
        self.scroll.pack(fill=tk.BOTH, expand=True)

        visible = self._visible()
        n = len(visible)
        self.count_label.config(text=f"{n} actif{'s' if n > 1 else ''} affiché{'s' if n > 1 else ''}"
                                if n else "Aucun résultat")
        self._build_header_row(inner)
        if not visible:
            lbl(inner, "Aucun actif ne correspond à la recherche ou au filtre.", 12,
                color='text_muted').pack(anchor='w', pady=20)
        for m in visible:
            self._build_row(inner, m)
        self.frame.after_idle(lambda: self.scroll.canvas.yview_moveto(position))

    @staticmethod
    def _config_cols(frame: tk.Frame):
        for i, (minsize, weight) in enumerate(COLS):
            frame.grid_columnconfigure(i, minsize=minsize, weight=weight)

    def _build_header_row(self, parent):
        bg = theme.c('bg')
        head = tk.Frame(parent, bg=bg)
        head.pack(fill=tk.X, padx=17, pady=(0, theme.pad(6)))
        self._config_cols(head)
        for i, (key, text, anchor) in enumerate(HEADERS):
            arrow = ''
            if key and key == self._sort_key:
                arrow = '  ▼' if self._sort_desc else '  ▲'
            cell = lbl(head, text + arrow, 9, 'bold', 'accent_text' if arrow else 'text_muted',
                       anchor=anchor)
            cell.grid(row=0, column=i, sticky='w' if anchor == 'w' else 'e',
                      padx=(0, 18) if i == 4 else 0)
            if key:
                cell.config(cursor='hand2')
                cell.bind('<Button-1>', lambda e, k=key: self._sort_by(k))

    def _build_row(self, parent, m: AssetMetrics):
        surface = theme.c('surface')
        card = Card(parent, padding=0)
        card.pack(fill=tk.X, pady=(0, theme.pad(8)))
        body = card.body

        head = tk.Frame(body, bg=surface)
        head.pack(fill=tk.X, padx=16, pady=theme.pad(14))
        self._config_cols(head)
        cur = m.currency

        # --- Colonne 0 : identité
        c0 = tk.Frame(head, bg=surface)
        c0.grid(row=0, column=0, sticky='w')
        chevron = lbl(c0, '▾' if m.id in self._expanded else '▸', 11, color='text_muted', bg=surface)
        chevron.pack(side=tk.LEFT, padx=(0, 10))
        Avatar(c0, m.name, size=44, color=m.color).pack(side=tk.LEFT)
        texts = tk.Frame(c0, bg=surface)
        texts.pack(side=tk.LEFT, padx=(12, 0))
        line1 = tk.Frame(texts, bg=surface)
        line1.pack(anchor='w')
        lbl(line1, m.name, 13, 'bold', bg=surface).pack(side=tk.LEFT)
        if m.closed:
            Badge(line1, "Soldé", 'text_muted').pack(side=tk.LEFT, padx=(8, 0))
        if m.price_missing:
            Badge(line1, "Prix indisponible", 'warning').pack(side=tk.LEFT, padx=(8, 0))
        line2 = tk.Frame(texts, bg=surface)
        line2.pack(anchor='w', pady=(3, 0))
        Badge(line2, ASSET_TYPES[m.type]['short'], m.color).pack(side=tk.LEFT)
        meta = " · ".join(x for x in (m.ticker, m.platform) if x)
        if meta:
            lbl(line2, meta, 10, color='text_muted', bg=surface).pack(side=tk.LEFT, padx=(8, 0))
        lbl(texts, self._subline(m), 10, color='text_muted', bg=surface).pack(anchor='w', pady=(3, 0))

        # --- Colonne 1 : valeur
        c1 = tk.Frame(head, bg=surface)
        c1.grid(row=0, column=1, sticky='e')
        lbl(c1, theme.money(m.value, cur), 13, 'bold', bg=surface, anchor='e').pack(anchor='e')
        if m.closed:
            lbl(c1, f"encaissé {theme.money(m.total_sold, cur)}", 10, color='text_muted',
                bg=surface, anchor='e').pack(anchor='e')
        else:
            lbl(c1, f"investi {theme.money(m.cost_basis, cur)}", 10, color='text_muted',
                bg=surface, anchor='e').pack(anchor='e')
            if m.debt > 0:
                lbl(c1, f"net {theme.money(m.net_value, cur)}", 10, color='text_muted',
                    bg=surface, anchor='e').pack(anchor='e')

        # --- Colonne 2 : P&L total
        c2 = tk.Frame(head, bg=surface)
        c2.grid(row=0, column=2, sticky='e')
        if m.price_missing:
            lbl(c2, "—", 13, 'bold', 'text_muted', bg=surface, anchor='e').pack(anchor='e')
            lbl(c2, "prix inconnu", 10, color='warning', bg=surface, anchor='e').pack(anchor='e')
        else:
            color = theme.pnl_color(m.total_pnl)
            lbl(c2, theme.money_signed(m.total_pnl, cur), 13, 'bold', color, bg=surface,
                anchor='e').pack(anchor='e')
            lbl(c2, theme.pct(m.total_pnl_pct), 10, 'bold', color, bg=surface, anchor='e').pack(anchor='e')

        # --- Colonne 3 : rendement annualisé
        c3 = tk.Frame(head, bg=surface)
        c3.grid(row=0, column=3, sticky='e')
        lbl(c3, theme.pct(m.annualized, 1), 12, 'bold', theme.pnl_color(m.annualized), bg=surface,
            anchor='e').pack(anchor='e')
        lbl(c3, "par an", 10, color='text_muted', bg=surface, anchor='e').pack(anchor='e')

        # --- Colonne 4 : poids
        c4 = tk.Frame(head, bg=surface)
        c4.grid(row=0, column=4, sticky='e', padx=(0, 18))
        lbl(c4, theme.pct(m.weight, 1, signed=False), 12, 'bold', bg=surface, anchor='e').pack(anchor='e')
        bar = tk.Canvas(c4, width=70, height=6, bg=surface, highlightthickness=0, bd=0)
        bar.pack(anchor='e', pady=(4, 0))
        bar.create_rectangle(0, 0, 70, 6, fill=theme.c('surface_alt'), outline='')
        if m.weight > 0:
            bar.create_rectangle(0, 0, max(2, 70 * min(m.weight, 100) / 100), 6,
                                 fill=m.color, outline='')

        # --- Colonne 5 : actions
        c5 = tk.Frame(head, bg=surface)
        c5.grid(row=0, column=5, sticky='e')
        buy_text = action_labels(m.kind, 'buy', m.type)[0]
        sell_text = action_labels(m.kind, 'sell', m.type)[0]
        Button(c5, buy_text, lambda a=m.asset: self._order('buy', a),
               variant='success_soft', size='sm').pack(side=tk.LEFT, padx=(0, 6))
        if not m.closed:
            Button(c5, sell_text, lambda a=m.asset: self._order('sell', a),
                   variant='danger_soft', size='sm').pack(side=tk.LEFT, padx=(0, 6))
        Button(c5, "✎", lambda a=m.asset: self._edit(a), variant='secondary',
               size='sm').pack(side=tk.LEFT, padx=(0, 6))
        Button(c5, "✕", lambda mm=m: self._delete(mm), variant='danger_ghost',
               size='sm').pack(side=tk.LEFT)

        # --- Détail déplié
        holder = tk.Frame(body, bg=surface)
        holder.pack(fill=tk.X)
        row = {'card': card, 'holder': holder, 'chevron': chevron, 'm': m}
        self._rows[m.id] = row
        make_clickable(card, lambda mid=m.id: self._toggle(mid), area=head)
        if m.id in self._expanded:
            self._build_details(holder, m)

    def _subline(self, m: AssetMetrics) -> str:
        cur = m.currency
        if m.kind == 'market':
            if m.closed:
                return f"Position soldée · {m.n_orders} ordre{'s' if m.n_orders > 1 else ''}"
            unit = f" {m.unit}" if m.unit else ''
            return f"{theme.quantity(m.quantity)}{unit} × PRU {theme.money(m.pru, cur)}{'/' + m.unit if m.unit else ''}"
        if m.type == 'bond':
            if m.closed:
                return "Obligation vendue ou remboursée"
            end = f" · échéance {fmt_date(m.maturity_date)}" if m.maturity_date else ''
            return f"coupon {theme.number(m.coupon_rate or 0, 2)} %{end}"
        if m.kind == 'savings':
            return f"{theme.number(m.interest_rate or 0, 2)} % par an"
        if m.type == 'real_estate':
            if m.closed:
                return "Bien vendu"
            if m.monthly_rent:
                return f"Loyer {theme.money(m.monthly_rent, cur)}/mois"
            return "Valeur estimée" + (f" au {self._short_date(m.manual_value_date)}" if m.manual_value_date else "")
        if m.closed:
            return "Actif vendu"
        return "Valeur estimée" + (f" au {self._short_date(m.manual_value_date)}" if m.manual_value_date else "")

    @staticmethod
    def _short_date(value) -> str:
        d = parse_date(value)
        return fmt_date(d) if d else ''

    # ------------------------------------------------------------------
    # Détail d'un actif
    # ------------------------------------------------------------------
    def _toggle(self, asset_id: str):
        row = self._rows.get(asset_id)
        if not row:
            return
        if asset_id in self._expanded:
            self._expanded.discard(asset_id)
            for w in row['holder'].winfo_children():
                w.destroy()
            # Tk ne rétrécit pas un cadre devenu vide : on force sa hauteur pour replier la ligne
            row['holder'].configure(height=1)
            row['chevron'].config(text='▸')
        else:
            self._expanded.add(asset_id)
            self._build_details(row['holder'], row['m'])
            row['chevron'].config(text='▾')

    def _tiles(self, parent, tiles: List[tuple], columns: int = 4):
        """tiles : (libellé, valeur, sous-texte, couleur valeur, couleur sous-texte)"""
        bg = parent.cget('bg')
        grid = tk.Frame(parent, bg=bg)
        grid.pack(fill=tk.X, pady=(0, theme.pad(4)))
        for i in range(columns):
            grid.grid_columnconfigure(i, weight=1, uniform=f"t{id(grid)}")
        for idx, tile in enumerate(tiles):
            label, value, sub = tile[0], tile[1], tile[2] if len(tile) > 2 else ''
            vcolor = tile[3] if len(tile) > 3 else 'text'
            scolor = tile[4] if len(tile) > 4 else 'text_muted'
            cell = tk.Frame(grid, bg=bg)
            cell.grid(row=idx // columns, column=idx % columns, sticky='nw',
                      padx=(0, 12), pady=(0, theme.pad(12)))
            lbl(cell, label.upper(), 9, 'bold', 'text_muted', bg=bg).pack(anchor='w')
            lbl(cell, value, 13, 'bold', vcolor, bg=bg).pack(anchor='w', pady=(2, 0))
            if sub:
                lbl(cell, sub, 10, color=scolor, bg=bg).pack(anchor='w')

    def _detail_title(self, parent, text: str, extra: Optional[str] = None):
        bg = parent.cget('bg')
        row = tk.Frame(parent, bg=bg)
        row.pack(fill=tk.X, pady=(theme.pad(6), theme.pad(10)))
        lbl(row, text, 12, 'bold', bg=bg).pack(side=tk.LEFT)
        if extra:
            Badge(row, extra).pack(side=tk.LEFT, padx=10)
        return row

    def _build_details(self, parent: tk.Frame, m: AssetMetrics):
        surface = theme.c('surface')
        cur = m.currency
        money = lambda v: theme.money(v, cur)
        wrap = tk.Frame(parent, bg=surface)
        wrap.pack(fill=tk.X, padx=17, pady=(0, 16))
        tk.Frame(wrap, bg=theme.c('border'), height=1).pack(fill=tk.X, pady=(0, theme.pad(12)))

        # ---- Performance
        self._detail_title(wrap, "Performance")
        pc = theme.pnl_color
        unknown = m.price_missing
        perf = [
            ("P&L total", theme.money_signed(m.total_pnl, cur),
             theme.pct(m.total_pnl_pct) + " du total investi", pc(m.total_pnl), pc(m.total_pnl)),
            ("P&L latent", '—' if unknown else theme.money_signed(m.unrealized, cur),
             '' if unknown else theme.pct(m.unrealized_pct),
             'text_muted' if unknown else pc(m.unrealized), pc(m.unrealized)),
            ("P&L réalisé", theme.money_signed(m.realized, cur), "sur les ventes", pc(m.realized)),
        ]
        if m.annualized is not None:
            perf.append(("P&L annualisé (TRI)", theme.pct(m.annualized), f"depuis le {fmt_date(m.first_date)}",
                         pc(m.annualized), 'text_muted'))
        else:
            reason = ("après 60 jours de détention" if m.holding_days < 60 else "non calculable")
            perf.append(("P&L annualisé (TRI)", '—', reason, 'text_muted'))
        if m.tax_rate:
            rate = to_float(m.tax_rate)
            rate = rate * 100 if rate <= 1 else rate
            perf.append(("Plus-value nette d'impôt", theme.money_signed(m.unrealized_after_tax, cur),
                         f"impôt estimé {money(m.tax_due)} ({theme.number(rate, 1)} %)", pc(m.unrealized_after_tax)))
        if m.dividends > 0:
            perf.append(("Revenus reçus", money(m.dividends), "dividendes, intérêts, loyers", 'success'))
        if m.fees_paid > 0:
            perf.append(("Frais payés", money(m.fees_paid)))
        self._tiles(wrap, perf)

        # ---- Position / valeur
        self._detail_title(wrap, "Position" if m.kind == 'market' else "Valeur")
        since = [("Première opération", fmt_date(m.first_date) if m.first_date else '—'),
                 ("Durée de détention", format_duration(m.holding_days) if m.first_date else '—')]
        if m.closed:
            since.append(("Statut", "Soldé", "dette considérée comme remboursée" if m.loans else '', 'warning'))
        if m.kind == 'market':
            if unknown:
                price_tile = ("Cours actuel", "Indisponible", "vérifiez le ticker ou actualisez", 'warning', 'warning')
            elif m.price is not None:
                sub = (theme.pct(m.day_change_pct) + " sur la séance") if m.day_change_pct is not None else ''
                price_tile = ("Cours actuel" + (f" (par {m.unit})" if m.unit else ''), money(m.price), sub,
                              'text', pc(m.day_change_pct))
            else:
                price_tile = ("Cours actuel", '—', '')
            unit = f" {m.unit}" if m.unit else ''
            per = f" par {m.unit}" if m.unit else ''
            pos = [("Quantité", theme.quantity(m.quantity) + unit),
                   ("PRU", money(m.pru) if m.quantity else '—', "prix de revient moyen" + per),
                   price_tile,
                   ("Valeur actuelle", money(m.value)),
                   ("Investi", money(m.cost_basis), "coût de revient, frais inclus"),
                   ("Total acheté", money(m.total_bought))]
            if m.total_sold > 0:
                pos.append(("Total vendu", money(m.total_sold), "produit net"))
            self._tiles(wrap, pos + since)
        elif m.kind == 'savings':
            self._tiles(wrap, [
                ("Taux annuel", f"{theme.number(m.interest_rate or 0, 2)} %"),
                ("Capital net versé", money(m.cost_basis)),
                ("Intérêts estimés", theme.money_signed(m.unrealized, cur), "taux composé", pc(m.unrealized)),
                ("Solde estimé", money(m.value)),
            ] + since)
        else:
            value_sub = (f"estimée le {self._short_date(m.manual_value_date)}" if m.manual_value_date
                         else "= prix de revient (non estimée)")
            if m.type == 'bond' and m.manual_value is None:
                value_sub = "estimée : retour progressif au nominal"
            tiles = [("Prix de revient" if m.type == 'real_estate' else
                      ("Prix payé" if m.type in ('bond', 'collectible') else "Montant investi"), money(m.cost_basis)),
                     ("Valeur estimée" if m.type != 'bond' else "Valeur actuelle", money(m.value), value_sub)]
            if m.type == 'bond':
                left = (f"dans {format_duration(int(m.bond_years_left * 365.25))}"
                        if m.bond_years_left is not None and m.bond_years_left > 0 else "échue")
                tiles += [("Nominal", money(m.face_value or 0), "remboursé à l'échéance"),
                          ("Coupon", f"{theme.number(m.coupon_rate or 0, 2)} %",
                           f"{money(m.bond_annual_coupon)} / an · {BOND_FREQUENCIES.get(m.coupon_frequency, '')}".strip()),
                          ("Échéance", fmt_date(m.maturity_date) if m.maturity_date else '—', left),
                          ("Rendement à l'échéance", theme.pct(m.bond_ytm, 2, signed=False),
                           "depuis l'achat, coupons réinvestis", pc(m.bond_ytm), 'text_muted'),
                          ("Rendement courant", theme.pct(m.bond_current_yield, 2, signed=False),
                           "coupon annuel / valeur"),
                          ("Prochain coupon", fmt_date(m.bond_next_coupon) if m.bond_next_coupon else '—',
                           money(m.bond_annual_coupon / (m.coupon_frequency or 1)) if m.bond_next_coupon else '')]
            if m.type == 'real_estate':
                tiles += [("Loyer mensuel", money(m.monthly_rent)),
                          ("Charges mensuelles", money(m.monthly_charges)),
                          ("Rendement brut", theme.pct(m.gross_yield, signed=False), "loyers / prix de revient"),
                          ("Rendement net", theme.pct(m.net_yield, signed=False), "avant mensualités"),
                          ("Cash-flow mensuel",
                           theme.money_signed(m.monthly_cashflow or 0, cur), "loyer − charges − mensualités",
                           pc(m.monthly_cashflow), 'text_muted')]
            self._tiles(wrap, tiles + since)
            if not m.closed:
                row_btn = tk.Frame(wrap, bg=surface)
                row_btn.pack(anchor='w', pady=(0, theme.pad(8)))
                label = "Mettre à jour le cours" if m.type == 'bond' else "Mettre à jour la valeur estimée"
                Button(row_btn, label, lambda a=m.asset: self._update_value(a),
                       variant='secondary', size='sm').pack(side=tk.LEFT, padx=(0, 8))
                if m.type == 'bond':
                    Button(row_btn, "Enregistrer les coupons échus", lambda a=m.asset: self._register_coupons(a),
                           variant='secondary', size='sm').pack(side=tk.LEFT)

        # ---- Actions sur l'actif
        actions = tk.Frame(wrap, bg=surface)
        actions.pack(fill=tk.X, pady=(0, theme.pad(6)))
        if m.kind == 'savings' and not m.closed:
            Button(actions, "Ajuster le solde", lambda a=m.asset: self._adjust_balance(a),
                   variant='secondary', size='sm').pack(side=tk.LEFT, padx=(0, 8))
        Button(actions, "＋  Ajouter un revenu", lambda a=m.asset: self._add_income(a),
               variant='secondary', size='sm').pack(side=tk.LEFT)

        # ---- Dettes et levier
        if m.loans:
            self._detail_title(wrap, "Dette et levier", f"{len(m.loans)} dette{'s' if len(m.loans) > 1 else ''}")
            debt = [
                ("Capital restant dû", money(m.debt), "à ce jour", 'danger' if m.debt > 0 else 'text'),
                ("Mensualités", money(m.debt_monthly), "assurance incluse"),
                ("Intérêts payés", money(m.interest_paid),
                 f"+ assurance {money(m.insurance_paid)}" if m.insurance_paid else ''),
                ("Valeur nette", money(m.net_value), "valeur − dette"),
                ("Dette / valeur (LTV)", theme.pct(m.ltv * 100 if m.ltv is not None else None, 1, signed=False)),
                ("Effet de levier", f"× {theme.number(m.leverage, 2)}" if m.leverage else '—', "valeur / valeur nette"),
                ("Apport", money(m.own_funds or 0), "coût de revient − dettes"),
                ("P&L après coût de la dette",
                 theme.money_signed(m.pnl_after_debt or 0, cur), "P&L − intérêts − assurance",
                 pc(m.pnl_after_debt), 'text_muted'),
                ("Rendement sur apport", theme.pct(m.equity_return_pct), "P&L après dette / apport",
                 pc(m.equity_return_pct), 'text_muted'),
            ]
            self._tiles(wrap, debt)
            for ls in m.loans:
                kind = "amortissable" if ls.kind == 'amortizing' else "in fine / marge"
                remaining = ""
                if ls.months_remaining is not None:
                    remaining = f" · {ls.months_remaining} mois restants" if ls.active else " · terminé"
                title = ls.label or "Dette"
                lbl(wrap, f"•  {title} ({kind}) — {theme.number(ls.annual_rate, 2)} % · "
                          f"{theme.money(ls.balance, cur)} restants sur {theme.money(ls.principal, cur)}"
                          f"{remaining} · mensualité {theme.money(ls.payment, cur)}",
                    10, color='text_muted', bg=surface, wraplength=900, justify='left').pack(anchor='w', pady=1)

        # ---- Remarques
        notes = m.asset.get('notes')
        if notes:
            lbl(wrap, str(notes), 10, color='text_muted', bg=surface, wraplength=900,
                justify='left').pack(anchor='w', pady=(theme.pad(10), 0))

        # ---- Carnet d'ordres
        self._detail_title(wrap, "Carnet d'ordres", str(len(m.orders)))
        self._build_order_book(wrap, m)

    def _build_order_book(self, parent, m: AssetMetrics):
        surface = theme.c('surface')
        cur = m.currency
        if not m.orders:
            lbl(parent, "Aucun ordre enregistré.", 11, color='text_muted', bg=surface).pack(anchor='w')
            return
        table = tk.Frame(parent, bg=surface)
        table.pack(fill=tk.X)
        for i, (minsize, weight) in enumerate([(100, 0), (110, 0), (240, 1), (110, 0), (140, 0), (200, 1), (40, 0)]):
            table.grid_columnconfigure(i, minsize=minsize, weight=weight)
        for i, text in enumerate(("DATE", "TYPE", "DÉTAIL", "FRAIS", "TOTAL", "NOTE", "")):
            lbl(table, text, 9, 'bold', 'text_muted', bg=surface).grid(
                row=0, column=i, sticky='e' if i in (3, 4) else 'w', pady=(0, 4),
                padx=(0, 12) if i == 4 else (8 if i == 5 else 0))

        for r, order in enumerate(reversed(m.orders), start=1):
            buy = is_buy(order.get('type'))
            d = parse_date(order.get('date'))
            qty, price = to_float(order.get('quantity')), to_float(order.get('price'))
            gross = qty * price
            fees = parse_fees(order.get('fees'), gross)
            total = gross + fees if buy else gross - fees
            word = action_labels(m.kind, 'buy' if buy else 'sell', m.type)[1].upper()
            detail = (f"{theme.quantity(qty)}{(' ' + m.unit) if m.unit else ''} × {theme.money(price, cur)}"
                      if m.kind == 'market' else '')
            pad = (theme.pad(4), theme.pad(4))
            lbl(table, fmt_date(d) if d else '—', 11, bg=surface).grid(row=r, column=0, sticky='w', pady=pad)
            tag = tk.Frame(table, bg=surface)
            tag.grid(row=r, column=1, sticky='w', pady=pad)
            Badge(tag, word, 'success' if buy else 'danger').pack(side=tk.LEFT)
            lbl(table, detail, 11, bg=surface).grid(row=r, column=2, sticky='w', pady=pad)
            lbl(table, theme.money(fees, cur) if fees else '—', 11, color='text_muted', bg=surface,
                anchor='e').grid(row=r, column=3, sticky='e', pady=pad)
            lbl(table, theme.money(total, cur), 11, 'bold', 'success' if buy else 'danger', bg=surface,
                anchor='e').grid(row=r, column=4, sticky='e', pady=pad, padx=(0, 12))
            lbl(table, str(order.get('note') or ''), 10, color='text_muted', bg=surface,
                wraplength=260, justify='left').grid(row=r, column=5, sticky='w', pady=pad, padx=(8, 0))
            Button(table, "✕", lambda o=order, mm=m: self._delete_order(mm, o),
                   variant='danger_ghost', size='sm').grid(row=r, column=6, sticky='e', pady=pad)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def show_add_asset_dialog(self):
        AssetFormDialog(self.frame, self.page_name, self.refresh_assets_table)

    def _edit(self, asset: dict):
        AssetFormDialog(self.frame, self.page_name, self.refresh_assets_table, asset=asset)

    def _order(self, side: str, asset: dict):
        OrderDialog(self.frame, self.page_name, asset, side, self.refresh_assets_table)

    def _adjust_balance(self, asset: dict):
        BalanceDialog(self.frame, self.page_name, asset, self.refresh_assets_table)

    def _add_income(self, asset: dict):
        choices = [(self.page_name, a) for a in get_assets(self.page_name) if not a.get('closed')]
        IncomeDialog(self.frame, self.refresh_assets_table, choices, (self.page_name, asset['id']))

    def _register_coupons(self, asset: dict):
        """Crée les coupons échus depuis l'achat qui ne sont pas encore enregistrés (intérêts)"""
        maturity = parse_date(asset.get('maturity_date'))
        orders = [parse_date(o.get('date')) for o in asset.get('order_book') or [] if parse_date(o.get('date'))]
        face, rate = to_float(asset.get('face_value')), to_float(asset.get('coupon_rate'))
        if not maturity or not orders or face <= 0:
            toast(self.frame, "Renseignez le nominal, le coupon et l'échéance (✎) d'abord", 'error')
            return
        freq = int(asset.get('coupon_frequency') or 1)
        today = date.today()
        existing = {parse_date(d.get('date')) for d in asset.get('dividends') or [] if d.get('kind') == 'interest'}
        created = 0
        for d in coupon_dates(maturity, freq, min(orders), min(today, maturity)):
            if d in existing:
                continue
            entry = create_dividend(face * rate / 100.0 / freq, d.isoformat(), asset.get('currency') or '',
                                    kind='interest', note="Coupon")
            add_income_by_id(self.page_name, asset['id'], entry)
            created += 1
        self.refresh_assets_table()
        toast(self.frame, f"{created} coupon(s) enregistré(s)" if created else "Aucun coupon échu à ajouter",
              'success' if created else 'info')

    def _update_value(self, asset: dict):
        ValueDialog(self.frame, self.page_name, asset, self.refresh_assets_table)

    def _delete(self, m: AssetMetrics):
        confirm(
            self.frame, "Supprimer l'actif",
            f"Supprimer « {m.name} » avec son carnet d'ordres ({m.n_orders} ordre"
            f"{'s' if m.n_orders > 1 else ''}) et ses dettes ?\n\nCette action est définitive.",
            confirm_text="Supprimer", danger=True,
            on_confirm=lambda: self._do_delete(m))

    def _do_delete(self, m: AssetMetrics):
        remove_asset_by_id(self.page_name, m.id)
        self._expanded.discard(m.id)
        self.refresh_assets_table()
        toast(self.frame, f"« {m.name} » supprimé", 'info')

    def _delete_order(self, m: AssetMetrics, order: dict):
        d = parse_date(order.get('date'))
        word = action_labels(m.kind, 'buy' if is_buy(order.get('type')) else 'sell', m.type)[1].lower()
        confirm(
            self.frame, "Supprimer l'ordre",
            f"Supprimer ce {word} du {fmt_date(d) if d else '—'} ? "
            f"La quantité, le PRU et le P&L de « {m.name} » seront recalculés.",
            confirm_text="Supprimer", danger=True,
            on_confirm=lambda: self._do_delete_order(m, order))

    def _do_delete_order(self, m: AssetMetrics, order: dict):
        delete_order_by_id(self.page_name, m.id, order.get('id', ''))
        self.refresh_assets_table()
        toast(self.frame, "Ordre supprimé", 'info')
