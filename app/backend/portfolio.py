#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calcul des indicateurs de chaque actif à partir de ce qui est stocké

Entrées : l'asset (carnet d'ordres, dettes, paramètres) + le dernier prix connu.
Sorties : AssetMetrics (quantité, PRU, valeur, P&L latent / réalisé / total / annualisé,
dette, levier, rendement locatif...). Rien de tout cela n'est enregistré sur disque.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional

from app.math.finance import (
    LoanState, compute_position, loan_state, parse_date, savings_value,
    sorted_orders, to_float, xirr,
)
from app.math.bonds import accreted_value, bond_ytm, next_coupon
from app.utils import ASSET_TYPES, asset_kind, get_assets, metal_price_factor
from app.utils.json_utils import get_all_pages
from app.backend.prices import prices as price_service

# Un rendement annualisé n'a pas de sens sur une période trop courte
MIN_DAYS_FOR_ANNUALIZED = 60


@dataclass
class AssetMetrics:
    asset: Dict[str, Any]
    id: str = ''
    name: str = ''
    type: str = 'stock'
    type_label: str = ''
    kind: str = 'market'
    color: str = '#3b82f6'
    currency: str = ''
    ticker: Optional[str] = None
    platform: Optional[str] = None
    closed: bool = False

    # Position
    quantity: float = 0.0
    pru: float = 0.0
    cost_basis: float = 0.0          # coût de revient de ce qui est encore détenu
    total_bought: float = 0.0
    total_sold: float = 0.0
    fees_paid: float = 0.0
    first_date: Optional[date] = None
    holding_days: int = 0
    n_orders: int = 0
    oversold: bool = False
    orders: List[Dict[str, Any]] = field(default_factory=list)

    # Prix
    price: Optional[float] = None
    price_time: Optional[str] = None
    price_missing: bool = False       # actif coté sans prix connu : valeur = coût de revient
    day_change_pct: Optional[float] = None

    # Valeur et performance
    value: float = 0.0
    unrealized: float = 0.0
    unrealized_pct: Optional[float] = None
    realized: float = 0.0
    dividends: float = 0.0
    total_pnl: float = 0.0
    total_pnl_pct: Optional[float] = None
    annualized: Optional[float] = None        # en décimal
    tax_rate: Optional[float] = None
    tax_due: float = 0.0
    unrealized_after_tax: float = 0.0

    # Épargne / immobilier
    interest_rate: Optional[float] = None
    manual_value: Optional[float] = None
    manual_value_date: Optional[str] = None
    monthly_rent: float = 0.0
    monthly_charges: float = 0.0
    gross_yield: Optional[float] = None
    net_yield: Optional[float] = None
    monthly_cashflow: Optional[float] = None

    # Dettes
    loans: List[LoanState] = field(default_factory=list)
    debt: float = 0.0
    debt_monthly: float = 0.0
    interest_paid: float = 0.0
    insurance_paid: float = 0.0
    principal_total: float = 0.0
    own_funds: Optional[float] = None         # apport = coût de revient - dettes contractées
    net_value: float = 0.0                    # valeur - dette
    ltv: Optional[float] = None               # dette / valeur
    leverage: Optional[float] = None          # valeur / valeur nette
    pnl_after_debt: Optional[float] = None    # P&L - intérêts - assurance
    equity_return_pct: Optional[float] = None  # P&L après dette / apport

    # Obligations
    face_value: Optional[float] = None
    coupon_rate: Optional[float] = None
    coupon_frequency: Optional[int] = None
    maturity_date: Optional[date] = None
    bond_ytm: Optional[float] = None          # rendement à l'échéance depuis l'achat, en %
    bond_current_yield: Optional[float] = None
    bond_annual_coupon: float = 0.0
    bond_years_left: Optional[float] = None
    bond_next_coupon: Optional[date] = None

    # Métaux précieux
    unit: Optional[str] = None                # 'g' ou 'oz'

    weight: float = 0.0                       # part de la valeur de la page (même devise)


