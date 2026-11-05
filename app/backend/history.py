#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Historique du patrimoine et comparaison à un indice

- Instantanés : un par jour, enregistrés dans data/history.json (le passé exact se conserve)
- Reconstitution : avant le premier instantané, l'évolution est estimée à partir des ordres,
  des cours historiques Yahoo, de l'amortissement des prêts et des taux d'intérêt
- Comparaison : « et si chacun de vos achats / ventes d'actifs cotés avait été placé dans
  l'indice au même jour ? » (méthode des flux, comparable à un rendement annualisé)
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional, Set, Tuple

from app.backend.market_history import MarketHistory, market_history
from app.backend.networth import NetWorth, liability_state
from app.backend.portfolio import RESERVED_PAGES
from app.backend.prices import prices as price_service
from app.math.finance import (
    compute_position, is_buy, is_sell, loan_state, parse_date, parse_fees,
    savings_value, to_float, xirr,
)
from app.math.bonds import accreted_value
from app.utils import asset_kind, get_assets, metal_price_factor
from app.utils.finance_store import get_liabilities, get_snapshots, record_snapshot
from app.utils.json_utils import get_all_pages

STEP_DAYS = 7


# ----------------------------------------------------------------------
# Données nécessaires
# ----------------------------------------------------------------------
def _all_assets() -> List[Tuple[str, dict]]:
    result = []
    for page in get_all_pages():
        if page not in RESERVED_PAGES:
            result.extend((page, a) for a in get_assets(page))
    return result


def earliest_date() -> Optional[date]:
    """Date de la première opération ou de la première dette"""
    dates = []
    for _, asset in _all_assets():
        dates.extend(d for d in (parse_date(o.get('date')) for o in asset.get('order_book') or []) if d)
    for l in get_liabilities():
        d = parse_date(l.get('start_date'))
        if d:
            dates.append(d)
    return min(dates) if dates else None


def history_symbols(base: str, benchmark: Optional[str], hist: MarketHistory = market_history,
                    prices=price_service) -> Set[str]:
    """Symboles à télécharger : cours des actifs cotés, taux de change utiles et indice"""
    symbols: Set[str] = set()
    pairs: Set[Tuple[str, str]] = set()
    for _, asset in _all_assets():
        cur = asset.get('currency') or base
        if cur != base:
            pairs.add((cur, base))
        if asset_kind(asset) == 'market' and asset.get('ticker'):
            ticker = asset['ticker'].strip()
            symbols.add(ticker)
            quote_cur = (prices.quotes.get(ticker) or {}).get('currency') or hist.currency(ticker)
            if quote_cur and quote_cur != cur:
                pairs.add((quote_cur, cur))
    for l in get_liabilities():
        cur = l.get('currency') or base
        if cur != base:
            pairs.add((cur, base))
    if benchmark:
        symbols.add(benchmark)
        bench_cur = hist.currency(benchmark) or (prices.quotes.get(benchmark) or {}).get('currency')
        if bench_cur and bench_cur != base:
            pairs.add((bench_cur, base))
    symbols.update(f"{a}{b}=X" for a, b in pairs)
    return symbols


# ----------------------------------------------------------------------
# Valeur d'un actif à une date passée
# ----------------------------------------------------------------------
@dataclass
class Context:
    base: str
    hist: MarketHistory = market_history
    prices: object = price_service
    today: date = field(default_factory=date.today)

    def fx(self, from_cur: str, to_cur: str, on: date) -> Optional[float]:
        if on >= self.today:
            rate = self.prices._rate(from_cur, to_cur) if from_cur != to_cur else 1.0
            if rate is not None:
                return rate
        return self.hist.fx_at(from_cur, to_cur, on, latest_rate=self.prices._rate)


def _orders_until(asset: dict, on: date) -> List[dict]:
    return [o for o in asset.get('order_book') or [] if (parse_date(o.get('date')) or date.max) <= on]


