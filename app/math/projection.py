#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Projection d'un patrimoine : capital de départ + épargne mensuelle + rendement annuel

Fonctions pures. Hypothèse : rendement composé mensuellement (taux mensuel équivalent) et
versement en fin de mois.
"""

import math
from datetime import date
from typing import List, Optional, Tuple

MAX_MONTHS = 12 * 80  # horizon maximal de recherche : 80 ans


def monthly_rate(annual_pct: float) -> float:
    """Taux mensuel équivalent à un rendement annuel en %"""
    return (1.0 + annual_pct / 100.0) ** (1.0 / 12.0) - 1.0


def future_value(start: float, monthly: float, annual_pct: float, months: int) -> float:
    """Capital après `months` mois"""
    r = monthly_rate(annual_pct)
    if abs(r) < 1e-12:
        return start + monthly * months
    growth = (1.0 + r) ** months
    return start * growth + monthly * (growth - 1.0) / r


def months_to_target(start: float, target: float, monthly: float, annual_pct: float) -> Optional[int]:
    """Nombre de mois pour atteindre la cible (0 si déjà atteinte, None si inatteignable en 80 ans)"""
    if start >= target:
        return 0
    r = monthly_rate(annual_pct)
    if abs(r) < 1e-12:
        if monthly <= 0:
            return None
        months = math.ceil((target - start) / monthly)
        return months if months <= MAX_MONTHS else None
    # résolution fermée : target = start*g + monthly*(g-1)/r  avec g = (1+r)^n
    numerator = target * r + monthly
    denominator = start * r + monthly
    if denominator <= 0 or numerator <= 0:
        return None
    ratio = numerator / denominator
    if ratio <= 1.0:
        return None
    months = math.ceil(math.log(ratio) / math.log(1.0 + r))
    return months if 0 <= months <= MAX_MONTHS else None


def required_monthly(start: float, target: float, months: int, annual_pct: float) -> float:
    """Épargne mensuelle nécessaire pour atteindre la cible en `months` mois (0 si déjà couverte)"""
    if months <= 0:
        return max(0.0, target - start)
    r = monthly_rate(annual_pct)
    if abs(r) < 1e-12:
        return max(0.0, (target - start) / months)
    growth = (1.0 + r) ** months
    needed = (target - start * growth) * r / (growth - 1.0)
    return max(0.0, needed)


def add_months(d: date, months: int) -> date:
    index = d.year * 12 + (d.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    day = min(d.day, [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


def months_between(start: date, end: date) -> int:
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return months


def projection_curve(start: float, monthly: float, annual_pct: float, months: int,
                     today: Optional[date] = None, step: int = 1) -> List[Tuple[date, float]]:
    """Courbe (date, valeur) mois par mois pour le graphique"""
    today = today or date.today()
    return [(add_months(today, m), future_value(start, monthly, annual_pct, m))
            for m in range(0, months + 1, max(1, step))]
