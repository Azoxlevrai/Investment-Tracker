#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Stockage du budget : data/budget.json

Contenu (saisies uniquement, les totaux sont calculés) :
- categories : catégories créées par l'utilisateur. kind 'expense' (dépense libre) ou 'asset'
               (liée à un actif : les achats de cet actif dans le mois comptent automatiquement)
- months     : réglages par mois « AAAA-MM » : mode ('total' ou 'detailed'), budget global,
               montants prévus propres à ce mois, montants réels ajustés à la main, revenus prévus
- expenses   : dépenses réelles (date, montant, catégorie, note)
- incomes    : revenus saisis à la main (salaire...) ; les revenus passifs des actifs
               (dividendes, intérêts, loyers) sont ajoutés automatiquement par le calcul
Les montants sont exprimés dans la devise de base.
"""

from datetime import date
from typing import Any, Callable, Dict, Optional

from app.utils.asset_utils import new_id, today_iso
from app.utils.json_utils import read_json_file, write_json_file

BUDGET_FILE = 'budget.json'

DEFAULT_CATEGORIES = [
    ("Logement", '#3b82f6'), ("Alimentation", '#10b981'), ("Transport", '#f59e0b'),
    ("Loisirs", '#8b5cf6'), ("Santé", '#ec4899'), ("Abonnements", '#14b8a6'),
]


def month_key(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def parse_month_key(key: str) -> date:
    year, month = key.split('-')
    return date(int(year), int(month), 1)


def _empty() -> Dict[str, Any]:
    return {'categories': [], 'months': {}, 'expenses': [], 'incomes': [], 'default_income': None}


def get_budget() -> Dict[str, Any]:
    data = read_json_file(BUDGET_FILE)
    data = data if isinstance(data, dict) else {}
    budget = _empty()
    for key, default in _empty().items():
        value = data.get(key)
        if key == 'default_income':
            budget[key] = value if isinstance(value, (int, float)) else None
        elif isinstance(value, type(default)):
            budget[key] = value
    return budget


def save_budget(budget: Dict[str, Any]) -> bool:
    return write_json_file(BUDGET_FILE, budget)


def update_budget(change: Callable[[Dict[str, Any]], Any]) -> Any:
    """Charge le budget, applique `change(budget)` puis enregistre ; renvoie le résultat de change"""
    budget = get_budget()
    result = change(budget)
    save_budget(budget)
    return result


# ----------------------------------------------------------------------
# Catégories
# ----------------------------------------------------------------------
def create_category(name: str, color: str = '#3b82f6', kind: str = 'expense', planned: float = 0.0,
                    link: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Crée une catégorie.
    kind='asset' + link={'page': ..., 'asset_id': ...} : catégorie liée à un actif
    planned : montant prévu par mois, reconduit chaque mois
    """
    return {
        "id": new_id(), "name": name, "color": color,
        "kind": kind if kind in ('expense', 'asset') else 'expense',
        "planned": float(planned or 0.0),
        "link": link if kind == 'asset' else None,
    }


def upsert_category(category: Dict[str, Any]) -> None:
    def change(b):
        for i, c in enumerate(b['categories']):
            if c.get('id') == category['id']:
                b['categories'][i] = category
                return
        b['categories'].append(category)
    update_budget(change)


def delete_category(category_id: str) -> int:
    """Supprime une catégorie, ses dépenses et ses réglages mensuels ; renvoie le nombre de dépenses supprimées"""
    def change(b):
        before = len(b['expenses'])
        b['categories'] = [c for c in b['categories'] if c.get('id') != category_id]
        b['expenses'] = [e for e in b['expenses'] if e.get('category_id') != category_id]
        for settings in b['months'].values():
            settings.get('plan', {}).pop(category_id, None)
            settings.get('override', {}).pop(category_id, None)
        return before - len(b['expenses'])
    return update_budget(change)


def count_category_expenses(category_id: str) -> int:
    return sum(1 for e in get_budget()['expenses'] if e.get('category_id') == category_id)


# ----------------------------------------------------------------------
# Réglages d'un mois
# ----------------------------------------------------------------------
def month_settings(budget: Dict[str, Any], key: str) -> Dict[str, Any]:
    raw = budget['months'].get(key) or {}
    return {
        'mode': raw.get('mode', 'detailed'),
        'total': raw.get('total'),
        'plan': dict(raw.get('plan') or {}),
        'override': dict(raw.get('override') or {}),
        'income_planned': raw.get('income_planned'),
    }


def set_month_setting(key: str, **changes) -> None:
    """Modifie des réglages du mois (mode, total, income_planned) ; plan/override via les fonctions dédiées"""
    def change(b):
        settings = b['months'].setdefault(key, {})
        settings.update(changes)
    update_budget(change)


def set_month_plan(key: str, category_id: str, amount: Optional[float]) -> None:
    """Montant prévu d'une catégorie pour un seul mois (None = revenir au montant par défaut)"""
    def change(b):
        plan = b['months'].setdefault(key, {}).setdefault('plan', {})
        if amount is None:
            plan.pop(category_id, None)
        else:
            plan[category_id] = float(amount)
    update_budget(change)


def set_month_override(key: str, category_id: str, amount: Optional[float]) -> None:
    """Montant réel ajusté à la main pour une catégorie liée (None = revenir à l'automatique)"""
    def change(b):
        override = b['months'].setdefault(key, {}).setdefault('override', {})
        if amount is None:
            override.pop(category_id, None)
        else:
            override[category_id] = float(amount)
    update_budget(change)


# ----------------------------------------------------------------------
# Dépenses et revenus saisis
# ----------------------------------------------------------------------
def add_expense(day: str, amount: float, category_id: str, note: Optional[str] = None) -> Dict[str, Any]:
    entry = {"id": new_id(), "date": day or today_iso(), "amount": float(amount),
             "category_id": category_id, "note": note}
    update_budget(lambda b: b['expenses'].append(entry))
    return entry


def delete_expense(expense_id: str) -> None:
    update_budget(lambda b: b.__setitem__('expenses', [e for e in b['expenses'] if e.get('id') != expense_id]))


def add_budget_income(day: str, amount: float, note: Optional[str] = None) -> Dict[str, Any]:
    entry = {"id": new_id(), "date": day or today_iso(), "amount": float(amount), "note": note}
    update_budget(lambda b: b['incomes'].append(entry))
    return entry


def delete_budget_income(income_id: str) -> None:
    update_budget(lambda b: b.__setitem__('incomes', [e for e in b['incomes'] if e.get('id') != income_id]))


def set_default_income(amount: Optional[float]) -> None:
    update_budget(lambda b: b.__setitem__('default_income', amount))
