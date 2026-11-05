#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fenêtres de saisie pour les actifs

- AssetFormDialog : créer / modifier un actif (champs selon le type, dettes et levier)
- OrderDialog     : acheter / vendre (ou verser / retirer, apport / vente) avec date
- ValueDialog     : mettre à jour la valeur estimée (immobilier, autre actif)

Chaque ordre saisi est daté (date d'exécution modifiable, par défaut aujourd'hui) et
enregistré dans le carnet d'ordres de l'actif.
"""

import tkinter as tk
from datetime import date, datetime
from tkinter import ttk
from typing import Callable, Dict, List, Optional

from app.Ui.theme import theme
from app.Ui.widgets import (
    Badge, Button, Card, F, Modal, Segmented, Switch, TextInput, display_name, lbl, toast,
)
from app.backend.portfolio import compute_asset_metrics
from app.math.finance import compute_position, parse_date
from app.utils import (
    ASSET_TYPES, BOND_FREQUENCIES, METAL_TICKERS, METAL_UNITS, add_asset_to_page, add_order_by_id, asset_kind, create_asset,
    create_loan, create_order, get_asset_by_id, update_asset_by_id,
)

DATE_FORMATS = ('%d/%m/%Y', '%d/%m/%y', '%d-%m-%Y', '%d.%m.%Y', '%Y-%m-%d')


# ----------------------------------------------------------------------
# Lecture et validation des champs
# ----------------------------------------------------------------------
class FormError(Exception):
    """Erreur de saisie : message + champ à surligner"""

    def __init__(self, message: str, key: Optional[str] = None,
                 inputs: Optional[Dict[str, TextInput]] = None):
        super().__init__(message)
        self.key = key
        self.inputs = inputs


def fmt_date(d: date) -> str:
    return d.strftime('%d/%m/%Y')


def fmt_input(value) -> str:
    """Nombre affiché dans un champ (virgule décimale, sans zéros inutiles)"""
    if value is None or value == '':
        return ''
    try:
        return f"{float(value):.10g}".replace('.', ',')
    except (TypeError, ValueError):
        return str(value)


def read_text(inputs: Dict[str, TextInput], key: str) -> str:
    return inputs[key].get().strip() if key in inputs else ''


def read_number(inputs, key: str, label: str, required: bool = True,
                minimum: Optional[float] = None, strictly_positive: bool = False) -> Optional[float]:
    text = read_text(inputs, key)
    if not text:
        if required:
            raise FormError(f"{label} est obligatoire.", key, inputs)
        return None
    try:
        value = float(text.replace('\u00a0', '').replace(' ', '').replace(',', '.'))
    except ValueError:
        raise FormError(f"{label} doit être un nombre.", key, inputs)
    if strictly_positive and value <= 0:
        raise FormError(f"{label} doit être supérieur à 0.", key, inputs)
    if minimum is not None and value < minimum:
        raise FormError(f"{label} ne peut pas être inférieur à {minimum:g}.", key, inputs)
    return value


def read_date(inputs, key: str, label: str, allow_future: bool = False) -> date:
    text = read_text(inputs, key)
    if not text:
        raise FormError(f"{label} est obligatoire.", key, inputs)
    parsed = None
    for fmt in DATE_FORMATS:
        try:
            parsed = datetime.strptime(text, fmt).date()
            break
        except ValueError:
            continue
    if parsed is None:
        raise FormError(f"{label} n'est pas valide (format JJ/MM/AAAA).", key, inputs)
    if not allow_future and parsed > date.today():
        raise FormError(f"{label} ne peut pas être dans le futur.", key, inputs)
    return parsed


# ----------------------------------------------------------------------
# Construction de formulaires
# ----------------------------------------------------------------------
def add_fields(parent: tk.Frame, specs: List[tuple], inputs: Dict[str, TextInput],
               on_enter: Optional[Callable] = None) -> tk.Frame:
    """
    Ajoute une ligne de champs de même largeur.
    specs : (clé, libellé, obligatoire, valeur initiale, texte indicatif)
    """
    bg = parent.cget('bg')
    row = tk.Frame(parent, bg=bg)
    row.pack(fill=tk.X, pady=(0, theme.pad(12)))
    uniform = f"row{id(row)}"
    for i in range(len(specs)):
        row.grid_columnconfigure(i, weight=1, uniform=uniform)
    for i, (key, label, required, value, placeholder) in enumerate(specs):
        box = tk.Frame(row, bg=bg)
        box.grid(row=0, column=i, sticky='ew',
                 padx=(0 if i == 0 else 8, 0 if i == len(specs) - 1 else 8))
        lbl(box, label + (' *' if required else ''), 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        field = TextInput(box, placeholder=placeholder, value=value)
        field.pack(fill=tk.X)
        if on_enter:
            field.entry.bind('<Return>', lambda e: on_enter(), add='+')
        inputs[key] = field
    return row


def section_title(parent: tk.Frame, text: str):
    bg = parent.cget('bg')
    tk.Frame(parent, bg=theme.c('border'), height=1).pack(fill=tk.X, pady=(theme.pad(6), theme.pad(12)))
    lbl(parent, text, 12, 'bold', bg=bg).pack(anchor='w', pady=(0, theme.pad(10)))


def clear_errors(*groups):
    for inputs in groups:
        for field in inputs.values():
            field.mark_error(False)


def show_error(label: tk.Label, error: FormError):
    label.config(text=error.args[0])
    if error.inputs is not None and error.key in error.inputs:
        error.inputs[error.key].mark_error(True)
        error.inputs[error.key].focus()


# ----------------------------------------------------------------------
# Libellés des actions selon le type d'actif
# ----------------------------------------------------------------------
def action_labels(kind: str, side: str, asset_type: Optional[str] = None) -> tuple:
    """(texte du bouton, nom de l'ordre, titre du dialogue) pour 'buy' / 'sell'"""
    if asset_type in ('bond', 'collectible'):
        return {'buy': ('Acheter', 'Achat', 'Acheter'), 'sell': ('Vendre', 'Vente', 'Vendre')}[side]
    table = {
        'market': {'buy': ('Acheter', 'Achat', 'Acheter'), 'sell': ('Vendre', 'Vente', 'Vendre')},
        'savings': {'buy': ('Verser', 'Versement', 'Effectuer un versement'),
                    'sell': ('Retirer', 'Retrait', 'Effectuer un retrait')},
        'manual': {'buy': ('Apport', 'Apport', 'Ajouter un apport / une dépense'),
                   'sell': ('Vendre', 'Vente', 'Vendre')},
    }
    return table.get(kind, table['manual'])[side]


TYPE_HINTS = {
    'stock': "Action cotée : le prix est récupéré automatiquement grâce au ticker.",
    'etf': "ETF ou fonds coté : le prix est récupéré automatiquement grâce au ticker.",
    'crypto': "Ticker de type BTC-USD ou ETH-EUR : le prix est récupéré automatiquement.",
    'savings': "Livret, fonds euros… : la valeur est calculée avec le taux et vos versements.",
    'cash': "Compte courant, espèces, liquidités : le solde compte dans votre patrimoine.",
    'real_estate': "Bien immobilier : valeur estimée à mettre à jour, loyers et prêt possibles.",
    'bond': "Obligation : coupon, échéance et rendement à l'échéance calculés ; sans cours saisi, la valeur se rapproche du nominal.",
    'metal': "Or, argent, platine, palladium : physique ou ETC ; le prix vient du cours (GC=F, SI=F…) converti dans votre devise.",
    'collectible': "Montre, art, vin, voiture de collection, bijou… : vous estimez vous-même la valeur.",
    'other': "Tout actif dont vous estimez vous-même la valeur (société, objet, créance…).",
}


# ----------------------------------------------------------------------
# Créer / modifier un actif
# ----------------------------------------------------------------------
class AssetFormDialog:
    def __init__(self, widget, page_name: str, on_saved: Callable, asset: Optional[dict] = None):
        self.widget = widget
        self.page_name = page_name
        self.on_saved = on_saved
        self.asset = asset
        self.edit = asset is not None
        self.type_key = asset.get('type', 'stock') if self.edit else 'stock'
        self.inputs: Dict[str, TextInput] = {}
        self.type_inputs: Dict[str, TextInput] = {}
        self.loan_cards: List[dict] = []
        self._kept: Dict[str, str] = {}
        self.unit = (asset or {}).get('unit') or 'g'
        self.freq = int((asset or {}).get('coupon_frequency') or 1)
        surface = theme.c('surface')

        title = "Modifier l'actif" if self.edit else "Ajouter un actif"
        self.modal = Modal(widget, title, f"Portefeuille : {display_name(page_name)}",
                           width=780, scrollable=True)
        body = self.modal.body
        a = asset or {}

        # --- Type d'actif
        if self.edit:
            row = tk.Frame(body, bg=surface)
            row.pack(fill=tk.X, pady=(0, theme.pad(8)))
            lbl(row, "Type :", 11, color='text_muted').pack(side=tk.LEFT)
            Badge(row, ASSET_TYPES[self.type_key]['label'],
                  ASSET_TYPES[self.type_key]['color']).pack(side=tk.LEFT, padx=8)
        else:
            lbl(body, "Type d'actif", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
            self._type_keys = list(ASSET_TYPES)
            self.type_combo = ttk.Combobox(body, values=[v['label'] for v in ASSET_TYPES.values()],
                                           state='readonly', font=F(11))
            self.type_combo.current(self._type_keys.index(self.type_key))
            self.type_combo.pack(fill=tk.X)
            self.type_combo.bind('<<ComboboxSelected>>',
                                 lambda e: self._on_type(self._type_keys[self.type_combo.current()]))
            self.type_hint = lbl(body, TYPE_HINTS[self.type_key], 10, color='text_muted')
            self.type_hint.pack(anchor='w', pady=(6, theme.pad(14)))

        # --- Informations communes
        tax = a.get('tax_rate')
        if tax not in (None, ''):
            tax = float(tax) * 100 if float(tax) <= 1 else float(tax)
        add_fields(body, [
            ('name', "Nom", True, a.get('name', ''), "ex. iShares MSCI World, Livret A, Studio Lyon"),
            ('platform', "Plateforme / établissement", False, a.get('platform') or '', "ex. Boursorama"),
        ], self.inputs, self._submit)
        add_fields(body, [
            ('currency', "Devise", True, a.get('currency') or theme.s['default_currency'], "EUR"),
            ('tax_rate', "Taux d'imposition % (optionnel)", False, fmt_input(tax), "ex. 30"),
        ], self.inputs, self._submit)
        add_fields(body, [('notes', "Remarque / description (optionnel)", False, a.get('notes') or '',
                           "ex. Montre 1985, coffre en banque, lot n°3")], self.inputs, self._submit)

        # --- Champs propres au type
        self.type_frame = tk.Frame(body, bg=surface)
        self.type_frame.pack(fill=tk.X)
        self._build_type_fields()

        # --- Dettes
        section_title(body, "Dette / levier (optionnel)")
        lbl(body, "Prêt immobilier, crédit, marge sur titres… Plusieurs dettes possibles par actif.",
            10, color='text_muted').pack(anchor='w', pady=(0, theme.pad(10)))
        self.loans_frame = tk.Frame(body, bg=surface)
        self.loans_frame.pack(fill=tk.X)
        for loan in a.get('loans') or []:
            self._add_loan_card(loan, fit=False)
        Button(body, "＋  Ajouter une dette", lambda: self._add_loan_card(),
               variant='secondary', size='sm').pack(anchor='w', pady=(0, theme.pad(6)))

        # --- Pied de page
        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=380, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Enregistrer" if self.edit else "Ajouter", self._submit,
               variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close,
               variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['name'].entry)

    # ------------------------------------------------------------------
    def _on_type(self, key: str):
        self.type_key = key
        self._kept = {}
        self.type_hint.config(text=TYPE_HINTS[key])
        self._build_type_fields()
        self.modal.fit()

    def _rebuild_keeping_values(self):
        """Reconstruit les champs du type en conservant ce qui est déjà saisi (changement d'unité, de fréquence)"""
        self._kept = {k: v.get() for k, v in self.type_inputs.items()}
        self._build_type_fields()
        self.modal.fit()

    def _set_unit(self, key: str):
        self.unit = key
        self._rebuild_keeping_values()

    def _set_freq(self, key: int):
        self.freq = key
        self._rebuild_keeping_values()

    def _fill_ticker(self, ticker: str):
        if 'ticker' in self.type_inputs:
            self.type_inputs['ticker'].set(ticker)

    def _build_type_fields(self):
        for w in self.type_frame.winfo_children():
            w.destroy()
        self.type_inputs = {}
        f, a, t, edit = self.type_frame, self.asset or {}, self.type_key, self.edit
        kind = ASSET_TYPES[t]['kind']
        today = fmt_date(date.today())

        kept = self._kept

        def row(*specs):
            specs = [(k, lab, req, kept.get(k, val), ph) for k, lab, req, val, ph in specs]
            add_fields(f, specs, self.type_inputs, self._submit)

        if t == 'metal':
            lbl(f, "Métal", 10, 'bold', 'text_muted', bg=f.cget('bg')).pack(anchor='w', pady=(0, 4))
            Segmented(f, [(code, name) for code, name in METAL_TICKERS], kept.get('ticker') or a.get('ticker') or '',
                      self._fill_ticker).pack(anchor='w', pady=(0, theme.pad(12)))
            row(('ticker', "Ticker du cours (par once)", False, a.get('ticker') or 'GC=F', "ex. GC=F pour l'or"))
            if edit:
                lbl(f, f"Quantité saisie en : {METAL_UNITS.get(self.unit, ('',))[0].lower()} (non modifiable : "
                       "vos ordres sont enregistrés dans cette unité)", 10, color='text_muted',
                    bg=f.cget('bg')).pack(anchor='w', pady=(0, theme.pad(12)))
            else:
                lbl(f, "Quantité saisie en", 10, 'bold', 'text_muted', bg=f.cget('bg')).pack(anchor='w', pady=(0, 4))
                Segmented(f, [(k, v[0]) for k, v in METAL_UNITS.items()], self.unit, self._set_unit).pack(
                    anchor='w', pady=(0, theme.pad(12)))
            if not edit:
                u = self.unit
                section_title(f, "Premier achat")
                row(('quantity', f"Quantité ({u})", True, '', ''),
                    ('price', f"Prix d'achat par {u}", True, '', ''),
                    ('fees', "Frais (optionnel)", False, '', ''))
                row(('date', "Date de l'achat", True, today, "JJ/MM/AAAA"))
        elif kind == 'market':
            row(('ticker', "Ticker (pour les prix en ligne)", False, a.get('ticker') or '',
                 "ex. AAPL, IWDA.AS, BTC-USD"))
            if not edit:
                section_title(f, "Premier achat")
                row(('quantity', "Quantité", True, '', ''),
                    ('price', "Prix d'achat unitaire", True, '', ''),
                    ('fees', "Frais (optionnel)", False, '', ''))
                row(('date', "Date de l'achat", True, today, "JJ/MM/AAAA"))
        elif kind == 'savings':
            cash = t == 'cash'
            row(('interest_rate', "Taux annuel %" + (" (optionnel)" if cash else ''), not cash,
                 fmt_input(a.get('interest_rate')), "ex. 3" if not cash else "0"))
            if not edit:
                section_title(f, "Solde initial" if cash else "Premier versement")
                row(('amount', "Solde" if cash else "Montant versé", True, '', ''),
                    ('date', "Date", True, today, "JJ/MM/AAAA"))
        elif t == 'bond':
            section_title(f, "Caractéristiques de l'obligation")
            row(('face_value', "Nominal total (remboursé à l'échéance)", True, fmt_input(a.get('face_value')), ''),
                ('coupon_rate', "Coupon annuel %", True, fmt_input(a.get('coupon_rate')), "ex. 3,5"),
                ('maturity_date', "Échéance", True,
                 fmt_date(parse_date(a.get('maturity_date'))) if a.get('maturity_date') else '', "JJ/MM/AAAA"))
            lbl(f, "Fréquence des coupons", 10, 'bold', 'text_muted', bg=f.cget('bg')).pack(anchor='w', pady=(0, 4))
            Segmented(f, list(BOND_FREQUENCIES.items()), self.freq, self._set_freq).pack(
                anchor='w', pady=(0, theme.pad(12)))
            if not edit:
                section_title(f, "Achat")
                row(('amount', "Prix payé (montant total)", True, '', ''),
                    ('fees', "Frais (optionnel)", False, '', ''),
                    ('date', "Date d'achat", True, today, "JJ/MM/AAAA"))
            row(('manual_value', "Valeur de marché actuelle (optionnel)", False,
                 fmt_input(a.get('manual_value')), "vide = estimée jusqu'au nominal"))
        elif t == 'real_estate':
            if not edit:
                section_title(f, "Acquisition")
                row(('amount', "Prix d'achat", True, '', ''),
                    ('fees', "Frais d'acquisition", False, '', ''),
                    ('date', "Date d'achat", True, today, "JJ/MM/AAAA"))
            section_title(f, "Valeur et revenus")
            row(('manual_value', "Valeur estimée actuelle", False, fmt_input(a.get('manual_value')),
                 "vide = prix de revient"),
                ('monthly_rent', "Loyer mensuel", False, fmt_input(a.get('monthly_rent')), ''),
                ('monthly_charges', "Charges mensuelles", False, fmt_input(a.get('monthly_charges')),
                 "taxe foncière, copro…"))
        else:  # other, collectible
            if not edit:
                section_title(f, "Investissement")
                row(('amount', "Prix d'achat" if t == 'collectible' else "Montant investi", True, '', ''),
                    ('date', "Date d'achat" if t == 'collectible' else "Date de l'investissement",
                     True, today, "JJ/MM/AAAA"))
            section_title(f, "Valeur")
            row(('manual_value', "Valeur estimée actuelle", False, fmt_input(a.get('manual_value')),
                 "vide = prix d'achat" if t == 'collectible' else "vide = montant investi"))

    # ------------------------------------------------------------------
    # Dettes
    # ------------------------------------------------------------------
    def _add_loan_card(self, loan: Optional[dict] = None, fit: bool = True):
        loan = loan or {}
        card = Card(self.loans_frame, padding=14, bg=theme.c('surface_alt'))
        card.pack(fill=tk.X, pady=(0, theme.pad(10)))
        bg = card.card_bg
        data = {'frame': card, 'inputs': {}, 'id': loan.get('id'),
                'kind': loan.get('kind') or 'amortizing'}

        head = tk.Frame(card.body, bg=bg)
        head.pack(fill=tk.X, pady=(0, 8))
        data['title'] = lbl(head, '', 11, 'bold', bg=bg)
        data['title'].pack(side=tk.LEFT)
        Button(head, "✕  Retirer", lambda: self._remove_loan(data),
               variant='danger_ghost', size='sm').pack(side=tk.RIGHT)

        Segmented(card.body, [('amortizing', "Amortissable"), ('interest_only', "In fine / marge")],
                  data['kind'], lambda k: data.__setitem__('kind', k)).pack(anchor='w', pady=(0, 10))

        inp = data['inputs']
        add_fields(card.body, [
            ('label', "Intitulé (optionnel)", False, loan.get('label') or '', "ex. Prêt immobilier"),
            ('principal', "Montant emprunté", True, fmt_input(loan.get('principal')), ''),
        ], inp, self._submit)
        add_fields(card.body, [
            ('annual_rate', "Taux annuel %", True, fmt_input(loan.get('annual_rate')), "ex. 3,5"),
            ('duration_months', "Durée en mois", False,
             fmt_input(loan.get('duration_months')), "ex. 240 (obligatoire si amortissable)"),
        ], inp, self._submit)
        add_fields(card.body, [
            ('start_date', "Date de début", True,
             fmt_date(parse_date(loan.get('start_date')) or date.today()), "JJ/MM/AAAA"),
            ('insurance_monthly', "Assurance / mois (optionnel)", False,
             fmt_input(loan.get('insurance_monthly') or ''), ''),
        ], inp, self._submit)

        self.loan_cards.append(data)
        self._renumber_loans()
        if fit:
            self.modal.fit()

    def _remove_loan(self, data: dict):
        self.loan_cards.remove(data)
        data['frame'].destroy()
        self._renumber_loans()
        self.modal.fit()

    def _renumber_loans(self):
        for i, card in enumerate(self.loan_cards, 1):
            card['title'].config(text=f"Dette n°{i}")

    def _collect_loans(self) -> List[dict]:
        loans = []
        for i, card in enumerate(self.loan_cards, 1):
            inp, prefix = card['inputs'], f"Dette n°{i} : "
            principal = read_number(inp, 'principal', prefix + "le montant emprunté", strictly_positive=True)
            rate = read_number(inp, 'annual_rate', prefix + "le taux", minimum=0)
            duration = read_number(inp, 'duration_months', prefix + "la durée", required=False,
                                   strictly_positive=True)
            if card['kind'] == 'amortizing' and not duration:
                raise FormError(prefix + "la durée est obligatoire pour un prêt amortissable.",
                                'duration_months', inp)
            start = read_date(inp, 'start_date', prefix + "la date de début", allow_future=True)
            insurance = read_number(inp, 'insurance_monthly', prefix + "l'assurance",
                                    required=False, minimum=0) or 0.0
            loan = create_loan(principal, rate, start.isoformat(), int(duration) if duration else None,
                               card['kind'], insurance, read_text(inp, 'label') or None)
            if card['id']:
                loan['id'] = card['id']
            loans.append(loan)
        return loans

    # ------------------------------------------------------------------
    # Enregistrement
    # ------------------------------------------------------------------
    def _submit(self):
        clear_errors(self.inputs, self.type_inputs, *[c['inputs'] for c in self.loan_cards])
        self.error.config(text='')
        try:
            if self.edit:
                message = self._save_edit()
            else:
                message = self._save_new()
        except FormError as e:
            show_error(self.error, e)
            return
        self.modal.close()
        toast(self.widget, message, 'success')
        self.on_saved()

    def _common(self) -> dict:
        name = read_text(self.inputs, 'name')
        if not name:
            raise FormError("Le nom est obligatoire.", 'name', self.inputs)
        currency = read_text(self.inputs, 'currency').upper()
        if not currency:
            raise FormError("La devise est obligatoire.", 'currency', self.inputs)
        tax = read_number(self.inputs, 'tax_rate', "Le taux d'imposition", required=False, minimum=0)
        if tax is not None and tax > 100:
            raise FormError("Le taux d'imposition doit être compris entre 0 et 100 %.", 'tax_rate', self.inputs)
        return {
            'name': name, 'currency': currency,
            'platform': read_text(self.inputs, 'platform') or None,
            'tax_rate': (tax / 100.0) if tax else None,
            'notes': read_text(self.inputs, 'notes') or None,
        }

    def _type_fields(self) -> dict:
        """Valeurs propres au type (hors ordre initial)"""
        t, ti = self.type_key, self.type_inputs
        fields: dict = {}
        if ASSET_TYPES[t]['kind'] == 'market':
            ticker = read_text(ti, 'ticker')
            fields['ticker'] = ticker.upper() if ticker else None
            if t == 'metal':
                fields['unit'] = self.unit
        elif ASSET_TYPES[t]['kind'] == 'savings':
            fields['interest_rate'] = read_number(ti, 'interest_rate', "Le taux annuel",
                                                  required=(t != 'cash'), minimum=0) or 0.0
        else:
            value = read_number(ti, 'manual_value', "La valeur estimée", required=False, minimum=0)
            fields['manual_value'] = value
            if t == 'bond':
                fields['face_value'] = read_number(ti, 'face_value', "Le nominal", strictly_positive=True)
                fields['coupon_rate'] = read_number(ti, 'coupon_rate', "Le coupon", minimum=0)
                fields['coupon_frequency'] = self.freq
                fields['maturity_date'] = read_date(ti, 'maturity_date', "L'échéance",
                                                    allow_future=True).isoformat()
            if t == 'real_estate':
                fields['monthly_rent'] = read_number(ti, 'monthly_rent', "Le loyer", required=False, minimum=0)
                fields['monthly_charges'] = read_number(ti, 'monthly_charges', "Les charges",
                                                        required=False, minimum=0)
        return fields

    def _save_new(self) -> str:
        common = self._common()
        fields = self._type_fields()
        t, ti, kind = self.type_key, self.type_inputs, ASSET_TYPES[self.type_key]['kind']

        # Ordre initial (daté)
        order_date = read_date(ti, 'date', "La date").isoformat()
        if kind == 'market':
            qty = read_number(ti, 'quantity', "La quantité", strictly_positive=True)
            price = read_number(ti, 'price', "Le prix d'achat", strictly_positive=True)
            fees = read_number(ti, 'fees', "Les frais", required=False, minimum=0)
            order = create_order('buy', qty, price, date=order_date, fees=fees, currency=common['currency'])
        else:
            amount = read_number(ti, 'amount', "Le montant", strictly_positive=True)
            fees = (read_number(ti, 'fees', "Les frais", required=False, minimum=0)
                    if t in ('real_estate', 'bond') else None)
            if t == 'bond' and parse_date(fields['maturity_date']) <= parse_date(order_date):
                raise FormError("L'échéance doit être postérieure à la date d'achat.", 'maturity_date', ti)
            order = create_order('buy', amount, 1.0, date=order_date, fees=fees, currency=common['currency'])

        loans = self._collect_loans()
        if fields.get('manual_value') is not None:
            fields['manual_value_date'] = date.today().isoformat()

        asset = create_asset(
            asset_type=t, order_book=[order], loans=loans, **common, **fields)
        if not add_asset_to_page(self.page_name, asset):
            raise FormError("Impossible d'écrire le fichier de données.")
        return f"« {common['name']} » ajouté au portefeuille"

    def _save_edit(self) -> str:
        common = self._common()
        fields = self._type_fields()
        loans = self._collect_loans()
        fresh = get_asset_by_id(self.page_name, self.asset['id'])
        if fresh is None:
            raise FormError("Cet actif n'existe plus.")
        if 'manual_value' in fields and fields['manual_value'] != fresh.get('manual_value'):
            fields['manual_value_date'] = date.today().isoformat() if fields['manual_value'] is not None else None
        fresh.update(common)
        fresh.update(fields)
        fresh['loans'] = loans
        if not update_asset_by_id(self.page_name, fresh['id'], fresh):
            raise FormError("Impossible d'écrire le fichier de données.")
        return f"« {common['name']} » mis à jour"


# ----------------------------------------------------------------------
# Acheter / vendre (verser / retirer / apport)
# ----------------------------------------------------------------------
class OrderDialog:
    def __init__(self, widget, page_name: str, asset: dict, side: str, on_saved: Callable):
        self.widget, self.page_name, self.asset = widget, page_name, asset
        self.side, self.on_saved = side, on_saved
        self.kind = asset_kind(asset)
        self.currency = asset.get('currency') or ''
        self.inputs: Dict[str, TextInput] = {}
        self.metrics = compute_asset_metrics(asset)
        surface = theme.c('surface')
        self.asset_type = asset.get('type')
        _, self.order_word, title = action_labels(self.kind, side, self.asset_type)
        unit = (asset.get('unit') or 'oz') if self.asset_type == 'metal' else ''
        self.unit_text = f" {unit}" if unit else ''

        self.modal = Modal(widget, f"{title}", asset.get('name', ''), width=560)
        body = self.modal.body
        today = fmt_date(date.today())
        sell = side == 'sell'

        if self.kind == 'market':
            held = self.metrics.quantity
            if sell:
                hold_row = tk.Frame(body, bg=surface)
                hold_row.pack(fill=tk.X, pady=(0, theme.pad(12)))
                lbl(hold_row, f"Vous détenez {theme.quantity(held)}{self.unit_text} · PRU {theme.money(self.metrics.pru, self.currency)}{'/' + unit if unit else ''}",
                    11, color='text_muted').pack(side=tk.LEFT)
                Button(hold_row, "Tout vendre", self._fill_all, variant='secondary',
                       size='sm').pack(side=tk.RIGHT)
            default_price = fmt_input(round(self.metrics.price, 6)) if self.metrics.price else ''
            add_fields(body, [('date', "Date de l'ordre", True, today, "JJ/MM/AAAA"),
                              ('quantity', f"Quantité{(' (' + unit + ')') if unit else ''}", True, '', ''),
                              ('price', (f"Prix par {unit} ({self.currency})" if unit
                                         else f"Prix unitaire ({self.currency})"), True, default_price, '')],
                       self.inputs, self._submit)
            add_fields(body, [('fees', "Frais (optionnel)", False, '', ''),
                              ('note', "Note (optionnel)", False, '', '')], self.inputs, self._submit)
        else:
            amount_label = {'buy': "Montant", 'sell': "Montant encaissé"}[side]
            if self.kind == 'manual' and sell:
                amount_label = "Prix de vente"
            elif self.kind == 'manual' and self.asset_type in ('bond', 'collectible'):
                amount_label = "Prix payé"
            add_fields(body, [('date', "Date de l'opération", True, today, "JJ/MM/AAAA"),
                              ('amount', f"{amount_label} ({self.currency})", True, '', '')],
                       self.inputs, self._submit)
            if self.kind == 'manual':
                add_fields(body, [('fees', "Frais (optionnel)", False, '', ''),
                                  ('note', "Note (optionnel)", False, '', '')], self.inputs, self._submit)
            else:
                add_fields(body, [('note', "Note (optionnel)", False, '', '')], self.inputs, self._submit)

        # Vente totale d'un bien / autre actif
        self.full_sale = None
        if self.kind == 'manual' and sell:
            row = tk.Frame(body, bg=surface)
            row.pack(fill=tk.X, pady=(0, theme.pad(8)))
            self.full_sale = Switch(row, True, lambda v: self._update_summary())
            self.full_sale.pack(side=tk.LEFT)
            texts = tk.Frame(row, bg=surface)
            texts.pack(side=tk.LEFT, padx=12)
            lbl(texts, "Vente totale", 11, 'bold').pack(anchor='w')
            lbl(texts, "Solde l'actif et considère ses dettes comme remboursées.", 10,
                color='text_muted').pack(anchor='w')

        self.summary = lbl(body, '', 11, 'bold', wraplength=500, justify='left')
        self.summary.pack(anchor='w', pady=(theme.pad(6), 0))
        for field in self.inputs.values():
            field.entry.bind('<KeyRelease>', self._update_summary, add='+')
        self._update_summary()

        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=260, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, self.order_word if self.kind != 'market' else title, self._submit,
               variant='danger' if sell else 'primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close,
               variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        first = 'quantity' if self.kind == 'market' else 'amount'
        self.modal.open(focus=self.inputs[first].entry)

    def _fill_all(self):
        self.inputs['quantity'].set(fmt_input(self.metrics.quantity))
        self._update_summary()

    def _try_number(self, key) -> float:
        try:
            return read_number(self.inputs, key, '', required=False) or 0.0
        except FormError:
            return 0.0

    def _update_summary(self, _event=None):
        sell = self.side == 'sell'
        text, color = '', 'text_muted'
        fees = self._try_number('fees')
        if self.kind == 'market':
            qty, price = self._try_number('quantity'), self._try_number('price')
            gross = qty * price
            if gross > 0:
                if sell:
                    net = gross - fees
                    realized = net - qty * self.metrics.pru
                    text = (f"Produit net : {theme.money(net, self.currency)}   ·   "
                            f"Plus-value réalisée : {theme.money_signed(realized, self.currency)}")
                    color = theme.pnl_color(realized)
                else:
                    text = f"Coût total (frais inclus) : {theme.money(gross + fees, self.currency)}"
                    color = 'text'
        else:
            amount = self._try_number('amount')
            if amount > 0:
                if self.kind == 'manual' and sell:
                    net = amount - fees
                    debt = self.metrics.debt
                    text = f"Produit net : {theme.money(net, self.currency)}"
                    if debt > 0 and self.full_sale is not None and self.full_sale.value:
                        text += (f"   ·   Dette remboursée : {theme.money(debt, self.currency)}"
                                 f"   ·   Reste : {theme.money(net - debt, self.currency)}")
                    color = 'text'
                else:
                    text, color = f"Montant : {theme.money(amount, self.currency)}", 'text'
        self.summary.config(text=text, fg=theme.c(color))

    def _submit(self):
        clear_errors(self.inputs)
        self.error.config(text='')
        try:
            order, updates = self._build_order()
        except FormError as e:
            show_error(self.error, e)
            return
        if not add_order_by_id(self.page_name, self.asset['id'], order, updates):
            self.error.config(text="Impossible d'écrire le fichier de données.")
            return
        self.modal.close()
        toast(self.widget, f"{self.order_word} enregistré(e) le {fmt_date(parse_date(order['date']))}", 'success')
        self.on_saved()

    def _build_order(self):
        inp = self.inputs
        d = read_date(inp, 'date', "La date")
        fees = read_number(inp, 'fees', "Les frais", required=False, minimum=0) if 'fees' in inp else None
        note = read_text(inp, 'note') or None
        side = self.side
        updates = None

        if self.kind == 'market':
            qty = read_number(inp, 'quantity', "La quantité", strictly_positive=True)
            price = read_number(inp, 'price', "Le prix unitaire", strictly_positive=True)
            if side == 'sell':
                before = [o for o in self.asset.get('order_book', [])
                          if (parse_date(o.get('date')) or date.min) <= d]
                held = compute_position(before).quantity
                if qty > held + 1e-9:
                    raise FormError(f"Vous ne détenez que {theme.quantity(held)} à cette date.", 'quantity', inp)
        else:
            qty = read_number(inp, 'amount', "Le montant", strictly_positive=True)
            price = 1.0
            if self.kind == 'manual' and side == 'sell' and self.full_sale is not None and self.full_sale.value:
                updates = {'closed': True, 'closed_date': d.isoformat()}

        order = create_order(side, qty, price, date=d.isoformat(), fees=fees,
                             currency=self.currency, note=note)
        return order, updates


# ----------------------------------------------------------------------
# Mettre à jour la valeur estimée
# ----------------------------------------------------------------------
class ValueDialog:
    def __init__(self, widget, page_name: str, asset: dict, on_saved: Callable):
        self.widget, self.page_name, self.asset, self.on_saved = widget, page_name, asset, on_saved
        self.inputs: Dict[str, TextInput] = {}
        currency = asset.get('currency') or ''
        self.modal = Modal(widget, "Mettre à jour la valeur", asset.get('name', ''), width=480)
        add_fields(self.modal.body, [
            ('value', f"Nouvelle valeur estimée ({currency})", True,
             fmt_input(asset.get('manual_value')), ''),
        ], self.inputs, self._submit)
        lbl(self.modal.body, "La date du jour est enregistrée avec la valeur.", 10,
            color='text_muted').pack(anchor='w')
        self.error = lbl(self.modal.footer, '', 10, color='danger')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Enregistrer", self._submit, variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['value'].entry)

    def _submit(self):
        clear_errors(self.inputs)
        try:
            value = read_number(self.inputs, 'value', "La valeur", minimum=0)
        except FormError as e:
            show_error(self.error, e)
            return
        fresh = get_asset_by_id(self.page_name, self.asset['id'])
        if fresh is None:
            self.error.config(text="Cet actif n'existe plus.")
            return
        fresh['manual_value'] = value
        fresh['manual_value_date'] = date.today().isoformat()
        update_asset_by_id(self.page_name, fresh['id'], fresh)
        self.modal.close()
        toast(self.widget, "Valeur mise à jour", 'success')
        self.on_saved()


# ----------------------------------------------------------------------
# Ajuster le solde d'un compte (épargne, liquidités)
# ----------------------------------------------------------------------
class BalanceDialog:
    """Saisit le solde réel : la différence est enregistrée comme versement ou retrait daté"""

    def __init__(self, widget, page_name: str, asset: dict, on_saved: Callable):
        self.widget, self.page_name, self.asset, self.on_saved = widget, page_name, asset, on_saved
        self.currency = asset.get('currency') or ''
        self.current = compute_asset_metrics(asset).value
        self.inputs: Dict[str, TextInput] = {}
        self.modal = Modal(widget, "Ajuster le solde", asset.get('name', ''), width=500)
        lbl(self.modal.body, f"Solde estimé actuel : {theme.money(self.current, self.currency)}",
            11, color='text_muted').pack(anchor='w', pady=(0, theme.pad(12)))
        add_fields(self.modal.body, [
            ('date', "Date", True, fmt_date(date.today()), "JJ/MM/AAAA"),
            ('balance', f"Nouveau solde ({self.currency})", True, fmt_input(round(self.current, 2)), ''),
        ], self.inputs, self._submit)
        self.summary = lbl(self.modal.body, '', 11, 'bold')
        self.summary.pack(anchor='w')
        self.inputs['balance'].entry.bind('<KeyRelease>', self._update, add='+')
        self._update()
        self.error = lbl(self.modal.footer, '', 10, color='danger')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Button(self.modal.footer, "Enregistrer", self._submit, variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['balance'].entry)

    def _delta(self) -> Optional[float]:
        try:
            return read_number(self.inputs, 'balance', '', minimum=0) - self.current
        except FormError:
            return None

    def _update(self, _event=None):
        delta = self._delta()
        if delta is None or abs(delta) < 0.005:
            self.summary.config(text='')
            return
        word = "Versement" if delta > 0 else "Retrait"
        self.summary.config(text=f"{word} de {theme.money(abs(delta), self.currency)} enregistré",
                            fg=theme.c('success' if delta > 0 else 'danger'))

    def _submit(self):
        clear_errors(self.inputs)
        try:
            d = read_date(self.inputs, 'date', "La date")
            balance = read_number(self.inputs, 'balance', "Le solde", minimum=0)
        except FormError as e:
            show_error(self.error, e)
            return
        delta = balance - self.current
        if abs(delta) < 0.005:
            self.modal.close()
            return
        order = create_order('buy' if delta > 0 else 'sell', abs(delta), 1.0, date=d.isoformat(),
                             currency=self.currency, note="Ajustement de solde")
        add_order_by_id(self.page_name, self.asset['id'], order)
        self.modal.close()
        toast(self.widget, "Solde ajusté", 'success')
        self.on_saved()
