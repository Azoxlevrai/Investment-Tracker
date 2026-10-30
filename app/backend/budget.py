#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calcul du budget d'un mois : prévu, réel, écart

Une catégorie liée à un actif compte automatiquement les achats de cet actif dans le mois
(montant converti dans la devise de base) ; ce montant peut être ajusté à la main pour le mois.
Les revenus passifs des actifs (dividendes, intérêts, loyers) s'ajoutent aux revenus saisis.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Set, Tuple

from app.backend.portfolio import RESERVED_PAGES
from app.backend.prices import prices as price_service
from app.math.finance import is_buy, parse_date, parse_fees, to_float
from app.utils import get_assets
from app.utils.budget_store import get_budget, month_key, month_settings
from app.utils.json_utils import get_all_pages


def month_bounds(first: date) -> Tuple[date, date]:
    last = date(first.year, first.month, calendar.monthrange(first.year, first.month)[1])
    return first, last


def shift_month(first: date, delta: int) -> date:
    index = first.year * 12 + (first.month - 1) + delta
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


@dataclass
class CategoryRow:
    category: dict
    planned: float
    actual: float
    manual: float = 0.0
    auto: Optional[float] = None          # achats de l'actif lié dans le mois
    override: Optional[float] = None      # montant réel ajusté à la main
    linked_label: str = ''
    link_missing: bool = False

    @property
    def linked(self) -> bool:
        return self.category.get('kind') == 'asset'

    @property
    def remaining(self) -> float:
        return self.planned - self.actual

    @property
    def pct(self) -> Optional[float]:
        return (self.actual / self.planned * 100.0) if self.planned > 0 else None


@dataclass
class IncomeLine:
    date: date
    amount: float            # dans la devise de base
    label: str
    source: str              # 'manual' ou 'passive'
    ref: dict = field(default_factory=dict)


@dataclass
class MonthBudget:
    key: str
    first: date
    last: date
    base: str
    mode: str = 'detailed'
    total_planned: float = 0.0            # budget des dépenses (hors catégories liées à un actif)
    rows: List[CategoryRow] = field(default_factory=list)
    expenses: List[dict] = field(default_factory=list)
    incomes: List[IncomeLine] = field(default_factory=list)
    income_planned: Optional[float] = None
    missing_currencies: Set[str] = field(default_factory=set)

    @property
    def expense_rows(self) -> List[CategoryRow]:
        return [r for r in self.rows if not r.linked]

    @property
    def invest_rows(self) -> List[CategoryRow]:
        return [r for r in self.rows if r.linked]

    @property
    def expense_actual(self) -> float:
        return sum(r.actual for r in self.expense_rows)

    @property
    def invest_actual(self) -> float:
        return sum(r.actual for r in self.invest_rows)

    @property
    def invest_planned(self) -> float:
        return sum(r.planned for r in self.invest_rows)

    @property
    def income_actual(self) -> float:
        return sum(i.amount for i in self.incomes)

    @property
    def savings(self) -> float:
        """Épargne du mois = revenus − dépenses (les investissements sont de l'épargne placée)"""
        return self.income_actual - self.expense_actual

    @property
    def available(self) -> float:
        """Reste disponible après investissements"""
        return self.savings - self.invest_actual

    @property
    def savings_rate(self) -> Optional[float]:
        return (self.savings / self.income_actual * 100.0) if self.income_actual > 0 else None


def _asset_index() -> Dict[Tuple[str, str], dict]:
    index = {}
    for page in get_all_pages():
        if page in RESERVED_PAGES:
            continue
        for asset in get_assets(page):
            index[(page, asset.get('id'))] = asset
    return index


def purchases_in_window(asset: dict, start: date, end: date, base: str, prices=price_service,
                        missing: Optional[Set[str]] = None) -> float:
    """Somme des achats (frais inclus) de l'actif entre deux dates incluses, en devise de base"""
    total = 0.0
    currency = asset.get('currency') or base
    for order in asset.get('order_book') or []:
        d = parse_date(order.get('date'))
        if not d or not (start <= d <= end) or not is_buy(order.get('type')):
            continue
        gross = to_float(order.get('quantity')) * to_float(order.get('price'))
        amount = gross + parse_fees(order.get('fees'), gross)
        converted = prices.convert(amount, currency, base)
        if converted is None:
            if missing is not None:
                missing.add(currency)
            continue
        total += converted
    return total


def compute_month(first: date, base: str, prices=price_service,
                  assets: Optional[Dict[Tuple[str, str], dict]] = None) -> MonthBudget:
    first, last = month_bounds(first.replace(day=1))
    budget = get_budget()
    key = month_key(first)
    settings = month_settings(budget, key)
    assets = assets if assets is not None else _asset_index()
    mb = MonthBudget(key=key, first=first, last=last, base=base, mode=settings['mode'])

    expenses = [e for e in budget['expenses'] if first <= (parse_date(e.get('date')) or date.min) <= last]
    mb.expenses = sorted(expenses, key=lambda e: e.get('date', ''), reverse=True)

    for category in budget['categories']:
        cid = category['id']
        planned = settings['plan'].get(cid, to_float(category.get('planned')))
        manual = sum(to_float(e.get('amount')) for e in expenses if e.get('category_id') == cid)
        row = CategoryRow(category=category, planned=planned, actual=manual, manual=manual)
        if category.get('kind') == 'asset':
            link = category.get('link') or {}
            asset = assets.get((link.get('page'), link.get('asset_id')))
            if asset is None:
                row.link_missing = True
                row.linked_label = "actif introuvable"
            else:
                row.linked_label = asset.get('name', '')
                row.auto = purchases_in_window(asset, first, last, base, prices, mb.missing_currencies)
                row.override = settings['override'].get(cid)
                row.actual = row.override if row.override is not None else row.auto + manual
        mb.rows.append(row)

    mb.total_planned = (to_float(settings['total']) if settings['mode'] == 'total'
                        else sum(r.planned for r in mb.expense_rows))

    for entry in budget['incomes']:
        d = parse_date(entry.get('date'))
        if d and first <= d <= last:
            mb.incomes.append(IncomeLine(d, to_float(entry.get('amount')), entry.get('note') or "Revenu",
                                         'manual', {'entry': entry}))
    for (page, asset_id), asset in assets.items():
        for entry in asset.get('dividends') or []:
            d = parse_date(entry.get('date'))
            if not d or not (first <= d <= last):
                continue
            currency = entry.get('currency') or asset.get('currency') or base
            converted = prices.convert(to_float(entry.get('amount')), currency, base)
            if converted is None:
                mb.missing_currencies.add(currency)
                continue
            mb.incomes.append(IncomeLine(d, converted, asset.get('name', ''), 'passive',
                                         {'page': page, 'asset': asset, 'entry': entry}))
    mb.incomes.sort(key=lambda i: i.date, reverse=True)
    mb.income_planned = (settings['income_planned'] if settings['income_planned'] is not None
                         else budget.get('default_income'))
    return mb


def recent_months(current: date, count: int, base: str, prices=price_service) -> List[MonthBudget]:
    """Les `count` derniers mois (le plus ancien d'abord), pour le graphique d'évolution"""
    assets = _asset_index()
    return [compute_month(shift_month(current.replace(day=1), -k), base, prices, assets)
            for k in range(count - 1, -1, -1)]