def asset_value_at(asset: dict, on: date, ctx: Context) -> float:
    """Valeur de l'actif (dans sa devise) à la date donnée, estimée à partir des ordres"""
    kind = asset_kind(asset)
    orders = _orders_until(asset, on)
    if not orders:
        return 0.0
    closed_date = parse_date(asset.get('closed_date'))
    if asset.get('closed') and closed_date and on >= closed_date:
        return 0.0

    if kind == 'market':
        pos = compute_position(orders)
        if pos.quantity <= 0:
            return 0.0
        ticker = (asset.get('ticker') or '').strip()
        currency = asset.get('currency') or ctx.base
        price = None
        factor = metal_price_factor(asset)
        if on >= ctx.today:
            info = ctx.prices.price_for(ticker, currency)
            if info:
                return pos.quantity * info.price * factor
        if ticker:
            close = ctx.hist.close_at(ticker, on)
            if close is not None:
                quote_cur = ((ctx.prices.quotes.get(ticker) or {}).get('currency')
                             or ctx.hist.currency(ticker) or currency)
                rate = ctx.fx(quote_cur, currency, on)
                price = close * (rate if rate is not None else 1.0) * factor
        return pos.quantity * price if price is not None else pos.cost_basis

    pos = compute_position(orders, cash_mode=True)
    if kind == 'savings':
        return max(0.0, savings_value(pos.flows, to_float(asset.get('interest_rate')), on))

    # valeur estimée à la main : interpolation linéaire entre le prix de revient et la valeur estimée
    manual = asset.get('manual_value')
    if manual in (None, ''):
        if asset.get('type') == 'bond':
            return accreted_value(pos.cost_basis, to_float(asset.get('face_value')), pos.first_date,
                                  parse_date(asset.get('maturity_date')), on)
        return pos.cost_basis
    manual = to_float(manual)
    full = compute_position(asset.get('order_book') or [], cash_mode=True).cost_basis
    start = pos.first_date
    end = parse_date(asset.get('manual_value_date')) or ctx.today
    if on >= end or not start or end <= start:
        return manual if on >= end else pos.cost_basis
    fraction = (on - start).days / (end - start).days
    return pos.cost_basis + (manual - full) * fraction


def asset_debt_at(asset: dict, on: date) -> float:
    orders = _orders_until(asset, on)
    if not orders:
        return 0.0
    closed_date = parse_date(asset.get('closed_date'))
    if asset.get('closed') and closed_date and on >= closed_date:
        return 0.0
    return sum(loan_state(l, on).balance for l in asset.get('loans') or [] if isinstance(l, dict))


def networth_at(on: date, ctx: Context, assets: List[dict], liabilities: List[dict]) -> Dict[str, float]:
    total_assets = total_debt = 0.0
    for asset in assets:
        cur = asset.get('currency') or ctx.base
        rate = ctx.fx(cur, ctx.base, on)
        if rate is None:
            continue
        total_assets += asset_value_at(asset, on, ctx) * rate
        total_debt += asset_debt_at(asset, on) * rate
    for l in liabilities:
        cur = l.get('currency') or ctx.base
        rate = ctx.fx(cur, ctx.base, on)
        if rate is not None:
            total_debt += liability_state(l, on).balance * rate
    return {'assets': total_assets, 'debt': total_debt, 'net_worth': total_assets - total_debt}


def _dates(start: date, end: date, step: int = STEP_DAYS) -> List[date]:
    days = []
    d = start
    while d < end:
        days.append(d)
        d += timedelta(days=step)
    days.append(end)
    return days


# ----------------------------------------------------------------------
# Série du patrimoine (reconstituée puis instantanés réels)
# ----------------------------------------------------------------------
@dataclass
class NetWorthSeries:
    points: List[Tuple[date, float, float, float]] = field(default_factory=list)  # date, net, actifs, dettes
    real_from: Optional[date] = None     # avant cette date les points sont estimés

    @property
    def reconstructed(self) -> bool:
        return self.real_from is not None and any(p[0] < self.real_from for p in self.points)


def build_series(base: str, current: Optional[NetWorth] = None, hist: MarketHistory = market_history,
                 prices=price_service, today: Optional[date] = None) -> NetWorthSeries:
    today = today or date.today()
    ctx = Context(base, hist, prices, today)
    snapshots = [s for s in get_snapshots() if s.get('currency') == base and not s.get('partial')]
    first_snapshot = date.fromisoformat(snapshots[0]['date']) if snapshots else None
    start = earliest_date()
    series = NetWorthSeries(real_from=first_snapshot)

    if start:
        assets = [a for _, a in _all_assets()]
        liabilities = get_liabilities()
        end = (first_snapshot - timedelta(days=1)) if first_snapshot else today
        if end >= start:
            for d in _dates(start, end):
                v = networth_at(d, ctx, assets, liabilities)
                series.points.append((d, v['net_worth'], v['assets'], v['debt']))
    for s in snapshots:
        series.points.append((date.fromisoformat(s['date']), s['net_worth'], s['assets'], s['debt']))
    # point d'aujourd'hui toujours à jour
    if current is not None and not current.partial:
        series.points = [p for p in series.points if p[0] != today]
        series.points.append((today, current.net_worth, current.assets, current.debt))
    series.points.sort(key=lambda p: p[0])
    if series.real_from is None and current is not None and not current.partial:
        series.real_from = today
    return series


