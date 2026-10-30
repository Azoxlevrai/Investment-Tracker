#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calculs financiers (fonctions pures, sans interface ni accès disque)

Ce module contient :
- compute_position : quantité, PRU, coût de revient et plus-value réalisée à partir du carnet d'ordres
- xirr : taux de rendement annualisé (TRI) à partir de flux datés
- loan_state : capital restant dû, mensualité, intérêts payés d'un prêt
- savings_value : valeur d'un livret avec intérêts composés

Tout ce qui est calculable est calculé ici à partir des ordres : rien n'est stocké.
"""

import math
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

EPS = 1e-9

BUY_TYPES = ('buy', 'achat', 'b', 'versement', 'deposit')
SELL_TYPES = ('sell', 'vente', 's', 'retrait', 'withdraw')


# ----------------------------------------------------------------------
# Conversions
# ----------------------------------------------------------------------
def to_float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def parse_date(value: Any) -> Optional[date]:
    """Accepte date, datetime ou texte ISO ('2025-03-02' ou '2025-03-02T10:00:00')"""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            return datetime.fromisoformat(text).date()
        except ValueError:
            pass
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None
    return None


def parse_fees(fees: Any, amount: float = 0.0) -> float:
    """Frais en montant (12.5), en texte ('$5', '5 €') ou en pourcentage ('0.1%')"""
    if fees is None or fees == '':
        return 0.0
    if isinstance(fees, (int, float)):
        return max(0.0, to_float(fees))
    text = str(fees).strip().replace(',', '.')
    is_percent = '%' in text
    cleaned = ''.join(ch for ch in text if ch.isdigit() or ch in '.-')
    value = to_float(cleaned)
    if is_percent:
        value = amount * value / 100.0
    return max(0.0, value)


def years_between(start: date, end: date) -> float:
    return (end - start).days / 365.25


# ----------------------------------------------------------------------
# Position (carnet d'ordres)
# ----------------------------------------------------------------------
@dataclass
class Position:
    quantity: float = 0.0          # quantité encore détenue
    cost_basis: float = 0.0        # coût de revient (frais inclus) de la quantité détenue
    pru: float = 0.0               # prix de revient unitaire moyen pondéré
    total_bought: float = 0.0      # somme de tous les achats (frais inclus)
    total_sold: float = 0.0        # somme nette de tous les produits de vente
    realized: float = 0.0          # plus-value réalisée sur les ventes
    fees: float = 0.0              # frais totaux payés
    first_date: Optional[date] = None
    last_date: Optional[date] = None
    n_orders: int = 0
    oversold: bool = False         # vente supérieure à la quantité détenue (données incohérentes)
    flows: List[Tuple[date, float]] = field(default_factory=list)  # achats < 0, ventes > 0


def is_buy(order_type: Any) -> bool:
    return str(order_type or '').lower() in BUY_TYPES


def is_sell(order_type: Any) -> bool:
    return str(order_type or '').lower() in SELL_TYPES


def sorted_orders(orders: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ordres triés par date d'exécution puis par date de saisie"""
    indexed = list(enumerate(orders or []))

    def key(item):
        idx, order = item
        d = parse_date(order.get('date')) or parse_date(order.get('created_at')) or date.max
        return (d, str(order.get('created_at') or ''), idx)

    return [order for _, order in sorted(indexed, key=key)]


