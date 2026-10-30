#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Budget - budget du mois (global ou détaillé), dépenses réelles, catégories libres ou liées à un actif
"""

import tkinter as tk
from datetime import date

from app.Ui.asset_dialogs import fmt_date, fmt_input
from app.Ui.base_page import BasePage
from app.Ui.budget_dialogs import (
    BudgetIncomeDialog, CategoryDialog, ExpenseDialog, OverrideDialog, PlannedDialog,
)
from app.Ui.charts import BarChart, DonutChart, short_money
from app.Ui.finance_dialogs import IncomeDialog
from app.Ui.theme import theme
from app.Ui.widgets import (
    Badge, Button, Card, F, ScrollFrame, Segmented, StatCard, TextInput, confirm, lbl, toast,
)
from app.backend.budget import MonthBudget, compute_month, recent_months, shift_month
from app.utils import (
    DEFAULT_CATEGORIES, count_category_expenses, create_category, delete_budget_income,
    delete_category, delete_expense, delete_income_by_id, month_key, set_default_income,
    set_month_setting, upsert_category,
)

MONTHS = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin', 'Juillet', 'Août', 'Septembre',
          'Octobre', 'Novembre', 'Décembre']
SHORT_MONTHS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.',
                'nov.', 'déc.']


class BudgetPage(BasePage):
    def __init__(self, parent_frame: tk.Frame, page_manager=None):
        self.page_manager = page_manager
        self._month = date.today().replace(day=1)
        super().__init__(parent_frame)
        self.build()

    def on_show(self):
        self.rebuild()

    # ------------------------------------------------------------------
    def build(self):
        bg = theme.c('bg')
        base = theme.s['default_currency']
        self.base = base
        self.scroll = ScrollFrame(self.frame, max_width=1400)
        self.scroll.pack(fill=tk.BOTH, expand=True)
        page = tk.Frame(self.scroll.inner, bg=bg)
        page.pack(fill=tk.X, padx=theme.pad(36), pady=theme.pad(28))

        self.mb: MonthBudget = compute_month(self._month, base)
        self._header(page)
        self._settings_bar(page)
        self._kpis(page)
        if not self.mb.rows:
            self._empty_categories(page)
        else:
            row = tk.Frame(page, bg=bg)
            row.pack(fill=tk.X, pady=(theme.pad(14), 0))
            row.grid_columnconfigure(0, weight=3, uniform='bud')
            row.grid_columnconfigure(1, weight=2, uniform='bud')
            self._categories_card(row).grid(row=0, column=0, sticky='nsew', padx=(0, 8))
            self._charts_card(row).grid(row=0, column=1, sticky='nsew', padx=(8, 0))
        self._movements(page)

    # ------------------------------------------------------------------
    def _header(self, parent):
        bg = theme.c('bg')
        head = tk.Frame(parent, bg=bg)
        head.pack(fill=tk.X)
        left = tk.Frame(head, bg=bg)
        left.pack(side=tk.LEFT)
        lbl(left, "Budget", 28, 'bold').pack(anchor='w')
        lbl(left, f"Prévu et réel du mois, en {self.base}", 12, color='text_muted').pack(anchor='w')

        right = tk.Frame(head, bg=bg)
        right.pack(side=tk.RIGHT, anchor='n')
        Button(right, "＋  Dépense", self._add_expense, variant='primary', size='lg').pack(side=tk.LEFT)
        Button(right, "＋  Revenu", self._add_income, variant='secondary', size='lg').pack(side=tk.LEFT, padx=(8, 0))
        Button(right, "＋  Catégorie", lambda: CategoryDialog(self.frame, self.rebuild),
               variant='secondary', size='lg').pack(side=tk.LEFT, padx=(8, 0))

        nav = tk.Frame(parent, bg=bg)
        nav.pack(fill=tk.X, pady=(theme.pad(16), 0))
        Button(nav, "◀", lambda: self._go(-1), variant='secondary', size='sm').pack(side=tk.LEFT)
        title = f"{MONTHS[self._month.month - 1]} {self._month.year}"
        lbl(nav, title, 17, 'bold', width=18, anchor='center').pack(side=tk.LEFT, padx=8)
        Button(nav, "▶", lambda: self._go(1), variant='secondary', size='sm').pack(side=tk.LEFT)
        today = date.today().replace(day=1)
        if self._month != today:
            Button(nav, "Aujourd'hui", lambda: self._go_to(today), variant='ghost', size='sm').pack(
                side=tk.LEFT, padx=(12, 0))
        if self.mb_missing():
            lbl(nav, "⚠ taux de change manquant : " + ", ".join(sorted(self.mb.missing_currencies)),
                10, color='warning').pack(side=tk.LEFT, padx=16)

    def mb_missing(self) -> bool:
        return bool(getattr(self, 'mb', None) and self.mb.missing_currencies)

    def _go(self, delta: int):
        self._month = shift_month(self._month, delta)
        self.rebuild()

    def _go_to(self, month: date):
        self._month = month
        self.rebuild()

    # ------------------------------------------------------------------
    def _settings_bar(self, parent):
        bg = theme.c('bg')
        mb = self.mb
        card = Card(parent, padding=14)
        card.pack(fill=tk.X, pady=(theme.pad(14), 0))
        row = tk.Frame(card.body, bg=card.card_bg)
        row.pack(fill=tk.X)
        lbl(row, "Budget des dépenses", 12, 'bold').pack(side=tk.LEFT)
        Segmented(row, [('detailed', "Détaillé par catégorie"), ('total', "Montant global")], mb.mode,
                  self._on_mode).pack(side=tk.LEFT, padx=14)
        right = tk.Frame(row, bg=card.card_bg)
        right.pack(side=tk.RIGHT)
        if mb.mode == 'total':
            lbl(right, "Budget du mois", 11, color='text_muted').pack(side=tk.LEFT, padx=(0, 8))
            self.total_input = TextInput(right, value=fmt_input(mb.total_planned or ''), width=10,
                                         on_commit=self._save_total, placeholder="0")
            self.total_input.pack(side=tk.LEFT, padx=(0, 18))
        lbl(right, "Revenus prévus", 11, color='text_muted').pack(side=tk.LEFT, padx=(0, 8))
        self.income_input = TextInput(right, value=fmt_input(mb.income_planned or ''), width=10,
                                      on_commit=self._save_income_planned, placeholder="0")
        self.income_input.pack(side=tk.LEFT)

    def _on_mode(self, mode: str):
        set_month_setting(month_key(self._month), mode=mode)
        self.rebuild()

    @staticmethod
    def _parse(text: str):
        try:
            return float(text.replace('\u00a0', '').replace(' ', '').replace(',', '.'))
        except ValueError:
            return None

    def _save_total(self, text: str):
        value = self._parse(text) if text.strip() else 0.0
        if value is not None and value >= 0 and abs(value - (self.mb.total_planned or 0)) > 1e-9:
            set_month_setting(month_key(self._month), total=value)
            self.frame.after_idle(self.rebuild)

    def _save_income_planned(self, text: str):
        value = self._parse(text) if text.strip() else None
        current = self.mb.income_planned
        if text.strip() and value is None:
            return
        if (value or 0) != (current or 0):
            set_month_setting(month_key(self._month), income_planned=value)
            set_default_income(value)      # reconduit aux mois suivants
            self.frame.after_idle(self.rebuild)

    # ------------------------------------------------------------------
    def _kpis(self, parent):
        mb, base = self.mb, self.base
        bg = theme.c('bg')
        grid = tk.Frame(parent, bg=bg)
        grid.pack(fill=tk.X, pady=(theme.pad(14), 0))
        for i in range(4):
            grid.grid_columnconfigure(i, weight=1, uniform='bk')

        planned_income = f"prévu {theme.money(mb.income_planned, base)}" if mb.income_planned else \
            f"dont {theme.money(sum(i.amount for i in mb.incomes if i.source == 'passive'), base)} passifs"
        StatCard(grid, "Revenus", theme.money(mb.income_actual, base), planned_income,
                 color=theme.c('success'), value_color='success').grid(row=0, column=0, sticky='nsew', padx=(0, 8))

        budget = mb.total_planned
        over = budget > 0 and mb.expense_actual > budget
        left = budget - mb.expense_actual
        sub = (f"budget {theme.number(budget, 0)} · "
               + (f"dépassé de {theme.number(-left, 0)}" if over else f"reste {theme.number(left, 0)}")) \
            if budget > 0 else "pas de budget défini"
        if theme.s['hide_amounts']:
            sub = "budget •••• · reste ••••" if budget > 0 else sub
        StatCard(grid, "Dépenses", theme.money(mb.expense_actual, base), sub,
                 color=theme.c('danger'), value_color='danger' if over else 'text',
                 sub_color='danger' if over else 'text_muted').grid(row=0, column=1, sticky='nsew', padx=8)

        inv_sub = (f"prévu {theme.number(mb.invest_planned, 0)} · dispo {theme.number(mb.available, 0)}"
                   if mb.invest_planned else f"disponible {theme.number(mb.available, 0)}")
        if theme.s['hide_amounts']:
            inv_sub = "prévu •••• · dispo ••••"
        StatCard(grid, "Investi / épargné", theme.money(mb.invest_actual, base), inv_sub,
                 color=theme.c('accent')).grid(row=0, column=2, sticky='nsew', padx=8)

        rate = theme.pct(mb.savings_rate, 0, signed=False) + " des revenus" if mb.savings_rate is not None else "—"
        StatCard(grid, "Épargne du mois", theme.money_signed(mb.savings, base), f"taux d'épargne : {rate}",
                 color=theme.c('warning'), value_color=theme.pnl_color(mb.savings)).grid(
            row=0, column=3, sticky='nsew', padx=(8, 0))

    # ------------------------------------------------------------------
    def _empty_categories(self, parent):
        card = Card(parent, padding=36)
        card.pack(fill=tk.X, pady=(theme.pad(14), 0))
        lbl(card.body, "Créez vos catégories", 16, 'bold', anchor='center').pack(fill=tk.X)
        lbl(card.body, "Créez les catégories de votre choix (logement, courses, loisirs…) ou liez-en à vos actifs "
                       "(ex. 500 € par mois en MSCI World, calculé automatiquement depuis vos achats).",
            11, color='text_muted', anchor='center', wraplength=700).pack(pady=(6, 16))
        row = tk.Frame(card.body, bg=card.card_bg)
        row.pack()
        Button(row, "＋  Nouvelle catégorie", lambda: CategoryDialog(self.frame, self.rebuild),
               variant='primary', size='lg').pack(side=tk.LEFT, padx=6)
        Button(row, "Ajouter les catégories classiques", self._add_defaults, variant='secondary',
               size='lg').pack(side=tk.LEFT, padx=6)

    def _add_defaults(self):
        for i, (name, color) in enumerate(DEFAULT_CATEGORIES):
            upsert_category(create_category(name, color, 'expense', 0.0))
        self.rebuild()
        toast(self.frame, "Catégories ajoutées : renseignez les montants prévus avec « Prévu »", 'info')

    # ------------------------------------------------------------------
    def _categories_card(self, parent) -> Card:
        mb, base = self.mb, self.base
        card = Card(parent, padding=20)
        body = card.body
        lbl(body, "Catégories du mois", 15, 'bold').pack(anchor='w', pady=(0, 10))
        if mb.mode == 'total' and mb.total_planned > 0:
            self._progress_line(body, "Budget global", mb.expense_actual, mb.total_planned, theme.c('accent'))
        spent_total = mb.expense_actual or 1.0
        for row in mb.rows:
            self._category_row(body, row, spent_total)
        return card

    def _progress_line(self, parent, label: str, actual: float, planned: float, color: str):
        surface = parent.cget('bg')
        top = tk.Frame(parent, bg=surface)
        top.pack(fill=tk.X, pady=(0, 4))
        lbl(top, label, 12, 'bold', bg=surface).pack(side=tk.LEFT)
        over = actual > planned
        lbl(top, f"{theme.money(actual, self.base)} / {theme.money(planned, self.base)}", 11, 'bold',
            'danger' if over else 'text', bg=surface, anchor='e').pack(side=tk.RIGHT)
        self._bar(parent, min(actual / planned, 1.0) * 100 if planned > 0 else 0,
                  theme.c('danger') if over else color).pack(fill=tk.X, pady=(0, theme.pad(12)))

    def _bar(self, parent, pct: float, color: str) -> tk.Canvas:
        surface = parent.cget('bg')
        bar = tk.Canvas(parent, height=8, bg=surface, highlightthickness=0, bd=0)

        def draw(event=None, c=bar):
            c.delete('all')
            w = c.winfo_width()
            c.create_rectangle(0, 0, w, 8, fill=theme.c('surface_alt'), outline='')
            if pct > 0:
                c.create_rectangle(0, 0, max(3, w * min(pct, 100) / 100), 8, fill=color, outline='')

        bar.bind('<Configure>', draw)
        return bar

    def _category_row(self, parent, row, spent_total: float):
        mb, base = self.mb, self.base
        cat = row.category
        surface = parent.cget('bg')
        wrap = tk.Frame(parent, bg=surface)
        wrap.pack(fill=tk.X, pady=(0, theme.pad(14)))

        top = tk.Frame(wrap, bg=surface)
        top.pack(fill=tk.X)
        tk.Label(top, text='●', fg=cat.get('color', '#3b82f6'), bg=surface, font=F(11)).pack(side=tk.LEFT)
        lbl(top, f" {cat['name']}", 12, 'bold', bg=surface).pack(side=tk.LEFT)
        if row.linked:
            text = f"⚡ {row.linked_label}" + (" · ajusté" if row.override is not None else " · auto")
            Badge(top, text, 'warning' if row.link_missing else 'accent_text').pack(side=tk.LEFT, padx=8)

        actions = tk.Frame(top, bg=surface)
        actions.pack(side=tk.RIGHT)
        Button(actions, "＋", lambda c=cat: self._add_expense(c['id']), variant='success_soft', size='sm').pack(
            side=tk.LEFT, padx=(0, 4))
        Button(actions, "Prévu", lambda r=row: PlannedDialog(self.frame, self.rebuild, self._month,
                                                              r.category, r.planned),
               variant='secondary', size='sm').pack(side=tk.LEFT, padx=(0, 4))
        if row.linked and not row.link_missing:
            Button(actions, "Ajuster", lambda r=row: OverrideDialog(self.frame, self.rebuild, self._month, r),
                   variant='secondary', size='sm').pack(side=tk.LEFT, padx=(0, 4))
        Button(actions, "✎", lambda c=cat: CategoryDialog(self.frame, self.rebuild, c), variant='secondary',
               size='sm').pack(side=tk.LEFT, padx=(0, 4))
        Button(actions, "✕", lambda c=cat: self._delete_category(c), variant='danger_ghost', size='sm').pack(
            side=tk.LEFT)

        planned_known = row.planned > 0 and (row.linked or mb.mode == 'detailed')
        if planned_known:
            over = row.actual > row.planned
            right_text = f"{theme.money(row.actual, base)} / {theme.money(row.planned, base)}"
            right_color = 'danger' if (over and not row.linked) else 'text'
            fill = theme.c('danger') if (over and not row.linked) else (
                theme.c('success') if (row.linked and over) else cat.get('color', '#3b82f6'))
            pct = row.actual / row.planned * 100
            sub = (f"dépassé de {theme.money(-row.remaining, base)}" if over and not row.linked else
                   (f"objectif atteint (+{theme.money(-row.remaining, base)})" if over else
                    f"reste {theme.money(row.remaining, base)}"))
        else:
            share = row.actual / spent_total * 100 if not row.linked and row.actual else 0
            right_text = theme.money(row.actual, base)
            right_color, fill, pct = 'text', cat.get('color', '#3b82f6'), share
            sub = ("non prévu" if row.linked or mb.mode == 'detailed' else
                   f"{theme.pct(share, 0, signed=False)} des dépenses")
        if row.linked and row.auto is not None:
            sub += f"   ·   achats : {theme.money(row.auto, base)}"
            if row.manual:
                sub += f" + saisi : {theme.money(row.manual, base)}"
        mid = tk.Frame(wrap, bg=surface)
        mid.pack(fill=tk.X, pady=(4, 4))
        lbl(mid, sub, 10, color='text_muted', bg=surface).pack(side=tk.LEFT)
        lbl(mid, right_text, 12, 'bold', right_color, bg=surface, anchor='e').pack(side=tk.RIGHT)
        self._bar(wrap, pct, fill).pack(fill=tk.X)

    # ------------------------------------------------------------------
    def _charts_card(self, parent) -> Card:
        mb, base = self.mb, self.base
        card = Card(parent, padding=20)
        body = card.body
        lbl(body, "Répartition des dépenses", 15, 'bold').pack(anchor='w', pady=(0, 10))
        slices = [(r.category['name'], r.actual, r.category.get('color', '#3b82f6'))
                  for r in mb.expense_rows if r.actual > 0]
        row = tk.Frame(body, bg=card.card_bg)
        row.pack(fill=tk.X)
        donut = DonutChart(row, size=170, thickness=26)
        donut.pack(side=tk.LEFT, padx=(0, 16))
        donut.set_data(slices, short_money(mb.expense_actual, base), "dépensés")
        legend = tk.Frame(row, bg=card.card_bg)
        legend.pack(side=tk.LEFT, fill=tk.X, expand=True)
        total = sum(v for _, v, _ in slices) or 1.0
        for name, value, color in sorted(slices, key=lambda s: -s[1])[:7]:
            line = tk.Frame(legend, bg=card.card_bg)
            line.pack(fill=tk.X, pady=2)
            tk.Label(line, text='●', fg=color, bg=card.card_bg, font=F(10)).pack(side=tk.LEFT)
            lbl(line, f" {name}", 11, bg=card.card_bg).pack(side=tk.LEFT)
            lbl(line, theme.pct(value / total * 100, 0, signed=False), 11, 'bold', bg=card.card_bg,
                anchor='e').pack(side=tk.RIGHT)
        if not slices:
            lbl(legend, "Aucune dépense ce mois-ci.", 11, color='text_muted').pack(anchor='w')

        lbl(body, "Dépenses des 6 derniers mois", 15, 'bold').pack(anchor='w', pady=(theme.pad(20), 8))
        months = recent_months(self._month, 6, base)
        items = [(SHORT_MONTHS[m.first.month - 1], m.expense_actual,
                  theme.c('accent') if m.key == mb.key else theme.c('text_faint')) for m in months]
        chart = BarChart(body, height=170)
        chart.pack(fill=tk.X)
        chart.set_data(items, target=mb.total_planned if mb.total_planned > 0 else None)
        return card

    # ------------------------------------------------------------------
    def _movements(self, parent):
        bg = theme.c('bg')
        mb, base = self.mb, self.base
        grid = tk.Frame(parent, bg=bg)
        grid.pack(fill=tk.X, pady=(theme.pad(16), 0))
        grid.grid_columnconfigure(0, weight=1, uniform='mv')
        grid.grid_columnconfigure(1, weight=1, uniform='mv')

        # --- dépenses
        card = Card(grid, padding=18)
        card.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        head = tk.Frame(card.body, bg=card.card_bg)
        head.pack(fill=tk.X, pady=(0, 8))
        lbl(head, "Dépenses du mois", 15, 'bold').pack(side=tk.LEFT)
        Badge(head, str(len(mb.expenses))).pack(side=tk.LEFT, padx=10)
        if not mb.expenses:
            lbl(card.body, "Aucune dépense saisie ce mois-ci.", 11, color='text_muted').pack(anchor='w', pady=8)
        categories = {c['id']: c for c in (r.category for r in mb.rows)}
        for e in mb.expenses[:60]:
            cat = categories.get(e.get('category_id'), {})
            line = tk.Frame(card.body, bg=card.card_bg)
            line.pack(fill=tk.X, pady=theme.pad(3))
            lbl(line, e.get('date', '')[8:10] + '/' + e.get('date', '')[5:7], 11, color='text_muted',
                width=6).pack(side=tk.LEFT)
            Badge(line, cat.get('name', '—'), cat.get('color', '#64748b')).pack(side=tk.LEFT)
            if e.get('note'):
                lbl(line, f"  {e['note']}", 10, color='text_muted').pack(side=tk.LEFT)
            Button(line, "✕", lambda x=e: self._delete_expense(x), variant='danger_ghost', size='sm').pack(
                side=tk.RIGHT)
            lbl(line, theme.money(e.get('amount', 0), base), 11, 'bold', 'danger', anchor='e').pack(
                side=tk.RIGHT, padx=10)

        # --- revenus
        card = Card(grid, padding=18)
        card.grid(row=0, column=1, sticky='nsew', padx=(8, 0))
        head = tk.Frame(card.body, bg=card.card_bg)
        head.pack(fill=tk.X, pady=(0, 8))
        lbl(head, "Revenus du mois", 15, 'bold').pack(side=tk.LEFT)
        Badge(head, str(len(mb.incomes))).pack(side=tk.LEFT, padx=10)
        if not mb.incomes:
            lbl(card.body, "Aucun revenu ce mois-ci. Les dividendes, intérêts et loyers saisis sur vos actifs "
                           "apparaissent ici automatiquement.", 11, color='text_muted', wraplength=420,
                justify='left').pack(anchor='w', pady=8)
        for inc in mb.incomes[:60]:
            line = tk.Frame(card.body, bg=card.card_bg)
            line.pack(fill=tk.X, pady=theme.pad(3))
            lbl(line, inc.date.strftime('%d/%m'), 11, color='text_muted', width=6).pack(side=tk.LEFT)
            Badge(line, "auto" if inc.source == 'passive' else "saisi",
                  'warning' if inc.source == 'passive' else 'success').pack(side=tk.LEFT)
            lbl(line, f"  {inc.label}", 11, bg=card.card_bg).pack(side=tk.LEFT)
            Button(line, "✕", lambda x=inc: self._delete_income(x), variant='danger_ghost', size='sm').pack(
                side=tk.RIGHT)
            lbl(line, theme.money(inc.amount, base), 11, 'bold', 'success', anchor='e').pack(side=tk.RIGHT, padx=10)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _add_expense(self, category_id=None):
        if not self.mb.rows:
            toast(self.frame, "Créez d'abord une catégorie", 'error')
            return
        ExpenseDialog(self.frame, self.rebuild, [r.category for r in self.mb.rows], self._month, category_id)

    def _add_income(self):
        BudgetIncomeDialog(self.frame, self.rebuild, self._month, on_asset_income=self._add_asset_income)

    def _add_asset_income(self):
        from app.Ui.budget_dialogs import asset_choices
        choices = asset_choices()
        if not choices:
            toast(self.frame, "Ajoutez d'abord un actif dans un portefeuille", 'error')
            return
        IncomeDialog(self.frame, self.rebuild, [(p, a) for p, a in choices if not a.get('closed')])

    def _delete_category(self, category: dict):
        n = count_category_expenses(category['id'])
        extra = f" Ses {n} dépense(s) saisie(s) seront aussi supprimées." if n else ''
        confirm(self.frame, "Supprimer la catégorie", f"Supprimer « {category['name']} » ?{extra}",
                confirm_text="Supprimer", danger=True, on_confirm=lambda: self._do_delete_category(category))

    def _do_delete_category(self, category: dict):
        delete_category(category['id'])
        self.rebuild()
        toast(self.frame, "Catégorie supprimée", 'info')

    def _delete_expense(self, expense: dict):
        confirm(self.frame, "Supprimer la dépense",
                f"Supprimer cette dépense de {theme.money(expense.get('amount', 0), self.base)} du "
                f"{fmt_date(date.fromisoformat(expense['date']))} ?", confirm_text="Supprimer", danger=True,
                on_confirm=lambda: (delete_expense(expense['id']), self.rebuild()))

    def _delete_income(self, inc):
        confirm(self.frame, "Supprimer le revenu",
                f"Supprimer « {inc.label} » de {theme.money(inc.amount, self.base)} ?",
                confirm_text="Supprimer", danger=True, on_confirm=lambda: self._do_delete_income(inc))

    def _do_delete_income(self, inc):
        if inc.source == 'manual':
            delete_budget_income(inc.ref['entry']['id'])
        else:
            delete_income_by_id(inc.ref['page'], inc.ref['asset']['id'], inc.ref['entry'].get('id', ''))
        self.rebuild()
