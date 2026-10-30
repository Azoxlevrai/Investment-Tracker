#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Stockage des données de suivi du patrimoine (hors actifs)

- data/liabilities.json : dettes indépendantes d'un actif (crédit conso, prêt à un proche...)
- data/goals.json       : objectifs de patrimoine
- data/history.json     : instantanés quotidiens du patrimoine (le passé ne se recalcule pas
                          à l'identique : on le garde)

Seules des saisies et des instantanés sont enregistrés ; les totaux sont calculés.
"""

from typing import Any, Dict, List, Optional

from app.utils.asset_utils import new_id, today_iso
from app.utils.json_utils import read_json_file, write_json_file

LIABILITIES_FILE = 'liabilities.json'
GOALS_FILE = 'goals.json'
HISTORY_FILE = 'history.json'

LIABILITY_KINDS = {
    'amortizing': 'Amortissable (mensualités constantes)',
    'interest_only': 'In fine (intérêts seuls)',
    'manual': 'Solde libre (carte, découvert, proche…)',
}


def _read_list(filename: str) -> List[Dict[str, Any]]:
    data = read_json_file(filename)
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []


# ----------------------------------------------------------------------
# Dettes indépendantes
# ----------------------------------------------------------------------
def create_liability(
    name: str,
    currency: str,
    kind: str = 'amortizing',
    principal: Optional[float] = None,
    annual_rate: float = 0.0,
    duration_months: Optional[int] = None,
    start_date: Optional[str] = None,
    insurance_monthly: float = 0.0,
    balance: Optional[float] = None,
    notes: Optional[str] = None
) -> Dict[str, Any]:
    """
    Crée une dette indépendante d'un actif

    Args:
        kind: 'amortizing' / 'interest_only' (principal, taux, durée, date de début)
              ou 'manual' (solde libre : balance + date)
        balance: Solde dû, pour kind='manual'
    """
    return {
        "id": new_id(),
        "name": name,
        "currency": currency,
        "kind": kind if kind in LIABILITY_KINDS else 'manual',
        "principal": float(principal) if principal is not None else None,
        "annual_rate": float(annual_rate or 0.0),
        "duration_months": int(duration_months) if duration_months else None,
        "start_date": start_date or today_iso(),
        "insurance_monthly": float(insurance_monthly or 0.0),
        "balance": float(balance) if balance is not None else None,
        "notes": notes,
    }


def get_liabilities() -> List[Dict[str, Any]]:
    return _read_list(LIABILITIES_FILE)


def save_liabilities(items: List[Dict[str, Any]]) -> bool:
    return write_json_file(LIABILITIES_FILE, items)


def upsert_liability(item: Dict[str, Any]) -> bool:
    items = get_liabilities()
    for i, existing in enumerate(items):
        if existing.get('id') == item.get('id'):
            items[i] = item
            break
    else:
        items.append(item)
    return save_liabilities(items)


def delete_liability(liability_id: str) -> bool:
    items = get_liabilities()
    kept = [x for x in items if x.get('id') != liability_id]
    return save_liabilities(kept) if len(kept) < len(items) else False


# ----------------------------------------------------------------------
# Objectifs
# ----------------------------------------------------------------------
GOAL_SCOPES = {
    'global': 'Patrimoine global',
    'monthly': 'Mensuel',
    'annual': 'Annuel',
    'period': 'Sur une période',
}
GOAL_MEASURES = {
    'invest': 'Investissement réalisé',
    'savings': 'Épargne (revenus − dépenses)',
}


def create_goal(
    name: str,
    target_amount: float,
    target_date: Optional[str] = None,
    monthly_contribution: float = 0.0,
    expected_return: float = 5.0,
    notes: Optional[str] = None,
    scope: str = 'global',
    measure: str = 'invest',
    link: Optional[Dict[str, str]] = None,
    recurring: bool = False,
    start_date: Optional[str] = None,
    duration: Optional[int] = None
) -> Dict[str, Any]:
    """
    Crée un objectif.

    scope='global' : patrimoine net visé (target_amount, target_date, monthly_contribution, expected_return)
    scope='monthly' / 'annual' : target_amount par mois / par an, à partir de start_date.
        recurring=True  : l'objectif se répète ; duration = nombre de mois / d'années (None = sans fin)
        recurring=False : une seule période (le mois / l'année de start_date)
    scope='period' : target_amount au total sur `duration` mois à partir de start_date
    measure : 'invest' (achats réalisés, calculés depuis les ordres) ou 'savings' (revenus − dépenses du budget)
    link : {'page', 'asset_id'} pour ne compter qu'un actif (measure='invest'), None = tous les actifs
    """
    return {
        "id": new_id(),
        "name": name,
        "scope": scope if scope in GOAL_SCOPES else 'global',
        "target_amount": float(target_amount),
        "target_date": target_date,
        "monthly_contribution": float(monthly_contribution or 0.0),
        "expected_return": float(expected_return),
        "measure": measure if measure in GOAL_MEASURES else 'invest',
        "link": link,
        "recurring": bool(recurring),
        "start_date": start_date,
        "duration": int(duration) if duration else None,
        "notes": notes,
        "created_at": today_iso(),
    }


def get_goals() -> List[Dict[str, Any]]:
    return _read_list(GOALS_FILE)


def save_goals(items: List[Dict[str, Any]]) -> bool:
    return write_json_file(GOALS_FILE, items)


def upsert_goal(item: Dict[str, Any]) -> bool:
    items = get_goals()
    for i, existing in enumerate(items):
        if existing.get('id') == item.get('id'):
            items[i] = item
            break
    else:
        items.append(item)
    return save_goals(items)


def delete_goal(goal_id: str) -> bool:
    items = get_goals()
    kept = [x for x in items if x.get('id') != goal_id]
    return save_goals(kept) if len(kept) < len(items) else False


# ----------------------------------------------------------------------
# Historique du patrimoine (un instantané par jour)
# ----------------------------------------------------------------------
def get_snapshots() -> List[Dict[str, Any]]:
    """Instantanés triés par date : {date, currency, net_worth, assets, debt, partial}"""
    items = [x for x in _read_list(HISTORY_FILE) if x.get('date')]
    return sorted(items, key=lambda x: x['date'])


def save_snapshots(items: List[Dict[str, Any]]) -> bool:
    return write_json_file(HISTORY_FILE, sorted(items, key=lambda x: x['date']))


def record_snapshot(snapshot: Dict[str, Any]) -> bool:
    """
    Enregistre l'instantané du jour (remplace celui du même jour).
    Un instantané partiel (prix ou taux de change manquants) ne remplace pas un instantané complet.
    """
    items = get_snapshots()
    day = snapshot['date']
    for i, existing in enumerate(items):
        if existing['date'] == day:
            if snapshot.get('partial') and not existing.get('partial'):
                return False
            items[i] = snapshot
            break
    else:
        items.append(snapshot)
    return save_snapshots(items)