def _clean_loans(asset: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [l for l in (asset.get('loans') or []) if isinstance(l, dict)]


def compute_asset_metrics(asset: Dict[str, Any], today: Optional[date] = None,
                          prices=price_service) -> AssetMetrics:
    today = today or date.today()
    type_key = asset.get('type', 'stock')
    info = ASSET_TYPES.get(type_key, ASSET_TYPES['other'])
    kind = asset_kind(asset)
    currency = asset.get('currency') or ''
    cash_mode = kind != 'market'
    pos = compute_position(asset.get('order_book'), cash_mode=cash_mode)
    closed = bool(asset.get('closed'))
    closed_date = parse_date(asset.get('closed_date'))
    # un actif coté entièrement vendu est considéré comme soldé à la date de la dernière vente
    if kind == 'market' and pos.quantity <= 0 and pos.n_orders > 0:
        closed, closed_date = True, closed_date or pos.last_date
    on = closed_date if (closed and closed_date) else today

    m = AssetMetrics(
        asset=asset, id=str(asset.get('id') or ''), name=asset.get('name') or '',
        type=type_key, type_label=info['label'], kind=kind, color=info['color'],
        currency=currency, ticker=asset.get('ticker'), platform=asset.get('platform'),
        closed=closed, tax_rate=asset.get('tax_rate'),
    )

    # --- Position à partir du carnet d'ordres
    m.quantity, m.pru, m.cost_basis = pos.quantity, pos.pru, pos.cost_basis
    m.total_bought, m.total_sold, m.fees_paid = pos.total_bought, pos.total_sold, pos.fees
    m.first_date, m.n_orders, m.oversold = pos.first_date, pos.n_orders, pos.oversold
    m.orders = sorted_orders(asset.get('order_book'))
    m.realized = pos.realized
    if pos.first_date:
        m.holding_days = max(0, ((on if closed else today) - pos.first_date).days)

    # --- Dividendes reçus (flux positifs)
    div_flows = []
    for dv in asset.get('dividends') or []:
        amount = to_float(dv.get('amount'))
        d = parse_date(dv.get('date')) or today
        if amount > 0:
            m.dividends += amount
            div_flows.append((d, amount))

    # --- Valeur actuelle
    flows = list(pos.flows)
    if closed:
        m.value = 0.0
    elif kind == 'market':
        info_price = prices.price_for(asset.get('ticker'), currency)
        if pos.quantity <= 0:
            m.value = 0.0
        elif info_price:
            factor = metal_price_factor(asset)          # métaux : cours par once -> prix par unité (g ou oz)
            m.price, m.price_time = info_price.price * factor, info_price.timestamp
            m.value = pos.quantity * m.price
            if info_price.previous_close:
                m.day_change_pct = (info_price.price / info_price.previous_close - 1.0) * 100.0
        else:
            m.price_missing = True
            m.value = pos.cost_basis
    elif kind == 'savings':
        m.interest_rate = to_float(asset.get('interest_rate'), 0.0)
        m.value = max(0.0, savings_value(flows, m.interest_rate, today))
    else:  # manual
        manual = asset.get('manual_value')
        m.manual_value = to_float(manual) if manual not in (None, '') else None
        m.manual_value_date = asset.get('manual_value_date')
        if m.manual_value is not None:
            m.value = m.manual_value
        elif type_key == 'bond':     # sans cours saisi : le prix se rapproche du nominal jusqu'à l'échéance
            m.value = accreted_value(pos.cost_basis, to_float(asset.get('face_value')), pos.first_date,
                                     parse_date(asset.get('maturity_date')), on)
        else:
            m.value = pos.cost_basis

    # --- Performance
    value_known = not m.price_missing
    m.unrealized = (m.value - pos.cost_basis) if (value_known and not closed) else 0.0
    if cash_mode:
        # flux d'argent : P&L total = valeur + ventes + dividendes - achats ; le réalisé est le reste
        m.total_pnl = m.value + pos.total_sold + m.dividends - pos.total_bought
        m.realized = m.total_pnl - m.unrealized - m.dividends
    m.unrealized_pct = (m.unrealized / pos.cost_basis * 100.0) if pos.cost_basis > 0 and value_known else None
    if not cash_mode:
        m.total_pnl = m.unrealized + m.realized + m.dividends
    m.total_pnl_pct = (m.total_pnl / pos.total_bought * 100.0) if pos.total_bought > 0 else None

    if value_known and pos.first_date and m.holding_days >= MIN_DAYS_FOR_ANNUALIZED:
        all_flows = flows + div_flows
        if m.value > 0:
            all_flows.append((on, m.value))
        rate = xirr(all_flows)
        m.annualized = rate * 100.0 if rate is not None else None
        # un TRI absurde (mauvaise saisie) n'est pas affiché
        if m.annualized is not None and abs(m.annualized) > 10000:
            m.annualized = None

    if m.tax_rate:
        rate = to_float(m.tax_rate)
        rate = rate / 100.0 if rate > 1 else rate
        m.tax_due = max(0.0, m.unrealized) * rate
        m.unrealized_after_tax = m.unrealized - m.tax_due
    else:
        m.unrealized_after_tax = m.unrealized

    # --- Dettes
    for loan in _clean_loans(asset):
        state = loan_state(loan, on)
        if closed:                       # la vente solde la dette
            state.balance, state.active = 0.0, False
        m.loans.append(state)
        m.debt += state.balance
        m.debt_monthly += state.monthly_total
        m.interest_paid += state.interest_paid
        m.insurance_paid += state.insurance_paid
        m.principal_total += state.principal
    m.net_value = m.value - m.debt
    if m.loans:
        m.own_funds = max(0.0, pos.cost_basis - m.principal_total)
        if m.value > 0:
            m.ltv = m.debt / m.value
        if m.net_value > 0:
            m.leverage = m.value / m.net_value
        if value_known:
            m.pnl_after_debt = m.total_pnl - m.interest_paid - m.insurance_paid
            if m.own_funds and m.own_funds > 0:
                m.equity_return_pct = m.pnl_after_debt / m.own_funds * 100.0

    # --- Métaux : unité de quantité
    if type_key == 'metal':
        m.unit = asset.get('unit') or 'oz'

    # --- Obligations : rendement à l'échéance, coupon, échéance
    if type_key == 'bond':
        face = to_float(asset.get('face_value'))
        m.face_value = face or None
        m.coupon_rate = to_float(asset.get('coupon_rate'))
        m.coupon_frequency = int(asset.get('coupon_frequency') or 1)
        m.maturity_date = parse_date(asset.get('maturity_date'))
        m.bond_annual_coupon = face * m.coupon_rate / 100.0
        base_price = m.value if m.value > 0 else pos.cost_basis
        if base_price > 0:
            m.bond_current_yield = m.bond_annual_coupon / base_price * 100.0
        if m.maturity_date:
            m.bond_years_left = max(0.0, (m.maturity_date - today).days / 365.25)
            if not closed:
                m.bond_next_coupon = next_coupon(m.maturity_date, m.coupon_frequency, today)
            if pos.first_date and pos.total_bought > 0 and face > 0:
                rate = bond_ytm(pos.total_bought, face, m.coupon_rate, m.coupon_frequency,
                                pos.first_date, m.maturity_date)
                m.bond_ytm = rate * 100.0 if rate is not None else None

    # --- Immobilier : rendement et cash-flow
    if type_key == 'real_estate':
        m.monthly_rent = to_float(asset.get('monthly_rent'))
        m.monthly_charges = to_float(asset.get('monthly_charges'))
        if not closed:
            if pos.cost_basis > 0:
                m.gross_yield = m.monthly_rent * 12 / pos.cost_basis * 100.0
                m.net_yield = (m.monthly_rent - m.monthly_charges) * 12 / pos.cost_basis * 100.0
            m.monthly_cashflow = m.monthly_rent - m.monthly_charges - m.debt_monthly
    return m


def load_page_metrics(page_name: str, prices=price_service) -> List[AssetMetrics]:
    """Indicateurs de tous les actifs d'une page, avec le poids de chacun"""
    metrics = [compute_asset_metrics(a, prices=prices) for a in get_assets(page_name)]
    apply_weights(metrics)
    return metrics


def apply_weights(metrics: List[AssetMetrics]) -> None:
    """Poids = valeur de l'actif / valeur totale des actifs de même devise"""
    totals: Dict[str, float] = {}
    for m in metrics:
        totals[m.currency] = totals.get(m.currency, 0.0) + m.value
    for m in metrics:
        total = totals.get(m.currency) or 0.0
        m.weight = (m.value / total * 100.0) if total > 0 else 0.0


@dataclass
class CurrencyTotals:
    currency: str
    value: float = 0.0
    net_value: float = 0.0
    debt: float = 0.0
    cost_basis: float = 0.0
    total_bought: float = 0.0
    total_pnl: float = 0.0
    monthly_cashflow: float = 0.0
    count: int = 0

    @property
    def total_pnl_pct(self) -> Optional[float]:
        return (self.total_pnl / self.total_bought * 100.0) if self.total_bought > 0 else None


def summarize(metrics: List[AssetMetrics]) -> List[CurrencyTotals]:
    """Totaux par devise (pas de conversion), triés par valeur nette décroissante"""
    by_cur: Dict[str, CurrencyTotals] = {}
    for m in metrics:
        t = by_cur.setdefault(m.currency, CurrencyTotals(m.currency))
        t.value += m.value
        t.net_value += m.net_value
        t.debt += m.debt
        t.cost_basis += m.cost_basis
        t.total_bought += m.total_bought
        t.total_pnl += m.total_pnl
        t.monthly_cashflow += m.monthly_cashflow or 0.0
        t.count += 1
    return sorted(by_cur.values(), key=lambda t: (t.net_value, t.value), reverse=True)


RESERVED_PAGES = ('home', 'options', 'networth', 'budget', 'liabilities', 'goals', 'calculators')


def all_assets() -> List[Dict[str, Any]]:
    """Tous les actifs de tous les portefeuilles"""
    assets = []
    for page in get_all_pages():
        if page not in RESERVED_PAGES:
            assets.extend(get_assets(page))
    return assets


def collect_price_requests() -> List[tuple]:
    """Couples (ticker, devise) à actualiser : actifs cotés encore ouverts de toutes les pages"""
    requests = []
    for asset in all_assets():
        if asset_kind(asset) == 'market' and asset.get('ticker') and not asset.get('closed'):
            requests.append((asset['ticker'].strip(), asset.get('currency') or 'USD'))
    return requests