def compute_position(orders: Iterable[Dict[str, Any]], cash_mode: bool = False) -> Position:
    """
    Rejoue le carnet d'ordres.

    Mode titres (par défaut), méthode du PRU moyen pondéré :
    - un achat augmente la quantité et le coût de revient (frais inclus)
    - une vente retire la quantité au PRU courant et réalise la différence

    Mode flux d'argent (cash_mode, pour l'épargne, l'immobilier, les autres actifs) :
    les ordres sont des montants (quantité = montant, prix = 1). Une vente ou un retrait
    peut dépasser le montant investi (intérêts, plus-value) : il n'y a ni PRU ni plafonnement.
    Le coût de revient est le capital net encore investi (achats - ventes, jamais négatif)
    et la plus-value réalisée n'est pas calculée ici (voir portfolio.py).
    """
    pos = Position()
    today = date.today()

    for order in sorted_orders(orders):
        d = parse_date(order.get('date')) or parse_date(order.get('created_at')) or today
        qty = max(0.0, to_float(order.get('quantity')))
        price = to_float(order.get('price'))
        gross = qty * price
        fees = parse_fees(order.get('fees'), gross)
        pos.n_orders += 1
        pos.first_date = pos.first_date or d
        pos.last_date = d

        if is_buy(order.get('type')):
            cost = gross + fees
            pos.quantity += qty
            pos.cost_basis += cost
            pos.total_bought += cost
            pos.fees += fees
            pos.flows.append((d, -cost))

        elif is_sell(order.get('type')) and cash_mode:
            proceeds = gross - fees
            pos.total_sold += proceeds
            pos.fees += fees
            pos.quantity = max(0.0, pos.quantity - qty)
            pos.cost_basis = max(0.0, pos.total_bought - pos.total_sold)
            pos.flows.append((d, proceeds))

        elif is_sell(order.get('type')):
            if pos.quantity <= EPS or qty <= EPS:
                pos.oversold = pos.oversold or qty > EPS
                continue
            sold_qty = min(qty, pos.quantity)
            if qty > pos.quantity + EPS:
                pos.oversold = True
            ratio = sold_qty / qty
            proceeds = sold_qty * price - fees * ratio
            avg = pos.cost_basis / pos.quantity
            basis_removed = avg * sold_qty
            pos.realized += proceeds - basis_removed
            pos.quantity -= sold_qty
            pos.cost_basis -= basis_removed
            pos.total_sold += proceeds
            pos.fees += fees * ratio
            pos.flows.append((d, proceeds))

    if pos.quantity <= EPS and not cash_mode:
        pos.quantity = 0.0
        pos.cost_basis = 0.0
    pos.pru = pos.cost_basis / pos.quantity if (pos.quantity > EPS and not cash_mode) else 0.0
    return pos


# ----------------------------------------------------------------------
# Rendement annualisé (TRI / XIRR)
# ----------------------------------------------------------------------
def xirr(flows: Iterable[Tuple[date, float]]) -> Optional[float]:
    """
    Taux de rendement annualisé (en décimal, 0.08 = 8 %) qui annule la valeur actuelle
    nette des flux datés. Renvoie None si le calcul n'a pas de sens.
    """
    items = [(d, a) for d, a in flows if abs(a) > EPS]
    if len(items) < 2:
        return None
    if not (any(a > 0 for _, a in items) and any(a < 0 for _, a in items)):
        return None

    d0 = min(d for d, _ in items)
    times = [((d - d0).days / 365.0, a) for d, a in items]

    def npv(rate: float) -> float:
        return sum(a / (1.0 + rate) ** t for t, a in times)

    lo, hi = -0.99, 10000.0
    try:
        f_lo, f_hi = npv(lo), npv(hi)
        if f_lo * f_hi > 0:
            return None
        for _ in range(300):
            mid = (lo + hi) / 2.0
            f_mid = npv(mid)
            if abs(f_mid) < 1e-9:
                return mid
            if f_lo * f_mid < 0:
                hi, f_hi = mid, f_mid
            else:
                lo, f_lo = mid, f_mid
        return (lo + hi) / 2.0
    except (OverflowError, ZeroDivisionError):
        return None


# ----------------------------------------------------------------------
# Épargne (livrets, fonds euros) : intérêts composés
# ----------------------------------------------------------------------
def savings_value(flows: Iterable[Tuple[date, float]], annual_rate_pct: float, on: date) -> float:
    """
    Valeur estimée à la date `on` : chaque versement (flux < 0) produit des intérêts composés
    au taux annuel donné, chaque retrait (flux > 0) retire le capital correspondant.
    """
    rate = max(-0.99, annual_rate_pct / 100.0)
    total = 0.0
    for d, amount in flows:
        if d > on:
            continue
        total += -amount * (1.0 + rate) ** years_between(d, on)
    return total


