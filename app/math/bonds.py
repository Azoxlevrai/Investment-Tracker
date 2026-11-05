#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calculs sur les obligations (fonctions pures)

- coupons : dates et montants à partir de l'échéance, de la fréquence et du taux
- rendement à l'échéance (YTM) : taux annualisé qui égalise le prix payé et tous les flux futurs
- valeur estimée sans cours : le prix se rapproche linéairement du nominal jusqu'à l'échéance
"""

from datetime import date, timedelta
from typing import List, Optional, Tuple

from app.math.finance import xirr
from app.math.projection import add_months


def coupon_dates(maturity: date, frequency: int, after: date, until: date) -> List[date]:
    """Dates de coupon strictement après `after` et au plus égales à `until` (calées sur l'échéance)"""
    frequency = frequency if frequency in (1, 2, 4) else 1
    step = 12 // frequency
    dates, k = [], 0
    while True:
        d = add_months(maturity, -step * k)
        if d <= after:
            break
        if d <= until:
            dates.append(d)
        k += 1
        if k > 2000:
            break
    return sorted(dates)


def bond_flows(cost: float, face: float, coupon_rate_pct: float, frequency: int,
               start: date, maturity: date) -> List[Tuple[date, float]]:
    """Flux vus par l'investisseur : achat (négatif), coupons puis remboursement du nominal"""
    coupon = face * coupon_rate_pct / 100.0 / (frequency if frequency in (1, 2, 4) else 1)
    flows = [(start, -cost)]
    flows += [(d, coupon) for d in coupon_dates(maturity, frequency, start, maturity)]
    flows.append((maturity, face))
    return flows


def bond_ytm(cost: float, face: float, coupon_rate_pct: float, frequency: int,
             start: date, maturity: date) -> Optional[float]:
    """Rendement à l'échéance annualisé (décimal), None si les données sont incohérentes"""
    if cost <= 0 or face <= 0 or maturity <= start:
        return None
    return xirr(bond_flows(cost, face, coupon_rate_pct, frequency, start, maturity))


def accreted_value(cost: float, face: float, start: Optional[date], maturity: Optional[date],
                   on: date) -> float:
    """Valeur estimée : du prix payé au nominal, linéairement entre l'achat et l'échéance"""
    if not start or not maturity or maturity <= start or face <= 0:
        return cost
    if on >= maturity:
        return face
    if on <= start:
        return cost
    fraction = (on - start).days / (maturity - start).days
    return cost + (face - cost) * fraction


def next_coupon(maturity: date, frequency: int, today: date) -> Optional[date]:
    upcoming = coupon_dates(maturity, frequency, today, maturity + timedelta(days=1))
    return upcoming[0] if upcoming else None
