#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Export / import des données en un seul fichier CSV à plat

Le fichier contient une ligne par ordre (colonne `record` = order) et, pour que la restauration
soit complète, quelques lignes d'un autre type :
    meta, portfolio, asset, order, income, loan, liability, goal, snapshot
Séparateur « ; », encodage UTF-8 avec BOM (s'ouvre directement dans Excel), décimale « . ».

Le fichier peut être chiffré (AES-256-GCM) avec un code aléatoire de mots ou un code choisi.
Avant tout import qui remplace les données, une sauvegarde zip est créée dans data/backups/.
"""

import csv
import io
import json
import os
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from app.math.finance import is_buy, is_sell, parse_date, to_float
from app.utils import (
    ASSET_TYPES, INCOME_KINDS, SCHEMA_VERSION, get_assets, new_id,
    save_assets,
)
from app.utils.crypto import decrypt_bytes, encrypt_bytes, is_encrypted
from app.utils.finance_store import (
    LIABILITY_KINDS, get_goals, get_liabilities, get_snapshots, save_goals,
    save_liabilities, save_snapshots,
)
from app.utils.budget_store import get_budget, save_budget
from app.utils.calc_store import get_calculations, save_calculations
from app.utils.json_utils import (
    get_all_pages, get_data_dir, get_page_order_config, save_page_order, save_pages_config,
)

FORMAT = 'INVESTMENT-TRACKER-CSV-1'
DELIMITER = ';'
RESERVED = ('home', 'options', 'networth', 'budget', 'liabilities', 'goals', 'calculators')

COLUMNS = [
    'record', 'page', 'asset_id', 'asset_name', 'asset_type', 'currency', 'item_id', 'date',
    'kind', 'quantity', 'price', 'fees', 'amount', 'note', 'ticker', 'platform', 'tax_rate',
    'interest_rate', 'manual_value', 'manual_value_date', 'monthly_rent', 'monthly_charges',
    'closed', 'closed_date', 'label', 'loan_kind', 'principal', 'annual_rate', 'duration_months',
    'start_date', 'insurance_monthly', 'balance', 'target_amount', 'target_date',
    'monthly_contribution', 'expected_return', 'net_worth', 'assets', 'debt', 'partial',
    'scope', 'measure', 'link_page', 'link_asset', 'recurring', 'duration', 'color', 'planned',
    'category_id', 'mode', 'month',
    'face_value', 'coupon_rate', 'coupon_frequency', 'maturity_date', 'unit',
]

_TEXT_COLUMNS = {'asset_name', 'note', 'ticker', 'platform', 'label', 'page'}
_DANGEROUS_START = ('=', '+', '-', '@', '\t', '\r')


class ImportError_(Exception):
    """Fichier d'import invalide (message lisible)"""


# ----------------------------------------------------------------------
# Outils de format
# ----------------------------------------------------------------------
def _num(value: Any) -> str:
    if value is None or value == '':
        return ''
    try:
        return f"{float(value):.12g}"
    except (TypeError, ValueError):
        return str(value)


def _text(value: Any) -> str:
    """Texte protégé contre l'injection de formules (Excel) : préfixe ' si besoin"""
    text = '' if value is None else str(value)
    return "'" + text if text.startswith(_DANGEROUS_START) else text


def _untext(value: str) -> str:
    return value[1:] if value.startswith("'") and value[1:2] in _DANGEROUS_START else value


def _bool(value: Any) -> str:
    return 'true' if value else 'false'


def _parse_bool(value: str) -> bool:
    return str(value).strip().lower() in ('true', '1', 'oui', 'yes', 'vrai')


def _parse_float(value: str, line: int, column: str, errors: List[str],
                 required: bool = False) -> Optional[float]:
    text = (value or '').strip()
    if not text:
        if required:
            errors.append(f"Ligne {line} : « {column} » est obligatoire.")
        return None
    try:
        return float(text.replace(',', '.'))
    except ValueError:
        errors.append(f"Ligne {line} : « {column} » n'est pas un nombre ({text}).")
        return None


def _parse_date(value: str, line: int, column: str, errors: List[str],
                required: bool = True) -> Optional[str]:
    text = (value or '').strip()
    if not text:
        if required:
            errors.append(f"Ligne {line} : « {column} » est obligatoire.")
        return None
    d = parse_date(text)
    if d is None:
        errors.append(f"Ligne {line} : « {column} » n'est pas une date valide ({text}).")
        return None
    return d.isoformat()


# ----------------------------------------------------------------------
# Export
# ----------------------------------------------------------------------
def build_rows(base_currency: str = '') -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []

    def add(**kw):
        row = {c: '' for c in COLUMNS}
        for key, value in kw.items():
            row[key] = _text(value) if key in _TEXT_COLUMNS else value
        rows.append(row)

    add(record='meta', item_id=FORMAT, date=date.today().isoformat(), currency=base_currency,
        note='Export Investment Tracker')

    pages = [p for p in get_all_pages() if p not in RESERVED]
    order = [p for p in get_page_order_config().get('page_order', []) if p in pages]
    pages = order + [p for p in pages if p not in order]
    for index, page in enumerate(pages):
        add(record='portfolio', page=page, item_id=str(index))

    for page in pages:
        for asset in get_assets(page):
            common = dict(page=page, asset_id=asset.get('id', ''), asset_name=asset.get('name', ''),
                          asset_type=asset.get('type', ''))
            fees = asset.get('fees')
            add(record='asset', **common, currency=asset.get('currency', ''),
                date=str(asset.get('created_at') or ''), ticker=asset.get('ticker') or '',
                platform=asset.get('platform') or '', tax_rate=_num(asset.get('tax_rate')),
                fees=_num(fees) if isinstance(fees, (int, float)) else (fees or ''),
                interest_rate=_num(asset.get('interest_rate')),
                manual_value=_num(asset.get('manual_value')),
                manual_value_date=asset.get('manual_value_date') or '',
                monthly_rent=_num(asset.get('monthly_rent')),
                monthly_charges=_num(asset.get('monthly_charges')),
                closed=_bool(asset.get('closed')), closed_date=asset.get('closed_date') or '',
                note=asset.get('notes') or '', face_value=_num(asset.get('face_value')),
                coupon_rate=_num(asset.get('coupon_rate')), coupon_frequency=_num(asset.get('coupon_frequency')),
                maturity_date=asset.get('maturity_date') or '', unit=asset.get('unit') or '')
            for o in asset.get('order_book') or []:
                qty, price = to_float(o.get('quantity')), to_float(o.get('price'))
                add(record='order', **common, currency=o.get('currency') or asset.get('currency', ''),
                    item_id=o.get('id', ''), date=str(o.get('date') or ''), kind=o.get('type', ''),
                    quantity=_num(qty), price=_num(price),
                    fees=_num(o.get('fees')) if isinstance(o.get('fees'), (int, float)) else (o.get('fees') or ''),
                    amount=_num(qty * price), note=o.get('note') or '')
            for d in asset.get('dividends') or []:
                add(record='income', **common, currency=d.get('currency') or asset.get('currency', ''),
                    item_id=d.get('id', ''), date=str(d.get('date') or ''), kind=d.get('kind', 'dividend'),
                    amount=_num(d.get('amount')), label=d.get('frequency') or '', note=d.get('note') or '')
            for loan in asset.get('loans') or []:
                add(record='loan', **common, item_id=loan.get('id', ''), label=loan.get('label') or '',
                    loan_kind=loan.get('kind', ''), principal=_num(loan.get('principal')),
                    annual_rate=_num(loan.get('annual_rate')),
                    duration_months=_num(loan.get('duration_months')),
                    start_date=loan.get('start_date') or '',
                    insurance_monthly=_num(loan.get('insurance_monthly')))

    for l in get_liabilities():
        add(record='liability', asset_name=l.get('name', ''), currency=l.get('currency', ''),
            item_id=l.get('id', ''), loan_kind=l.get('kind', ''), principal=_num(l.get('principal')),
            annual_rate=_num(l.get('annual_rate')), duration_months=_num(l.get('duration_months')),
            start_date=l.get('start_date') or '', insurance_monthly=_num(l.get('insurance_monthly')),
            balance=_num(l.get('balance')), note=l.get('notes') or '')
    for g in get_goals():
        link = g.get('link') or {}
        add(record='goal', asset_name=g.get('name', ''), item_id=g.get('id', ''),
            target_amount=_num(g.get('target_amount')), target_date=g.get('target_date') or '',
            monthly_contribution=_num(g.get('monthly_contribution')),
            expected_return=_num(g.get('expected_return')), note=g.get('notes') or '',
            date=g.get('created_at') or '', scope=g.get('scope', 'global'), measure=g.get('measure', ''),
            link_page=link.get('page', ''), link_asset=link.get('asset_id', ''),
            recurring=_bool(g.get('recurring')), duration=_num(g.get('duration')),
            start_date=g.get('start_date') or '')
    budget = get_budget()
    add(record='budget_meta', amount=_num(budget.get('default_income')))
    for c in budget['categories']:
        link = c.get('link') or {}
        add(record='budget_category', item_id=c.get('id', ''), asset_name=c.get('name', ''),
            color=c.get('color', ''), kind=c.get('kind', 'expense'), planned=_num(c.get('planned')),
            link_page=link.get('page', ''), link_asset=link.get('asset_id', ''))
    for month, settings in sorted(budget['months'].items()):
        add(record='budget_month', month=month, mode=settings.get('mode', 'detailed'),
            amount=_num(settings.get('total')), planned=_num(settings.get('income_planned')))
        for cid, value in sorted((settings.get('plan') or {}).items()):
            add(record='budget_plan', month=month, category_id=cid, planned=_num(value))
        for cid, value in sorted((settings.get('override') or {}).items()):
            add(record='budget_override', month=month, category_id=cid, amount=_num(value))
    for e in budget['expenses']:
        add(record='expense', item_id=e.get('id', ''), date=e.get('date', ''), amount=_num(e.get('amount')),
            category_id=e.get('category_id', ''), note=e.get('note') or '')
    for e in budget['incomes']:
        add(record='budget_income', item_id=e.get('id', ''), date=e.get('date', ''),
            amount=_num(e.get('amount')), note=e.get('note') or '')
    for calc in get_calculations():
        add(record='calculation', item_id=calc.get('id', ''), asset_name=calc.get('name', ''),
            kind=calc.get('calculator_id', ''), date=calc.get('updated_at', ''),
            note=json.dumps({'values': calc.get('values', {}), 'summary': calc.get('summary', []),
                             'created_at': calc.get('created_at', '')}, ensure_ascii=False))
    for s in get_snapshots():
        add(record='snapshot', date=s.get('date', ''), currency=s.get('currency', ''),
            net_worth=_num(s.get('net_worth')), assets=_num(s.get('assets')),
            debt=_num(s.get('debt')), partial=_bool(s.get('partial')))
    return rows


def rows_to_csv(rows: List[Dict[str, str]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, delimiter=DELIMITER, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def export_bytes(passphrase: Optional[str] = None, base_currency: str = '') -> bytes:
    """Contenu du fichier à écrire : CSV (UTF-8 avec BOM) ou CSV chiffré si un code est fourni"""
    data = rows_to_csv(build_rows(base_currency)).encode('utf-8-sig')
    return encrypt_bytes(data, passphrase) if passphrase else data


def suggested_filename(encrypted: bool) -> str:
    stamp = datetime.now().strftime('%Y%m%d')
    return f"investment_tracker_{stamp}.csv" + ('.enc' if encrypted else '')


# ----------------------------------------------------------------------
# Import
# ----------------------------------------------------------------------
@dataclass
class ImportData:
    pages: List[str] = field(default_factory=list)
    assets: Dict[Tuple[str, str], dict] = field(default_factory=dict)   # (page, id) -> asset
    liabilities: List[dict] = field(default_factory=list)
    goals: List[dict] = field(default_factory=list)
    snapshots: List[dict] = field(default_factory=list)
    budget: Dict[str, Any] = field(default_factory=lambda: {'categories': [], 'months': {}, 'expenses': [],
                                                           'incomes': [], 'default_income': None})
    calculations: List[dict] = field(default_factory=list)
    base_currency: str = ''

    @property
    def counts(self) -> Dict[str, int]:
        return {
            'portefeuilles': len(self.pages),
            'actifs': len(self.assets),
            'ordres': sum(len(a['order_book']) for a in self.assets.values()),
            'revenus': sum(len(a['dividends']) for a in self.assets.values()),
            'dettes liées': sum(len(a['loans']) for a in self.assets.values()),
            'dettes libres': len(self.liabilities),
            'objectifs': len(self.goals),
            'catégories budget': len(self.budget['categories']),
            'dépenses': len(self.budget['expenses']),
            'revenus saisis': len(self.budget['incomes']),
            'calculs enregistrés': len(self.calculations),
            'instantanés': len(self.snapshots),
        }


def needs_passphrase(blob: bytes) -> bool:
    return is_encrypted(blob)


def parse_export(blob: bytes, passphrase: Optional[str] = None) -> ImportData:
    """Déchiffre si besoin puis lit et valide le fichier (lève ImportError_ avec un message clair)"""
    if is_encrypted(blob):
        if not passphrase:
            raise ImportError_("Ce fichier est chiffré : saisissez son code.")
        blob = decrypt_bytes(blob, passphrase)   # WrongPassphrase si le code est faux
    try:
        text = blob.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ImportError_("Le fichier n'est pas un texte UTF-8 valide.")

    reader = csv.DictReader(io.StringIO(text), delimiter=DELIMITER)
    if not reader.fieldnames or 'record' not in reader.fieldnames:
        raise ImportError_("Ce fichier n'est pas un export Investment Tracker (colonne « record » absente).")

    errors: List[str] = []
    data = ImportData()
    meta_seen = False
    page_of_id: Dict[str, str] = {}

    def get(row, key) -> str:
        value = row.get(key) or ''
        return _untext(value) if key in _TEXT_COLUMNS else value

    for line, row in enumerate(reader, start=2):
        record = (row.get('record') or '').strip().lower()
        if not record:
            continue
        if record == 'meta':
            meta_seen = True
            if (row.get('item_id') or '').strip() != FORMAT:
                raise ImportError_("Version de fichier non reconnue.")
            data.base_currency = (row.get('currency') or '').strip()
        elif record == 'portfolio':
            page = get(row, 'page').strip()
            if not page or page in RESERVED:
                errors.append(f"Ligne {line} : nom de portefeuille invalide.")
            elif page not in data.pages:
                data.pages.append(page)
        elif record == 'asset':
            page, asset_id = get(row, 'page').strip(), (row.get('asset_id') or '').strip() or new_id()
            asset_type = (row.get('asset_type') or '').strip()
            if asset_type not in ASSET_TYPES:
                errors.append(f"Ligne {line} : type d'actif inconnu ({asset_type}).")
                continue
            if page and page not in data.pages and page not in RESERVED:
                data.pages.append(page)
            fees_text = (row.get('fees') or '').strip()
            try:
                fees = float(fees_text.replace(',', '.')) if fees_text else None
            except ValueError:
                fees = fees_text
            data.assets[(page, asset_id)] = {
                'schema_version': SCHEMA_VERSION, 'id': asset_id, 'type': asset_type,
                'name': get(row, 'asset_name'), 'ticker': get(row, 'ticker') or None,
                'currency': (row.get('currency') or '').strip(), 'platform': get(row, 'platform') or None,
                'tax_rate': _parse_float(row.get('tax_rate'), line, 'tax_rate', errors),
                'fees': fees, 'created_at': (row.get('date') or '').strip() or datetime.now().isoformat(timespec='seconds'),
                'order_book': [], 'dividends': [], 'loans': [],
                'interest_rate': _parse_float(row.get('interest_rate'), line, 'interest_rate', errors),
                'manual_value': _parse_float(row.get('manual_value'), line, 'manual_value', errors),
                'manual_value_date': (row.get('manual_value_date') or '').strip() or None,
                'monthly_rent': _parse_float(row.get('monthly_rent'), line, 'monthly_rent', errors),
                'monthly_charges': _parse_float(row.get('monthly_charges'), line, 'monthly_charges', errors),
                'notes': get(row, 'note') or None,
                'face_value': _parse_float(row.get('face_value'), line, 'face_value', errors),
                'coupon_rate': _parse_float(row.get('coupon_rate'), line, 'coupon_rate', errors),
                'coupon_frequency': (int(_parse_float(row.get('coupon_frequency'), line, 'coupon_frequency', errors) or 0)
                                     or None),
                'maturity_date': _parse_date(row.get('maturity_date'), line, 'maturity_date', errors, required=False),
                'unit': (row.get('unit') or '').strip() or None,
                'closed': _parse_bool(row.get('closed') or ''),
                'closed_date': (row.get('closed_date') or '').strip() or None,
            }
            page_of_id[asset_id] = page
            if not data.assets[(page, asset_id)]['name'] or not data.assets[(page, asset_id)]['currency']:
                errors.append(f"Ligne {line} : l'actif doit avoir un nom et une devise.")
        elif record in ('order', 'income', 'loan'):
            page, asset_id = get(row, 'page').strip(), (row.get('asset_id') or '').strip()
            asset = data.assets.get((page, asset_id))
            if asset is None:
                errors.append(f"Ligne {line} : {record} rattaché à un actif absent du fichier ({asset_id}).")
                continue
            if record == 'order':
                side = (row.get('kind') or '').strip().lower()
                if not (is_buy(side) or is_sell(side)):
                    errors.append(f"Ligne {line} : type d'ordre inconnu ({side}).")
                    continue
                qty = _parse_float(row.get('quantity'), line, 'quantity', errors, required=True)
                price = _parse_float(row.get('price'), line, 'price', errors, required=True)
                day = _parse_date(row.get('date'), line, 'date', errors)
                fees_text = (row.get('fees') or '').strip()
                try:
                    fees = float(fees_text.replace(',', '.')) if fees_text else None
                except ValueError:
                    fees = fees_text
                if qty is not None and price is not None and day:
                    asset['order_book'].append({
                        'id': (row.get('item_id') or '').strip() or new_id(),
                        'type': 'buy' if is_buy(side) else 'sell', 'quantity': qty, 'price': price,
                        'date': day, 'created_at': day, 'fees': fees, 'total_amount': qty * price,
                        'currency': (row.get('currency') or asset['currency']).strip(),
                        'note': get(row, 'note') or None,
                    })
            elif record == 'income':
                kind = (row.get('kind') or 'other').strip().lower()
                amount = _parse_float(row.get('amount'), line, 'amount', errors, required=True)
                day = _parse_date(row.get('date'), line, 'date', errors)
                if amount is not None and day:
                    asset['dividends'].append({
                        'id': (row.get('item_id') or '').strip() or new_id(),
                        'kind': kind if kind in INCOME_KINDS else 'other', 'amount': amount, 'date': day,
                        'currency': (row.get('currency') or asset['currency']).strip(),
                        'frequency': get(row, 'label') or None, 'note': get(row, 'note') or None,
                    })
            else:
                principal = _parse_float(row.get('principal'), line, 'principal', errors, required=True)
                rate = _parse_float(row.get('annual_rate'), line, 'annual_rate', errors, required=True)
                start = _parse_date(row.get('start_date'), line, 'start_date', errors)
                duration = _parse_float(row.get('duration_months'), line, 'duration_months', errors)
                insurance = _parse_float(row.get('insurance_monthly'), line, 'insurance_monthly', errors)
                if principal is not None and rate is not None and start:
                    asset['loans'].append({
                        'id': (row.get('item_id') or '').strip() or new_id(), 'label': get(row, 'label'),
                        'kind': (row.get('loan_kind') or 'amortizing').strip(), 'principal': principal,
                        'annual_rate': rate, 'start_date': start,
                        'duration_months': int(duration) if duration else None,
                        'insurance_monthly': insurance or 0.0,
                    })
        elif record == 'liability':
            kind = (row.get('loan_kind') or 'manual').strip()
            if kind not in LIABILITY_KINDS:
                errors.append(f"Ligne {line} : type de dette inconnu ({kind}).")
                continue
            duration = _parse_float(row.get('duration_months'), line, 'duration_months', errors)
            data.liabilities.append({
                'id': (row.get('item_id') or '').strip() or new_id(), 'name': get(row, 'asset_name'),
                'currency': (row.get('currency') or '').strip(), 'kind': kind,
                'principal': _parse_float(row.get('principal'), line, 'principal', errors),
                'annual_rate': _parse_float(row.get('annual_rate'), line, 'annual_rate', errors) or 0.0,
                'duration_months': int(duration) if duration else None,
                'start_date': _parse_date(row.get('start_date'), line, 'start_date', errors, required=False)
                              or date.today().isoformat(),
                'insurance_monthly': _parse_float(row.get('insurance_monthly'), line, 'insurance_monthly', errors) or 0.0,
                'balance': _parse_float(row.get('balance'), line, 'balance', errors),
                'notes': get(row, 'note') or None,
            })
        elif record == 'goal':
            target = _parse_float(row.get('target_amount'), line, 'target_amount', errors, required=True)
            duration = _parse_float(row.get('duration'), line, 'duration', errors)
            link_page, link_asset = (row.get('link_page') or '').strip(), (row.get('link_asset') or '').strip()
            data.goals.append({
                'id': (row.get('item_id') or '').strip() or new_id(), 'name': get(row, 'asset_name'),
                'scope': (row.get('scope') or 'global').strip() or 'global',
                'measure': (row.get('measure') or 'invest').strip() or 'invest',
                'link': {'page': link_page, 'asset_id': link_asset} if link_page and link_asset else None,
                'recurring': _parse_bool(row.get('recurring') or ''),
                'start_date': _parse_date(row.get('start_date'), line, 'start_date', errors, required=False),
                'duration': int(duration) if duration else None,
                'target_amount': target or 0.0,
                'target_date': _parse_date(row.get('target_date'), line, 'target_date', errors, required=False),
                'monthly_contribution': _parse_float(row.get('monthly_contribution'), line, 'monthly_contribution', errors) or 0.0,
                'expected_return': _parse_float(row.get('expected_return'), line, 'expected_return', errors) or 0.0,
                'notes': get(row, 'note') or None,
                'created_at': (row.get('date') or '').strip() or date.today().isoformat(),
            })
        elif record == 'budget_meta':
            data.budget['default_income'] = _parse_float(row.get('amount'), line, 'amount', errors)
        elif record == 'budget_category':
            planned = _parse_float(row.get('planned'), line, 'planned', errors) or 0.0
            link_page, link_asset = (row.get('link_page') or '').strip(), (row.get('link_asset') or '').strip()
            kind = (row.get('kind') or 'expense').strip()
            data.budget['categories'].append({
                'id': (row.get('item_id') or '').strip() or new_id(), 'name': get(row, 'asset_name'),
                'color': (row.get('color') or '#3b82f6').strip(), 'kind': kind if kind in ('expense', 'asset') else 'expense',
                'planned': planned,
                'link': {'page': link_page, 'asset_id': link_asset} if kind == 'asset' and link_page else None,
            })
        elif record in ('budget_month', 'budget_plan', 'budget_override'):
            month = (row.get('month') or '').strip()
            if len(month) != 7 or month[4] != '-':
                errors.append(f"Ligne {line} : mois invalide ({month}).")
                continue
            settings = data.budget['months'].setdefault(month, {})
            if record == 'budget_month':
                settings['mode'] = (row.get('mode') or 'detailed').strip()
                total = _parse_float(row.get('amount'), line, 'amount', errors)
                income = _parse_float(row.get('planned'), line, 'planned', errors)
                if total is not None:
                    settings['total'] = total
                if income is not None:
                    settings['income_planned'] = income
            else:
                category_id = (row.get('category_id') or '').strip()
                value = _parse_float(row.get('planned' if record == 'budget_plan' else 'amount'), line,
                                     'planned' if record == 'budget_plan' else 'amount', errors, required=True)
                if category_id and value is not None:
                    settings.setdefault('plan' if record == 'budget_plan' else 'override', {})[category_id] = value
        elif record in ('expense', 'budget_income'):
            amount = _parse_float(row.get('amount'), line, 'amount', errors, required=True)
            day = _parse_date(row.get('date'), line, 'date', errors)
            if amount is not None and day:
                entry = {'id': (row.get('item_id') or '').strip() or new_id(), 'date': day, 'amount': amount,
                         'note': get(row, 'note') or None}
                if record == 'expense':
                    entry['category_id'] = (row.get('category_id') or '').strip()
                    data.budget['expenses'].append(entry)
                else:
                    data.budget['incomes'].append(entry)
        elif record == 'calculation':
            try:
                payload = json.loads(row.get('note') or '{}')
                values = payload.get('values', {})
                assert isinstance(values, dict)
            except (ValueError, AssertionError):
                errors.append(f"Ligne {line} : contenu du calcul enregistré illisible.")
                continue
            stamp = (row.get('date') or '').strip() or datetime.now().isoformat(timespec='seconds')
            data.calculations.append({
                'id': (row.get('item_id') or '').strip() or new_id(), 'name': get(row, 'asset_name'),
                'calculator_id': (row.get('kind') or '').strip(), 'values': {k: str(v) for k, v in values.items()},
                'summary': payload.get('summary', []), 'created_at': payload.get('created_at') or stamp,
                'updated_at': stamp,
            })
        elif record == 'snapshot':
            day = _parse_date(row.get('date'), line, 'date', errors)
            net = _parse_float(row.get('net_worth'), line, 'net_worth', errors, required=True)
            if day and net is not None:
                data.snapshots.append({
                    'date': day, 'currency': (row.get('currency') or '').strip(), 'net_worth': net,
                    'assets': _parse_float(row.get('assets'), line, 'assets', errors) or 0.0,
                    'debt': _parse_float(row.get('debt'), line, 'debt', errors) or 0.0,
                    'partial': _parse_bool(row.get('partial') or ''),
                })
        else:
            errors.append(f"Ligne {line} : type de ligne inconnu ({record}).")

        if len(errors) >= 25:
            break

    if not meta_seen:
        raise ImportError_("Ce fichier n'est pas un export Investment Tracker (ligne « meta » absente).")
    if errors:
        shown = "\n".join(errors[:6])
        more = f"\n… et {len(errors) - 6} autre(s) erreur(s)." if len(errors) > 6 else ''
        raise ImportError_("Le fichier contient des erreurs, rien n'a été importé :\n" + shown + more)
    return data


# ----------------------------------------------------------------------
# Application de l'import
# ----------------------------------------------------------------------
def backup_data() -> str:
    """Sauvegarde zip de tous les fichiers JSON de data/ dans data/backups/ ; renvoie le chemin"""
    data_dir = get_data_dir()
    backups = os.path.join(data_dir, 'backups')
    os.makedirs(backups, exist_ok=True)
    path = os.path.join(backups, f"backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip")
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(os.listdir(data_dir)):
            if name.endswith('.json'):
                zf.write(os.path.join(data_dir, name), name)
    return path


def apply_import(data: ImportData, mode: str) -> Dict[str, Any]:
    """
    mode 'replace' : remplace toutes les données (sauvegarde zip créée avant)
    mode 'merge'   : ajoute ce qui manque (par identifiant), ne modifie rien d'existant
    Renvoie un résumé {'backup': chemin|None, 'added': {...}}
    """
    summary: Dict[str, Any] = {'backup': None, 'added': {}}
    added = summary['added']

    if mode == 'replace':
        summary['backup'] = backup_data()
        pages = list(data.pages)
        save_pages_config(['home'] + pages)
        save_page_order(['home'] + pages)
        for page in pages:
            save_assets(page, [a for (p, _), a in data.assets.items() if p == page])
        save_liabilities(data.liabilities)
        save_goals(data.goals)
        save_snapshots(data.snapshots)
        save_budget(data.budget)
        save_calculations(data.calculations)
        added.update(data.counts)
        return summary

    # --- fusion
    existing_pages = [p for p in get_all_pages()]
    new_pages = [p for p in data.pages if p not in existing_pages]
    if new_pages:
        save_pages_config(existing_pages + new_pages)
        order = get_page_order_config().get('page_order', []) or existing_pages
        save_page_order(order + [p for p in new_pages if p not in order])
    n_assets = n_orders = n_income = n_loans = 0
    for page in data.pages:
        current = get_assets(page)
        by_id = {a.get('id'): a for a in current}
        for (p, asset_id), asset in data.assets.items():
            if p != page:
                continue
            target = by_id.get(asset_id)
            if target is None:
                current.append(asset)
                n_assets += 1
                n_orders += len(asset['order_book'])
                n_income += len(asset['dividends'])
                n_loans += len(asset['loans'])
                continue
            for key, bucket in (('order_book', 'ordres'), ('dividends', 'revenus'), ('loans', 'dettes')):
                have = {x.get('id') for x in target.get(key, [])}
                for item in asset[key]:
                    if item.get('id') not in have:
                        target.setdefault(key, []).append(item)
                        if bucket == 'ordres':
                            n_orders += 1
                        elif bucket == 'revenus':
                            n_income += 1
                        else:
                            n_loans += 1
        save_assets(page, current)

    liabilities = get_liabilities()
    have = {x.get('id') for x in liabilities}
    fresh = [x for x in data.liabilities if x['id'] not in have]
    if fresh:
        save_liabilities(liabilities + fresh)
    goals = get_goals()
    have = {x.get('id') for x in goals}
    fresh_goals = [x for x in data.goals if x['id'] not in have]
    if fresh_goals:
        save_goals(goals + fresh_goals)
    budget = get_budget()
    n_budget = {'cat': 0, 'exp': 0, 'inc': 0}
    for key, bucket in (('categories', 'cat'), ('expenses', 'exp'), ('incomes', 'inc')):
        have = {x.get('id') for x in budget[key]}
        for item in data.budget[key]:
            if item['id'] not in have:
                budget[key].append(item)
                n_budget[bucket] += 1
    for month, settings in data.budget['months'].items():
        mine = budget['months'].setdefault(month, {})
        for k, v in settings.items():
            if isinstance(v, dict):
                target = mine.setdefault(k, {})
                for cid, value in v.items():
                    target.setdefault(cid, value)
            else:
                mine.setdefault(k, v)
    if budget.get('default_income') is None:
        budget['default_income'] = data.budget.get('default_income')
    save_budget(budget)
    calcs = get_calculations()
    have = {x['id'] for x in calcs}
    fresh_calcs = [x for x in data.calculations if x['id'] not in have]
    if fresh_calcs:
        save_calculations(calcs + fresh_calcs)
    snaps = get_snapshots()
    have = {x['date'] for x in snaps}
    fresh_snaps = [x for x in data.snapshots if x['date'] not in have]
    if fresh_snaps:
        save_snapshots(snaps + fresh_snaps)
    added.update({
        'portefeuilles': len(new_pages), 'actifs': n_assets, 'ordres': n_orders, 'revenus': n_income,
        'dettes liées': n_loans, 'dettes libres': len(fresh), 'objectifs': len(fresh_goals),
        'catégories budget': n_budget['cat'], 'dépenses': n_budget['exp'], 'revenus saisis': n_budget['inc'],
        'calculs enregistrés': len(fresh_calcs), 'instantanés': len(fresh_snaps),
    })
    return summary
