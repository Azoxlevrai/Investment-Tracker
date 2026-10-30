#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fenêtres de saisie du suivi de patrimoine

- LiabilityDialog : dette indépendante d'un actif (crédit conso, prêt à un proche, carte…)
- IncomeDialog    : revenu encaissé (dividende, intérêts, loyer, autre) rattaché à un actif
- GoalDialog      : objectif de patrimoine
"""

import tkinter as tk
from datetime import date
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

from app.Ui.asset_dialogs import (
    FormError, add_fields, clear_errors, fmt_date, fmt_input, read_date, read_number,
    read_text, show_error,
)
from app.Ui.theme import theme
from app.Ui.widgets import Button, F, Modal, Segmented, Switch, TextInput, display_name, lbl, toast
from app.math.finance import parse_date
from app.utils import (
    INCOME_KINDS, add_income_by_id, create_dividend, create_goal,
    create_liability, upsert_goal, upsert_liability,
)


# ----------------------------------------------------------------------
# Dette indépendante
# ----------------------------------------------------------------------
class LiabilityDialog:
    def __init__(self, widget, on_saved: Callable, liability: Optional[dict] = None):
        self.widget, self.on_saved, self.liability = widget, on_saved, liability
        self.edit = liability is not None
        self.kind = (liability or {}).get('kind', 'amortizing')
        self.inputs: Dict[str, TextInput] = {}
        self.kind_inputs: Dict[str, TextInput] = {}
        surface = theme.c('surface')
        l = liability or {}

        self.modal = Modal(widget, "Modifier la dette" if self.edit else "Ajouter une dette",
                           "Dette qui n'est pas rattachée à un actif", width=640, scrollable=True)
        body = self.modal.body
        lbl(body, "Type de dette", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        Segmented(body, [('amortizing', "Amortissable"), ('interest_only', "In fine"),
                         ('manual', "Solde libre")], self.kind, self._on_kind).pack(anchor='w')
        self.hint = lbl(body, '', 10, color='text_muted')
        self.hint.pack(anchor='w', pady=(6, theme.pad(14)))
        add_fields(body, [
            ('name', "Intitulé", True, l.get('name', ''), "ex. Crédit auto, Carte de crédit"),
            ('currency', "Devise", True, l.get('currency') or theme.s['default_currency'], "EUR"),
        ], self.inputs, self._submit)
        self.kind_frame = tk.Frame(body, bg=surface)
        self.kind_frame.pack(fill=tk.X)
        add_fields(body, [('notes', "Remarque (optionnel)", False, l.get('notes') or '', '')],
                   self.inputs, self._submit)
        self._build_kind_fields()

        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=360, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Enregistrer" if self.edit else "Ajouter", self._submit,
               variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['name'].entry)

    def _on_kind(self, key: str):
        self.kind = key
        self._build_kind_fields()
        self.modal.fit()

    def _build_kind_fields(self):
        for w in self.kind_frame.winfo_children():
            w.destroy()
        self.kind_inputs = {}
        l = self.liability or {}
        self.hint.config(text={
            'amortizing': "Mensualités constantes : le capital restant dû est calculé automatiquement.",
            'interest_only': "Intérêts seuls, capital remboursé à l'échéance (ou jamais).",
            'manual': "Vous saisissez le solde dû (carte, découvert, prêt d'un proche…).",
        }[self.kind])
        f = self.kind_frame
        row = lambda *specs: add_fields(f, list(specs), self.kind_inputs, self._submit)
        if self.kind == 'manual':
            row(('balance', "Solde dû", True, fmt_input(l.get('balance')), ''),
                ('annual_rate', "Taux annuel % (optionnel)", False, fmt_input(l.get('annual_rate') or ''), ''))
        else:
            row(('principal', "Montant emprunté", True, fmt_input(l.get('principal')), ''),
                ('annual_rate', "Taux annuel %", True, fmt_input(l.get('annual_rate')), "ex. 4,2"))
            row(('duration_months', "Durée en mois", False, fmt_input(l.get('duration_months')),
                 "obligatoire si amortissable"),
                ('insurance_monthly', "Assurance / mois (optionnel)", False,
                 fmt_input(l.get('insurance_monthly') or ''), ''))
            row(('start_date', "Date de début", True,
                 fmt_date(parse_date(l.get('start_date')) or date.today()), "JJ/MM/AAAA"))

    def _submit(self):
        clear_errors(self.inputs, self.kind_inputs)
        self.error.config(text='')
        try:
            name = read_text(self.inputs, 'name')
            if not name:
                raise FormError("L'intitulé est obligatoire.", 'name', self.inputs)
            currency = read_text(self.inputs, 'currency').upper()
            if not currency:
                raise FormError("La devise est obligatoire.", 'currency', self.inputs)
            ki = self.kind_inputs
            notes = read_text(self.inputs, 'notes') or None
            if self.kind == 'manual':
                item = create_liability(
                    name, currency, 'manual',
                    balance=read_number(ki, 'balance', "Le solde", minimum=0),
                    annual_rate=read_number(ki, 'annual_rate', "Le taux", required=False, minimum=0) or 0.0,
                    start_date=date.today().isoformat() if not self.edit else (self.liability.get('start_date')),
                    notes=notes)
            else:
                duration = read_number(ki, 'duration_months', "La durée", required=False, strictly_positive=True)
                if self.kind == 'amortizing' and not duration:
                    raise FormError("La durée est obligatoire pour une dette amortissable.", 'duration_months', ki)
                item = create_liability(
                    name, currency, self.kind,
                    principal=read_number(ki, 'principal', "Le montant emprunté", strictly_positive=True),
                    annual_rate=read_number(ki, 'annual_rate', "Le taux", minimum=0),
                    duration_months=int(duration) if duration else None,
                    start_date=read_date(ki, 'start_date', "La date de début", allow_future=True).isoformat(),
                    insurance_monthly=read_number(ki, 'insurance_monthly', "L'assurance", required=False,
                                                  minimum=0) or 0.0,
                    notes=notes)
        except FormError as e:
            show_error(self.error, e)
            return
        if self.edit:
            item['id'] = self.liability['id']
        upsert_liability(item)
        self.modal.close()
        toast(self.widget, f"« {name} » enregistrée", 'success')
        self.on_saved()


# ----------------------------------------------------------------------
# Revenu encaissé
# ----------------------------------------------------------------------
KIND_BY_ASSET = {'real_estate': 'rent', 'savings': 'interest', 'cash': 'interest'}


class IncomeDialog:
    """choices : [(page, asset)] ; preselect : (page, asset_id) facultatif"""

    def __init__(self, widget, on_saved: Callable, choices: List[Tuple[str, dict]],
                 preselect: Optional[Tuple[str, str]] = None):
        self.widget, self.on_saved, self.choices = widget, on_saved, choices
        self.inputs: Dict[str, TextInput] = {}
        self.kind = 'dividend'
        surface = theme.c('surface')
        self.modal = Modal(widget, "Ajouter un revenu", "Dividende, intérêts, loyer… encaissé", width=600)
        body = self.modal.body

        lbl(body, "Actif concerné *", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        self.labels = [f"{display_name(p)}  ›  {a.get('name', '')}" for p, a in choices]
        self.combo = ttk.Combobox(body, values=self.labels, state='readonly', font=F(11))
        self.combo.pack(fill=tk.X, pady=(0, theme.pad(12)))
        index = 0
        if preselect:
            for i, (p, a) in enumerate(choices):
                if (p, a.get('id')) == preselect:
                    index = i
        if choices:
            self.combo.current(index)
        self.combo.bind('<<ComboboxSelected>>', lambda e: self._on_asset())

        lbl(body, "Type de revenu", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        self.seg_holder = tk.Frame(body, bg=surface)
        self.seg_holder.pack(anchor='w', pady=(0, theme.pad(12)))
        add_fields(body, [('date', "Date d'encaissement", True, fmt_date(date.today()), "JJ/MM/AAAA"),
                          ('amount', "Montant", True, '', '')], self.inputs, self._submit)
        add_fields(body, [('note', "Note (optionnel)", False, '', '')], self.inputs, self._submit)
        self.currency_label = lbl(body, '', 10, color='text_muted')
        self.currency_label.pack(anchor='w')

        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=260, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Ajouter", self._submit, variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self._on_asset()
        self.modal.open(focus=self.inputs['amount'].entry)

    def _current(self) -> Optional[Tuple[str, dict]]:
        i = self.combo.current()
        return self.choices[i] if 0 <= i < len(self.choices) else None

    def _on_asset(self):
        current = self._current()
        if not current:
            return
        page, asset = current
        self.kind = KIND_BY_ASSET.get(asset.get('type'), 'dividend')
        for w in self.seg_holder.winfo_children():
            w.destroy()
        Segmented(self.seg_holder, list(INCOME_KINDS.items()), self.kind,
                  lambda k: setattr(self, 'kind', k)).pack()
        self.currency_label.config(text=f"Devise : {asset.get('currency', '')}")
        rent = asset.get('monthly_rent')
        if asset.get('type') == 'real_estate' and rent:
            self.inputs['amount'].set(fmt_input(rent))

    def _submit(self):
        clear_errors(self.inputs)
        current = self._current()
        if not current:
            self.error.config(text="Ajoutez d'abord un actif.")
            return
        page, asset = current
        try:
            d = read_date(self.inputs, 'date', "La date")
            amount = read_number(self.inputs, 'amount', "Le montant", strictly_positive=True)
        except FormError as e:
            show_error(self.error, e)
            return
        entry = create_dividend(amount, d.isoformat(), asset.get('currency') or '', kind=self.kind,
                                note=read_text(self.inputs, 'note') or None)
        add_income_by_id(page, asset['id'], entry)
        self.modal.close()
        toast(self.widget, f"{INCOME_KINDS[self.kind]} enregistré", 'success')
        self.on_saved()


# ----------------------------------------------------------------------
# Objectif (global, mensuel, annuel, sur une période)
# ----------------------------------------------------------------------
class GoalDialog:
    SCOPES = [('global', "Patrimoine global"), ('monthly', "Mensuel"), ('annual', "Annuel"),
              ('period', "Sur une période")]

    def __init__(self, widget, on_saved: Callable, goal: Optional[dict] = None, scope: str = 'global'):
        self.widget, self.on_saved, self.goal = widget, on_saved, goal
        self.edit = goal is not None
        g = goal or {}
        self.scope = g.get('scope', scope)
        self.measure = g.get('measure', 'invest')
        self.recurring = bool(g.get('recurring', False))
        self.inputs: Dict[str, TextInput] = {}
        self.choices = self._asset_choices()
        self.base = theme.s['default_currency']
        surface = theme.c('surface')

        self.modal = Modal(widget, "Modifier l'objectif" if self.edit else "Nouvel objectif",
                           "Patrimoine visé, investissement ou épargne sur une période", width=640, scrollable=True)
        body = self.modal.body
        if not self.edit:
            lbl(body, "Type d'objectif", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
            Segmented(body, self.SCOPES, self.scope, self._on_scope).pack(anchor='w')
        self.hint = lbl(body, '', 10, color='text_muted', wraplength=560, justify='left')
        self.hint.pack(anchor='w', pady=(6, theme.pad(12)))
        self.form = tk.Frame(body, bg=surface)
        self.form.pack(fill=tk.X)
        self._build_form()

        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=300, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Enregistrer" if self.edit else "Créer", self._submit,
               variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['name'].entry)

    @staticmethod
    def _asset_choices():
        from app.Ui.budget_dialogs import asset_choices
        return asset_choices()

    # ------------------------------------------------------------------
    def _on_scope(self, key: str):
        self.scope = key
        self._build_form()
        self.modal.fit()

    def _on_measure(self, key: str):
        self.measure = key
        self._build_form()
        self.modal.fit()

    def _on_recurring(self, value: bool):
        self.recurring = value
        self._build_form()
        self.modal.fit()

    def _keep(self) -> dict:
        """Valeurs déjà saisies, conservées quand le formulaire est reconstruit"""
        if getattr(self, 'combo', None) is not None:
            try:
                self._combo_index = self.combo.current()
            except tk.TclError:
                pass
        return {k: v.get() for k, v in self.inputs.items()}

    def _build_form(self):
        kept = self._keep()
        for w in self.form.winfo_children():
            w.destroy()
        self.inputs = {}
        g = self.goal or {}
        surface = theme.c('surface')
        scope, base = self.scope, self.base
        self.hint.config(text={
            'global': "Patrimoine net visé : l'app estime la date d'arrivée dans trois scénarios.",
            'monthly': "Un montant à investir ou épargner chaque mois, par exemple 500 € par mois pendant 24 mois.",
            'annual': "Un montant à investir ou épargner chaque année, une fois ou de façon récurrente.",
            'period': "Un montant total sur une durée, par exemple 50 000 € investis sur 12 mois.",
        }[scope])

        def val(key, default=''):
            return kept.get(key) if key in kept else default

        add_fields(self.form, [('name', "Nom de l'objectif", True, val('name', g.get('name', '')),
                                "ex. Indépendance financière, MSCI World 500 €/mois")], self.inputs, self._submit)

        if scope == 'global':
            add_fields(self.form, [
                ('target_amount', f"Montant visé ({base})", True, val('target_amount', fmt_input(g.get('target_amount'))), ''),
                ('target_date', "Date souhaitée (optionnel)", False,
                 val('target_date', fmt_date(parse_date(g.get('target_date'))) if g.get('target_date') else ''),
                 "JJ/MM/AAAA"),
            ], self.inputs, self._submit)
            add_fields(self.form, [
                ('monthly_contribution', f"Épargne mensuelle prévue ({base})", False,
                 val('monthly_contribution', fmt_input(g.get('monthly_contribution') or '')), "0"),
                ('expected_return', "Rendement annuel espéré %", True,
                 val('expected_return', fmt_input(g.get('expected_return', 5.0))), "5"),
            ], self.inputs, self._submit)
            return

        # --- objectifs mensuel / annuel / période
        label = {'monthly': "Montant par mois", 'annual': "Montant par an", 'period': "Montant total sur la période"}[scope]
        add_fields(self.form, [('target_amount', f"{label} ({base})", True,
                                val('target_amount', fmt_input(g.get('target_amount'))), '')],
                   self.inputs, self._submit)
        lbl(self.form, "Ce qui est mesuré", 10, 'bold', 'text_muted', bg=surface).pack(anchor='w', pady=(0, 4))
        Segmented(self.form, [('invest', "Investissement réalisé"), ('savings', "Épargne (revenus − dépenses)")],
                  self.measure, self._on_measure).pack(anchor='w', pady=(0, theme.pad(12)))

        self.combo = None
        if self.measure == 'invest':
            lbl(self.form, "Actif concerné", 10, 'bold', 'text_muted', bg=surface).pack(anchor='w', pady=(0, 4))
            labels = ["Tous les actifs"] + [f"{display_name(p)}  ›  {a.get('name', '')}" for p, a in self.choices]
            self.combo = ttk.Combobox(self.form, values=labels, state='readonly', font=F(11))
            self.combo.pack(fill=tk.X, pady=(0, theme.pad(12)))
            link = g.get('link') or {}
            index = 0
            for i, (p, a) in enumerate(self.choices, 1):
                if p == link.get('page') and a.get('id') == link.get('asset_id'):
                    index = i
            self.combo.current(getattr(self, '_combo_index', index))
            lbl(self.form, "Seuls les achats (ordres d'achat, versements) comptent, calculés automatiquement.",
                10, color='text_muted', bg=surface).pack(anchor='w', pady=(0, theme.pad(12)))

        default_start = date.today().replace(day=1)
        if scope == 'annual':
            default_start = date(date.today().year, 1, 1)
        add_fields(self.form, [('start_date', "Début", True,
                                val('start_date', fmt_date(parse_date(g.get('start_date')) or default_start)),
                                "JJ/MM/AAAA")], self.inputs, self._submit)

        if scope == 'period':
            add_fields(self.form, [('duration', "Durée en mois", True,
                                    val('duration', fmt_input(g.get('duration') or 12)), "ex. 12")],
                       self.inputs, self._submit)
        else:
            row = tk.Frame(self.form, bg=surface)
            row.pack(fill=tk.X, pady=(0, theme.pad(10)))
            Switch(row, self.recurring, self._on_recurring).pack(side=tk.LEFT)
            texts = tk.Frame(row, bg=surface)
            texts.pack(side=tk.LEFT, padx=12)
            lbl(texts, "Objectif récurrent", 11, 'bold', bg=surface).pack(anchor='w')
            unit = 'mois' if scope == 'monthly' else 'années'
            lbl(texts, f"Se répète chaque {'mois' if scope == 'monthly' else 'année'} ; sinon une seule période.",
                10, color='text_muted', bg=surface).pack(anchor='w')
            if self.recurring:
                add_fields(self.form, [('duration', f"Pendant combien de {unit} ?", False,
                                        val('duration', fmt_input(g.get('duration') or '')),
                                        "vide = sans fin")], self.inputs, self._submit)

    # ------------------------------------------------------------------
    def _link(self) -> Optional[dict]:
        if self.measure != 'invest' or self.combo is None:
            return None
        index = self.combo.current()
        if index <= 0:
            return None
        page, asset = self.choices[index - 1]
        return {'page': page, 'asset_id': asset.get('id')}

    def _submit(self):
        clear_errors(self.inputs)
        self.error.config(text='')
        try:
            name = read_text(self.inputs, 'name')
            if not name:
                raise FormError("Le nom est obligatoire.", 'name', self.inputs)
            target = read_number(self.inputs, 'target_amount', "Le montant", strictly_positive=True)
            if self.scope == 'global':
                target_date = None
                if read_text(self.inputs, 'target_date'):
                    target_date = read_date(self.inputs, 'target_date', "La date souhaitée", allow_future=True)
                    if target_date <= date.today():
                        raise FormError("La date souhaitée doit être dans le futur.", 'target_date', self.inputs)
                monthly = read_number(self.inputs, 'monthly_contribution', "L'épargne mensuelle",
                                      required=False, minimum=0) or 0.0
                expected = read_number(self.inputs, 'expected_return', "Le rendement")
                if expected < -50 or expected > 50:
                    raise FormError("Le rendement doit rester entre −50 % et 50 %.", 'expected_return', self.inputs)
                item = create_goal(name, target, target_date.isoformat() if target_date else None,
                                   monthly, expected)
            else:
                start = read_date(self.inputs, 'start_date', "La date de début", allow_future=True)
                duration = None
                if 'duration' in self.inputs:
                    duration = read_number(self.inputs, 'duration', "La durée",
                                           required=(self.scope == 'period'), strictly_positive=True)
                    if duration is not None and duration != int(duration):
                        raise FormError("La durée doit être un nombre entier.", 'duration', self.inputs)
                item = create_goal(
                    name, target, scope=self.scope, measure=self.measure, link=self._link(),
                    recurring=self.recurring if self.scope != 'period' else False,
                    start_date=start.isoformat(), duration=int(duration) if duration else None)
        except FormError as e:
            show_error(self.error, e)
            return
        if self.edit:
            item['id'], item['created_at'] = self.goal['id'], self.goal.get('created_at', item['created_at'])
        upsert_goal(item)
        self.modal.close()
        toast(self.widget, f"Objectif « {name} » enregistré", 'success')
        self.on_saved()