def take_snapshot(nw: NetWorth, today: Optional[date] = None) -> bool:
    """Enregistre l'instantané du jour"""
    today = today or date.today()
    return record_snapshot({
        'date': today.isoformat(), 'currency': nw.base,
        'net_worth': round(nw.net_worth, 2), 'assets': round(nw.assets, 2),
        'debt': round(nw.debt, 2), 'partial': nw.partial,
    })


# ----------------------------------------------------------------------
# Comparaison à un indice
# ----------------------------------------------------------------------
@dataclass
class BenchmarkResult:
    available: bool = False
    reason: str = ''
    symbol: str = ''
    points: List[Tuple[date, float, float]] = field(default_factory=list)  # date, vous, indice
    invested_net: float = 0.0
    actual_value: float = 0.0
    index_value: float = 0.0
    actual_irr: Optional[float] = None
    index_irr: Optional[float] = None
    n_flows: int = 0
    since: Optional[date] = None

    @property
    def difference(self) -> float:
        return self.actual_value - self.index_value


def compute_benchmark(base: str, symbol: str, hist: MarketHistory = market_history,
                      prices=price_service, today: Optional[date] = None) -> BenchmarkResult:
    """Actifs cotés uniquement (actions, ETF, crypto) : achats/ventes rejoués dans l'indice"""
    today = today or date.today()
    ctx = Context(base, hist, prices, today)
    result = BenchmarkResult(symbol=symbol)
    if not hist.has(symbol):
        result.reason = "Historique de l'indice indisponible (connexion ou ticker)."
        return result
    bench_cur = hist.currency(symbol) or (prices.quotes.get(symbol) or {}).get('currency') or base

    def index_price(on: date) -> Optional[float]:
        close = hist.close_at(symbol, on)
        rate = ctx.fx(bench_cur, base, on)
        return close * rate if close is not None and rate is not None else None

    market_assets = [a for _, a in _all_assets() if asset_kind(a) == 'market']
    flows: List[Tuple[date, float]] = []      # >0 = argent investi
    for asset in market_assets:
        cur = asset.get('currency') or base
        for o in asset.get('order_book') or []:
            d = parse_date(o.get('date'))
            if not d:
                continue
            qty, price = to_float(o.get('quantity')), to_float(o.get('price'))
            gross = qty * price
            fees = parse_fees(o.get('fees'), gross)
            rate = ctx.fx(cur, base, d)
            if rate is None:
                continue
            if is_buy(o.get('type')):
                flows.append((d, (gross + fees) * rate))
            elif is_sell(o.get('type')):
                flows.append((d, -(gross - fees) * rate))
    if not flows:
        result.reason = "Aucun actif coté (action, ETF, crypto) avec des ordres."
        return result
    flows.sort(key=lambda f: f[0])
    result.since = flows[0][0]
    result.n_flows = len(flows)

    # unités d'indice détenues à chaque date
    def units_at(on: date) -> float:
        units = 0.0
        for d, amount in flows:
            if d > on:
                break
            px = index_price(d)
            if px:
                units = max(0.0, units + amount / px)
        return units

    def actual_at(on: date) -> float:
        total = 0.0
        for asset in market_assets:
            rate = ctx.fx(asset.get('currency') or base, base, on)
            if rate is not None:
                total += asset_value_at(asset, on, ctx) * rate
        return total

    for d in _dates(result.since, today):
        px = index_price(d)
        if px is None:
            continue
        result.points.append((d, actual_at(d), units_at(d) * px))
    if not result.points:
        result.reason = "Pas assez d'historique pour comparer."
        return result

    result.actual_value = result.points[-1][1]
    result.index_value = result.points[-1][2]
    result.invested_net = sum(a for _, a in flows)
    irr_flows = [(d, -a) for d, a in flows]
    result.actual_irr = xirr(irr_flows + [(today, result.actual_value)])
    result.index_irr = xirr(irr_flows + [(today, result.index_value)])
    result.available = True
    return result
