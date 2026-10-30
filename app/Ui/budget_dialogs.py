#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fenêtres de saisie du budget

- CategoryDialog      : créer / modifier une catégorie (libre ou liée à un actif)
- ExpenseDialog       : saisir une dépense réelle
- BudgetIncomeDialog  : saisir un revenu (salaire…) ; renvoie vers les revenus d'un actif si besoin
- PlannedDialog       : montant prévu d'une catégorie (ce mois ou tous les mois)
- OverrideDialog      : ajuster à la main le montant réel d'une catégorie liée à un actif
"""

import tkinter as tk
from datetime import date
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

from app.Ui.asset_dialogs import (
    FormError, add_fields, clear_errors, fmt_date, fmt_input, read_date, read_number,
    read_text, show_error,
)
from app.Ui.theme import TAG_COLORS, theme
from app.Ui.widgets import (
    Button, F, Modal, Segmented, SwatchPicker, TextInput, display_name, lbl, toast,
)
from app.utils import (
    add_budget_income, add_expense, create_category, month_key, set_month_override, set_month_plan,
    upsert_category,
)

COLOR_NAMES = ['Bleu', 'Vert', 'Orange', 'Violet', 'Rose', 'Turquoise', 'Corail', 'Indigo']


def asset_choices() -> List[Tuple[str, dict]]:
    """Tous les actifs de tous les portefeuilles : [(page, asset)]"""
    from app.backend.portfolio import RESERVED_PAGES
    from app.utils import get_assets
    from app.utils.json_utils import get_all_pages
    result = []
    for page in get_all_pages():
        if page not in RESERVED_PAGES:
            result.extend((page, a) for a in get_assets(page))
    return result


def asset_label(page: str, asset: dict) -> str:
    return f"{display_name(page)}  ›  {asset.get('name', '')}"


# ----------------------------------------------------------------------
# Catégorie
# ----------------------------------------------------------------------
class CategoryDialog:
    def __init__(self, widget, on_saved: Callable, category: Optional[dict] = None):
        self.widget, self.on_saved, self.category = widget, on_saved, category
        self.edit = category is not None
        c = category or {}
        self.kind = c.get('kind', 'expense')
        self.color = c.get('color') or TAG_COLORS[0]
        self.inputs: Dict[str, TextInput] = {}
        self.choices = asset_choices()
        surface = theme.c('surface')

        self.modal = Modal(widget, "Modifier la catégorie" if self.edit else "Nouvelle catégorie",
                           "Une catégorie libre, ou liée à un actif", width=600, scrollable=True)
        body = self.modal.body
        add_fields(body, [('name', "Nom de la catégorie", True, c.get('name', ''),
                           "ex. Logement, Courses, MSCI World")], self.inputs, self._submit)

        lbl(body, "Couleur", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 6))
        self.swatch_holder = tk.Frame(body, bg=surface)
        self.swatch_holder.pack(anchor='w', pady=(0, theme.pad(12)))
        self._draw_swatches()

        lbl(body, "Type de catégorie", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        Segmented(body, [('expense', "Dépense libre"), ('asset', "Liée à un actif")], self.kind,
                  self._on_kind).pack(anchor='w')
        self.hint = lbl(body, '', 10, color='text_muted', wraplength=520, justify='left')
        self.hint.pack(anchor='w', pady=(6, theme.pad(12)))
        self.link_holder = tk.Frame(body, bg=surface)
        self.link_holder.pack(fill=tk.X)
        add_fields(body, [('planned', f"Montant prévu par mois ({theme.s['default_currency']})", False,
                           fmt_input(c.get('planned') or ''), "reconduit chaque mois")],
                   self.inputs, self._submit)
        self._build_link()

        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=300, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Enregistrer" if self.edit else "Créer", self._submit,
               variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['name'].entry)

    def _draw_swatches(self):
        for w in self.swatch_holder.winfo_children():
            w.destroy()
        options = [(hex_, COLOR_NAMES[i % len(COLOR_NAMES)], hex_) for i, hex_ in enumerate(TAG_COLORS[:8])]
        SwatchPicker(self.swatch_holder, options, self.color, self._on_color).pack()

    def _on_color(self, key: str):
        self.color = key
        self._draw_swatches()

    def _on_kind(self, key: str):
        self.kind = key
        self._build_link()
        self.modal.fit()

    def _build_link(self):
        for w in self.link_holder.winfo_children():
            w.destroy()
        self.combo = None
        if self.kind == 'expense':
            self.hint.config(text="Vous saisissez vos dépenses dans cette catégorie (courses, loyer, loisirs…).")
            return
        self.hint.config(text="Les achats de cet actif dans le mois comptent automatiquement. Vous pouvez "
                              "aussi ajouter des montants à la main ou ajuster le total du mois.")
        surface = theme.c('surface')
        lbl(self.link_holder, "Actif lié *", 10, 'bold', 'text_muted', bg=surface).pack(anchor='w', pady=(0, 4))
        labels = [asset_label(p, a) for p, a in self.choices]
        self.combo = ttk.Combobox(self.link_holder, values=labels, state='readonly', font=F(11))
        self.combo.pack(fill=tk.X, pady=(0, theme.pad(12)))
        link = (self.category or {}).get('link') or {}
        for i, (p, a) in enumerate(self.choices):
            if p == link.get('page') and a.get('id') == link.get('asset_id'):
                self.combo.current(i)

    def _submit(self):
        clear_errors(self.inputs)
        self.error.config(text='')
        try:
            name = read_text(self.inputs, 'name')
            if not name:
                raise FormError("Le nom est obligatoire.", 'name', self.inputs)
            planned = read_number(self.inputs, 'planned', "Le montant prévu", required=False, minimum=0) or 0.0
            link = None
            if self.kind == 'asset':
                index = self.combo.current() if self.combo else -1
                if index < 0:
                    raise FormError("Choisissez l'actif à lier.")
                page, asset = self.choices[index]
                link = {'page': page, 'asset_id': asset.get('id')}
        except FormError as e:
            show_error(self.error, e)
            return
        item = create_category(name, self.color, self.kind, planned, link)
        if self.edit:
            item['id'] = self.category['id']
        upsert_category(item)
        self.modal.close()
        toast(self.widget, f"Catégorie « {name} » enregistrée", 'success')
        self.on_saved()


# ----------------------------------------------------------------------
# Dépense
# ----------------------------------------------------------------------
class ExpenseDialog:
    def __init__(self, widget, on_saved: Callable, categories: List[dict], month: date,
                 preselect: Optional[str] = None):
        self.widget, self.on_saved, self.categories = widget, on_saved, categories
        self.inputs: Dict[str, TextInput] = {}
        today = date.today()
        default_day = today if (today.year, today.month) == (month.year, month.month) else month
        self.modal = Modal(widget, "Ajouter une dépense", f"Montant en {theme.s['default_currency']}", width=560)
        body = self.modal.body
        lbl(body, "Catégorie *", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        labels = [("⚡ " if c.get('kind') == 'asset' else '') + c['name'] for c in categories]
        self.combo = ttk.Combobox(body, values=labels, state='readonly', font=F(11))
        self.combo.pack(fill=tk.X, pady=(0, theme.pad(12)))
        index = next((i for i, c in enumerate(categories) if c['id'] == preselect), 0)
        if categories:
            self.combo.current(index)
        add_fields(body, [('date', "Date", True, fmt_date(default_day), "JJ/MM/AAAA"),
                          ('amount', "Montant", True, '', '')], self.inputs, self._submit)
        add_fields(body, [('note', "Note (optionnel)", False, '', "ex. Marché, Loyer, Cinéma")],
                   self.inputs, self._submit)
        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=260, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Ajouter", self._submit, variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['amount'].entry)

    def _submit(self):
        clear_errors(self.inputs)
        index = self.combo.current()
        if index < 0:
            self.error.config(text="Choisissez une catégorie (créez-en une d'abord).")
            return
        try:
            d = read_date(self.inputs, 'date', "La date", allow_future=True)
            amount = read_number(self.inputs, 'amount', "Le montant", strictly_positive=True)
        except FormError as e:
            show_error(self.error, e)
            return
        add_expense(d.isoformat(), amount, self.categories[index]['id'], read_text(self.inputs, 'note') or None)
        self.modal.close()
        toast(self.widget, "Dépense enregistrée", 'success')
        self.on_saved()


# ----------------------------------------------------------------------
# Revenu saisi
# ----------------------------------------------------------------------
class BudgetIncomeDialog:
    def __init__(self, widget, on_saved: Callable, month: date, on_asset_income: Optional[Callable] = None):
        self.widget, self.on_saved = widget, on_saved
        self.inputs: Dict[str, TextInput] = {}
        today = date.today()
        default_day = today if (today.year, today.month) == (month.year, month.month) else month
        self.modal = Modal(widget, "Ajouter un revenu", f"Salaire, prime, remboursement… en {theme.s['default_currency']}",
                           width=560)
        add_fields(self.modal.body, [('date', "Date", True, fmt_date(default_day), "JJ/MM/AAAA"),
                                     ('amount', "Montant", True, '', '')], self.inputs, self._submit)
        add_fields(self.modal.body, [('note', "Libellé", False, '', "ex. Salaire")], self.inputs, self._submit)
        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=220, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Ajouter", self._submit, variant='primary').pack(side=tk.RIGHT)
        if on_asset_income:
            Button(self.modal.footer, "Revenu d'un actif…", lambda: (self.modal.close(), on_asset_income()),
                   variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        Button(self.modal.footer, "Annuler", self.modal.close, variant='ghost').pack(side=tk.RIGHT, padx=(0, 6))
        self.modal.open(focus=self.inputs['amount'].entry)

    def _submit(self):
        clear_errors(self.inputs)
        try:
            d = read_date(self.inputs, 'date', "La date", allow_future=True)
            amount = read_number(self.inputs, 'amount', "Le montant", strictly_positive=True)
        except FormError as e:
            show_error(self.error, e)
            return
        add_budget_income(d.isoformat(), amount, read_text(self.inputs, 'note') or None)
        self.modal.close()
        toast(self.widget, "Revenu enregistré", 'success')
        self.on_saved()


# ----------------------------------------------------------------------
# Montant prévu
# ----------------------------------------------------------------------
class PlannedDialog:
    def __init__(self, widget, on_saved: Callable, month: date, category: dict, current: float):
        self.widget, self.on_saved, self.month, self.category = widget, on_saved, month, category
        self.scope = 'month'
        self.inputs: Dict[str, TextInput] = {}
        self.modal = Modal(widget, "Montant prévu", category['name'], width=520)
        add_fields(self.modal.body, [('planned', f"Montant prévu ({theme.s['default_currency']})", True,
                                      fmt_input(current), '')], self.inputs, self._submit)
        lbl(self.modal.body, "S'applique à", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        Segmented(self.modal.body, [('month', "Ce mois seulement"), ('all', "Tous les mois")], self.scope,
                  lambda k: setattr(self, 'scope', k)).pack(anchor='w')
        self.error = lbl(self.modal.footer, '', 10, color='danger')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Enregistrer", self._submit, variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['planned'].entry)

    def _submit(self):
        clear_errors(self.inputs)
        try:
            amount = read_number(self.inputs, 'planned', "Le montant", minimum=0)
        except FormError as e:
            show_error(self.error, e)
            return
        key = month_key(self.month)
        if self.scope == 'all':
            item = dict(self.category, planned=float(amount))
            upsert_category(item)
            set_month_plan(key, self.category['id'], None)
        else:
            set_month_plan(key, self.category['id'], amount)
        self.modal.close()
        toast(self.widget, "Montant prévu enregistré", 'success')
        self.on_saved()


# ----------------------------------------------------------------------
# Ajustement d'une catégorie liée
# ----------------------------------------------------------------------
class OverrideDialog:
    def __init__(self, widget, on_saved: Callable, month: date, row):
        self.widget, self.on_saved, self.month, self.row = widget, on_saved, month, row
        self.inputs: Dict[str, TextInput] = {}
        base = theme.s['default_currency']
        self.modal = Modal(widget, "Ajuster le montant réel", row.category['name'], width=560)
        lbl(self.modal.body,
            f"Achats de « {row.linked_label} » ce mois-ci : {theme.money(row.auto or 0, base)}"
            + (f"   ·   saisies à la main : {theme.money(row.manual, base)}" if row.manual else ''),
            11, color='text_muted', wraplength=500, justify='left').pack(anchor='w', pady=(0, theme.pad(12)))
        add_fields(self.modal.body, [('amount', f"Montant réel du mois ({base})", True,
                                      fmt_input(round(row.actual, 2)), '')], self.inputs, self._submit)
        lbl(self.modal.body, "Remplace le calcul automatique pour ce mois uniquement.", 10,
            color='text_muted').pack(anchor='w')
        self.error = lbl(self.modal.footer, '', 10, color='danger')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Enregistrer", self._submit, variant='primary').pack(side=tk.RIGHT)
        if row.override is not None:
            Button(self.modal.footer, "Revenir à l'automatique", self._reset,
                   variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        Button(self.modal.footer, "Annuler", self.modal.close, variant='ghost').pack(side=tk.RIGHT, padx=(0, 6))
        self.modal.open(focus=self.inputs['amount'].entry)

    def _reset(self):
        set_month_override(month_key(self.month), self.row.category['id'], None)
        self.modal.close()
        toast(self.widget, "Montant automatique rétabli", 'info')
        self.on_saved()

    def _submit(self):
        clear_errors(self.inputs)
        try:
            amount = read_number(self.inputs, 'amount', "Le montant", minimum=0)
        except FormError as e:
            show_error(self.error, e)
            return
        set_month_override(month_key(self.month), self.row.category['id'], amount)
        self.modal.close()
        toast(self.widget, "Montant ajusté", 'success')
        self.on_saved()