# ----------------------------------------------------------------------
# Prêts (immobilier, levier, marge)
# ----------------------------------------------------------------------
LOAN_AMORTIZING = 'amortizing'      # mensualités constantes (capital + intérêts)
LOAN_INTEREST_ONLY = 'interest_only'  # intérêts seuls, capital remboursé à l'échéance (in fine / marge)


@dataclass
class LoanState:
    id: str = ''
    label: str = ''
    kind: str = LOAN_AMORTIZING
    principal: float = 0.0
    annual_rate: float = 0.0
    balance: float = 0.0               # capital restant dû
    payment: float = 0.0               # mensualité hors assurance
    insurance: float = 0.0             # assurance mensuelle
    interest_paid: float = 0.0
    insurance_paid: float = 0.0
    principal_repaid: float = 0.0
    months_elapsed: int = 0
    months_remaining: Optional[int] = None
    duration_months: Optional[int] = None
    start_date: Optional[date] = None
    active: bool = True

    @property
    def monthly_total(self) -> float:
        return (self.payment + self.insurance) if self.active else 0.0


def months_elapsed(start: date, on: date) -> int:
    """Nombre de mensualités complètes écoulées entre deux dates"""
    if on < start:
        return 0
    months = (on.year - start.year) * 12 + (on.month - start.month)
    if on.day < start.day:
        months -= 1
    return max(0, months)


def loan_payment(principal: float, annual_rate_pct: float, months: int) -> float:
    """Mensualité d'un prêt amortissable (hors assurance)"""
    if months <= 0:
        return 0.0
    r = annual_rate_pct / 100.0 / 12.0
    if abs(r) < 1e-12:
        return principal / months
    return principal * r / (1.0 - (1.0 + r) ** (-months))


def loan_state(loan: Dict[str, Any], on: date) -> LoanState:
    """État d'un prêt à une date donnée (capital restant, mensualité, coût payé)"""
    principal = max(0.0, to_float(loan.get('principal')))
    rate = to_float(loan.get('annual_rate'))
    insurance = max(0.0, to_float(loan.get('insurance_monthly')))
    duration = loan.get('duration_months')
    duration = int(duration) if to_float(duration) > 0 else None
    start = parse_date(loan.get('start_date')) or on
    kind = loan.get('kind') or LOAN_AMORTIZING
    r = rate / 100.0 / 12.0

    state = LoanState(
        id=str(loan.get('id') or ''), label=str(loan.get('label') or ''), kind=kind,
        principal=principal, annual_rate=rate, insurance=insurance,
        duration_months=duration, start_date=start,
    )

    if on < start:  # prêt pas encore débloqué
        state.active = False
        return state

    elapsed = months_elapsed(start, on)

    if kind == LOAN_AMORTIZING and duration:
        k = min(elapsed, duration)
        pmt = loan_payment(principal, rate, duration)
        if abs(r) < 1e-12:
            balance = principal - pmt * k
        else:
            balance = principal * (1 + r) ** k - pmt * ((1 + r) ** k - 1) / r
        balance = max(0.0, balance)
        if k >= duration:
            balance = 0.0
        state.payment = pmt
        state.balance = balance
        state.months_elapsed = k
        state.months_remaining = max(0, duration - k)
        state.principal_repaid = principal - balance
        state.interest_paid = max(0.0, pmt * k - state.principal_repaid)
        state.insurance_paid = insurance * k
        state.active = k < duration
    else:
        # intérêts seuls : le capital reste dû jusqu'à l'échéance (ou indéfiniment)
        k = min(elapsed, duration) if duration else elapsed
        state.payment = principal * r
        state.months_elapsed = k
        state.interest_paid = principal * r * k
        state.insurance_paid = insurance * k
        if duration and elapsed >= duration:
            state.balance = 0.0
            state.principal_repaid = principal
            state.months_remaining = 0
            state.active = False
        else:
            state.balance = principal
            state.months_remaining = (duration - elapsed) if duration else None
    return state
