#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Patrimoine consolidé dans une seule devise (devise de base)

Valeur nette = tous les actifs - dettes rattachées aux actifs - dettes indépendantes.
Les montants sont convertis avec les derniers taux de change connus ; une devise sans taux
est exclue du total et signalée dans `missing_currencies` (jamais de chiffre faux).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional

from app.backend.portfolio import RESERVED_PAGES, load_page_metrics
from app.backend.prices import prices as price_service
from app.math.finance import LoanState, loan_state, parse_date, to_float
from app.utils import ASSET_TYPES, get_assets
from app.utils.finance_store import get_liabilities
from app.utils.json_utils import get_all_pages

NO_PLATFORM = "Non renseignée"
PALETTE = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#ec4899',
           '#14b8a6', '#f97316', '#6366f1', '#84cc16', '#ef4444']
CONCENTRATION_ALERT = 25.0   # % du patrimoine brut dans un seul actif


@dataclass
class Slice:
    label: str
    value: float
    color: str = '#3b82f6'


@dataclass
class Holding:
    name: str
    page: str
    value: float
    color: str
    type_label: str
    weight: float = 0.0


@dataclass
class LiabilityView:
    liability: dict
    state: LoanState
    balance: float          # solde dans la devise de la dette
    balance_base: Optional[float]


@dataclass
class NetWorth:
    base: str
    assets: float = 0.0
    asset_debt: float = 0.0
    liabilities: float = 0.0
    by_class: List[Slice] = field(default_factory=list)
    by_currency: List[Slice] = field(default_factory=list)
    by_platform: List[Slice] = field(default_factory=list)
    by_portfolio: List[Slice] = field(default_factory=list)
    holdings: List[Holding] = field(default_factory=list)
    liability_views: List[LiabilityView] = field(default_factory=list)
    missing_currencies: List[str] = field(default_factory=list)
    price_missing: int = 0
    income_12m: float = 0.0
    n_assets: int = 0

    @property
    def debt(self) -> float:
        return self.asset_debt + self.liabilities

    @property
    def net_worth(self) -> float:
        return self.assets - self.debt

    @property
    def partial(self) -> bool:
        return bool(self.missing_currencies) or self.price_missing > 0


def liability_state(liability: dict, on: date) -> LoanState:
    """État d'une dette indépendante (solde libre ou prêt amortissable / in fine)"""
    if liability.get('kind') == 'manual':
        start = parse_date(liability.get('start_date')) or on
        state = LoanState(id=str(liability.get('id') or ''), label=str(liability.get('name') or ''),
                          kind='manual', annual_rate=to_float(liability.get('annual_rate')))
        state.balance = max(0.0, to_float(liability.get('balance'))) if on >= start else 0.0
        state.principal = state.balance
        state.active = state.balance > 0
        return state
    state = loan_state(liability, on)
    state.label = str(liability.get('name') or state.label)
    return state


def _group(values: Dict[str, float], colors: Optional[Dict[str, str]] = None) -> List[Slice]:
    ordered = sorted(((k, v) for k, v in values.items() if v > 0), key=lambda kv: kv[1], reverse=True)
    slices = []
    for i, (label, value) in enumerate(ordered):
        color = (colors or {}).get(label) or PALETTE[i % len(PALETTE)]
        slices.append(Slice(label, value, color))
    return slices


def compute_networth(base: str, prices=price_service, today: Optional[date] = None) -> NetWorth:
    today = today or date.today()
    nw = NetWorth(base=base)
    by_class: Dict[str, float] = {}
    by_class_color: Dict[str, str] = {}
    by_cur: Dict[str, float] = {}
    by_platform: Dict[str, float] = {}
    by_portfolio: Dict[str, float] = {}
    missing = set()
    since = today - timedelta(days=365)

    for page in get_all_pages():
        if page in RESERVED_PAGES:
            continue
        for m in load_page_metrics(page):
            nw.n_assets += 1
            if m.price_missing:
                nw.price_missing += 1
            # revenus des 12 derniers mois
            for entry in m.asset.get('dividends') or []:
                d = parse_date(entry.get('date'))
                amount = to_float(entry.get('amount'))
                if d and since < d <= today and amount > 0:
                    converted = prices.convert(amount, entry.get('currency') or m.currency, base)
                    if converted is not None:
                        nw.income_12m += converted
            value = prices.convert(m.value, m.currency, base)
            debt = prices.convert(m.debt, m.currency, base)
            if value is None or debt is None:
                missing.add(m.currency)
                continue
            nw.assets += value
            nw.asset_debt += debt
            if value <= 0:
                continue
            label = ASSET_TYPES[m.type]['short']
            by_class[label] = by_class.get(label, 0.0) + value
            by_class_color[label] = m.color
            by_cur[m.currency] = by_cur.get(m.currency, 0.0) + value
            by_platform[m.platform or NO_PLATFORM] = by_platform.get(m.platform or NO_PLATFORM, 0.0) + value
            by_portfolio[page] = by_portfolio.get(page, 0.0) + value
            nw.holdings.append(Holding(m.name, page, value, m.color, ASSET_TYPES[m.type]['label']))

    for liability in get_liabilities():
        state = liability_state(liability, today)
        cur = liability.get('currency') or base
        converted = prices.convert(state.balance, cur, base)
        nw.liability_views.append(LiabilityView(liability, state, state.balance, converted))
        if converted is None:
            missing.add(cur)
        else:
            nw.liabilities += converted

    for h in nw.holdings:
        h.weight = h.value / nw.assets * 100.0 if nw.assets > 0 else 0.0
    nw.holdings.sort(key=lambda h: h.value, reverse=True)
    nw.by_class = _group(by_class, by_class_color)
    nw.by_currency = _group(by_cur)
    nw.by_platform = _group(by_platform)
    nw.by_portfolio = _group(by_portfolio)
    nw.missing_currencies = sorted(missing)
    return nw


def all_currencies() -> List[str]:
    """Devises utilisées par les actifs et les dettes (pour demander les taux de change)"""
    currencies = set()
    for page in get_all_pages():
        if page in RESERVED_PAGES:
            continue
        for a in get_assets(page):
            if a.get('currency'):
                currencies.add(a['currency'])
    for l in get_liabilities():
        if l.get('currency'):
            currencies.add(l['currency'])
    return sorted(currencies)
