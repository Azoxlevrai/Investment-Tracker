#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calculs financiers du calculateur (fonctions pures, sans interface ni accès disque)

Conventions : les taux sont des pourcentages annuels (3.5 = 3,5 %), les durées en mois ou en années,
les montants dans une devise unique. Les rendements annuels sont composés mensuellement avec le taux
mensuel équivalent.
"""

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from app.math.finance import loan_payment
from app.math.projection import monthly_rate


# ----------------------------------------------------------------------
# Crédit
# ----------------------------------------------------------------------
@dataclass
class LoanYear:
    year: int
    principal: float
    interest: float
    balance: float


@dataclass
class LoanPlan:
    payment: float
    months: int
    total_interest: float
    balances: List[float] = field(default_factory=list)      # capital restant après chaque mois (index 0 = départ)
    years: List[LoanYear] = field(default_factory=list)


def loan_plan(principal: float, annual_rate_pct: float, months: int) -> LoanPlan:
    """Tableau d'amortissement d'un prêt à mensualités constantes"""
    pmt = loan_payment(principal, annual_rate_pct, months)
    r = annual_rate_pct / 100.0 / 12.0
    balance, balances = principal, [principal]
    years: List[LoanYear] = []
    year_interest = year_principal = 0.0
    for m in range(1, months + 1):
        interest = balance * r
        repaid = min(pmt - interest, balance)
        balance = max(0.0, balance - repaid)
        balances.append(balance)
        year_interest += interest
        year_principal += repaid
        if m % 12 == 0 or m == months:
            years.append(LoanYear((m - 1) // 12 + 1, year_principal, year_interest, balance))
            year_interest = year_principal = 0.0
    return LoanPlan(pmt, months, pmt * months - principal, balances, years)


def loan_apr(net_amount: float, monthly_cost: float, months: int) -> Optional[float]:
    """
    TAEG approché (en %) : taux annuel effectif qui égalise le montant reçu net de frais et
    toutes les mensualités (assurance incluse)
    """
    if net_amount <= 0 or monthly_cost <= 0 or months <= 0:
        return None

    def gap(r: float) -> float:
        if abs(r) < 1e-12:
            return net_amount - monthly_cost * months
        return net_amount - monthly_cost * (1 - (1 + r) ** (-months)) / r

    lo, hi = 0.0, 1.0
    if gap(lo) > 0:          # les mensualités ne couvrent même pas le capital : taux négatif, non géré
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if gap(mid) < 0:     # valeur actuelle des mensualités encore trop haute : il faut un taux plus grand
            lo = mid
        else:
            hi = mid
    return ((1 + (lo + hi) / 2) ** 12 - 1) * 100.0


def borrowable_amount(max_total_payment: float, annual_rate_pct: float, months: int,
                      insurance_pct: float = 0.0) -> float:
    """Capital empruntable pour une mensualité totale maximale (assurance sur capital initial incluse)"""
    if max_total_payment <= 0 or months <= 0:
        return 0.0
    per_euro = loan_payment(1.0, annual_rate_pct, months) + insurance_pct / 100.0 / 12.0
    return max_total_payment / per_euro


def months_to_repay(balance: float, payment: float, annual_rate_pct: float) -> Optional[float]:
    """Nombre de mois (décimal) pour solder un capital avec une mensualité fixe ; None si impossible"""
    r = annual_rate_pct / 100.0 / 12.0
    if payment <= 0 or balance <= 0:
        return 0.0 if balance <= 0 else None
    if abs(r) < 1e-12:
        return balance / payment
    inside = 1 - r * balance / payment
    if inside <= 0:
        return None
    return -math.log(inside) / math.log(1 + r)


# ----------------------------------------------------------------------
# Épargne et placements
# ----------------------------------------------------------------------
@dataclass
class Growth:
    values: List[float]            # valeur à la fin de chaque mois (index 0 = départ)
    paid: List[float]              # total versé cumulé (capital initial inclus)
    final: float
    total_paid: float

    @property
    def gains(self) -> float:
        return self.final - self.total_paid


def compound_growth(initial: float, monthly: float, annual_return_pct: float, years: float,
                    annual_fee_pct: float = 0.0, contribution_growth_pct: float = 0.0,
                    at_start: bool = False) -> Growth:
    """
    Capital au fil des mois avec versements mensuels.
    Rendement net = rendement - frais annuels (en points). Les versements augmentent chaque année
    de `contribution_growth_pct`. at_start : versement en début de mois (sinon en fin de mois).
    """
    months = int(round(years * 12))
    r = monthly_rate(annual_return_pct - annual_fee_pct)
    value, paid = initial, initial
    values, paid_list = [value], [paid]
    for m in range(months):
        contribution = monthly * (1 + contribution_growth_pct / 100.0) ** (m // 12)
        value = (value + contribution) * (1 + r) if at_start else value * (1 + r) + contribution
        paid += contribution
        values.append(value)
        paid_list.append(paid)
    return Growth(values, paid_list, value, paid)


def cagr(initial: float, final: float, years: float) -> Optional[float]:
    """Rendement annuel moyen en % ; None si impossible"""
    if initial <= 0 or final <= 0 or years <= 0:
        return None
    return ((final / initial) ** (1.0 / years) - 1.0) * 100.0


def years_to_multiply(annual_rate_pct: float, factor: float = 2.0) -> Optional[float]:
    if annual_rate_pct <= -100:
        return None
    growth = math.log(1 + annual_rate_pct / 100.0)
    return math.log(factor) / growth if growth > 0 else None


def rate_to_multiply(years: float, factor: float = 2.0) -> Optional[float]:
    return (factor ** (1.0 / years) - 1.0) * 100.0 if years > 0 else None


def real_rate(nominal_pct: float, inflation_pct: float) -> float:
    """Rendement réel (équation de Fisher) en %"""
    return ((1 + nominal_pct / 100.0) / (1 + inflation_pct / 100.0) - 1.0) * 100.0


# ----------------------------------------------------------------------
# Retraits (décumulation)
# ----------------------------------------------------------------------
def decumulation(capital: float, monthly_withdrawal: float, annual_return_pct: float,
                 indexation_pct: float = 0.0, max_years: int = 100) -> Tuple[Optional[int], List[float]]:
    """
    Simule des retraits mensuels indexés chaque année. Renvoie (mois avant épuisement ou None si le
    capital dure au-delà de l'horizon, soldes mensuels).
    """
    r = monthly_rate(annual_return_pct)
    balance, balances = capital, [capital]
    for m in range(max_years * 12):
        withdrawal = monthly_withdrawal * (1 + indexation_pct / 100.0) ** (m // 12)
        balance = balance * (1 + r) - withdrawal
        if balance <= 0:
            balances.append(0.0)
            return m + 1, balances
        balances.append(balance)
    return None, balances


def sustainable_withdrawal(capital: float, annual_return_pct: float, years: float,
                           indexation_pct: float = 0.0) -> float:
    """Retrait mensuel initial qui épuise exactement le capital après `years` ans (retraits indexés)"""
    months = int(round(years * 12))
    if months <= 0 or capital <= 0:
        return 0.0
    lo, hi = 0.0, capital  # un retrait mensuel supérieur au capital est absurde
    for _ in range(100):
        mid = (lo + hi) / 2
        months_left, _ = decumulation(capital, mid, annual_return_pct, indexation_pct, int(math.ceil(years)))
        if months_left is None or months_left > months:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ----------------------------------------------------------------------
# Flux actualisés
# ----------------------------------------------------------------------
def npv(rate_pct: float, flows: List[Tuple[float, float]]) -> float:
    """Valeur actuelle nette ; flows = [(année, montant)]"""
    r = rate_pct / 100.0
    return sum(amount / (1 + r) ** t for t, amount in flows)


def irr(flows: List[Tuple[float, float]]) -> Optional[float]:
    """Taux de rendement interne en % ; None si pas de changement de signe ou pas de solution"""
    if not (any(a > 0 for _, a in flows) and any(a < 0 for _, a in flows)):
        return None
    lo, hi = -0.99, 100.0
    try:
        f_lo, f_hi = npv(lo * 100, flows), npv(hi * 100, flows)
        if f_lo * f_hi > 0:
            return None
        for _ in range(300):
            mid = (lo + hi) / 2
            f_mid = npv(mid * 100, flows)
            if f_lo * f_mid <= 0:
                hi = mid
            else:
                lo, f_lo = mid, f_mid
        return (lo + hi) / 2 * 100.0
    except (OverflowError, ZeroDivisionError):
        return None
