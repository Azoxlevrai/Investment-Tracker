#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Suivi des objectifs mensuels, annuels et sur une période

Chaque objectif est découpé en périodes (mois, années, ou une seule période). Pour chacune on
calcule le réalisé : achats d'actifs (measure='invest') ou épargne du budget (measure='savings').
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from app.backend.budget import _asset_index, compute_month, purchases_in_window, shift_month
from app.backend.prices import prices as price_service
from app.math.finance import parse_date, to_float
from app.math.projection import add_months

MAX_WINDOWS = 600


@dataclass
class WindowResult:
    label: str
    start: date
    end: date                    # incluse
    target: float
    actual: float = 0.0
    state: str = 'future'        # done, missed, current, future

    @property
    def pct(self) -> float:
        return (self.actual / self.target * 100.0) if self.target > 0 else 0.0


@dataclass
class GoalProgress:
    goal: dict
    windows: List[WindowResult] = field(default_factory=list)
    open_ended: bool = False                  # récurrent sans fin : seules les périodes passées / en cours existent
    current: Optional[WindowResult] = None
    total_target: Optional[float] = None      # None si sans fin
    total_actual: float = 0.0
    target_to_date: float = 0.0               # objectif cumulé des périodes terminées + part écoulée de la courante
    finished: bool = False
    not_started: bool = False
    missing_currencies: set = field(default_factory=set)

    @property
    def actual_to_date(self) -> float:
        return sum(w.actual for w in self.windows if w.state != 'future')

    @property
    def remaining_total(self) -> Optional[float]:
        return max(0.0, self.total_target - self.total_actual) if self.total_target is not None else None

    @property
    def on_track(self) -> bool:
        return self.actual_to_date + 1e-9 >= self.target_to_date

    @property
    def periods_left(self) -> int:
        return sum(1 for w in self.windows if w.state in ('current', 'future'))


MONTHS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre',
          'octobre', 'novembre', 'décembre']


def _label(scope: str, start: date, end: date) -> str:
    if scope == 'monthly':
        return f"{MONTHS[start.month - 1].capitalize()} {start.year}"
    if scope == 'annual':
        return f"{start.strftime('%m/%Y')} → {end.strftime('%m/%Y')}"
    return f"{start.strftime('%d/%m/%Y')} → {end.strftime('%d/%m/%Y')}"


def goal_windows(goal: dict, today: date) -> Tuple[List[WindowResult], bool]:
    """Liste des périodes d'un objectif et indicateur « sans fin »"""
    scope = goal.get('scope', 'global')
    target = to_float(goal.get('target_amount'))
    start = parse_date(goal.get('start_date')) or today.replace(day=1)
    recurring = bool(goal.get('recurring'))
    duration = int(goal.get('duration') or 0)
    windows: List[WindowResult] = []

    def add(s: date, e: date):
        windows.append(WindowResult(_label(scope, s, e), s, e, target))

    if scope == 'period':
        months = max(1, duration or 12)
        add(start, add_months(start, months) - timedelta(days=1))
        return windows, False

    step = 1 if scope == 'monthly' else 12
    first = start.replace(day=1) if scope == 'monthly' else start
    count = (duration or None) if recurring else 1
    index = 0
    while index < MAX_WINDOWS:
        if count is not None and index >= count:
            break
        s = add_months(first, step * index)
        e = add_months(first, step * (index + 1)) - timedelta(days=1)
        if count is None and s > today:      # récurrent sans fin : on s'arrête à la période en cours
            break
        add(s, e)
        index += 1
    return windows, recurring and not duration


def _measure(goal: dict, window: WindowResult, base: str, assets, prices, missing: set,
             cache: Dict[date, float], today: date) -> float:
    if window.start > today:
        return 0.0
    end = min(window.end, today)
    if goal.get('measure') == 'savings':
        total, month = 0.0, window.start.replace(day=1)
        while month <= end:
            if month not in cache:
                cache[month] = compute_month(month, base, prices, assets).savings
            total += cache[month]
            month = shift_month(month, 1)
        return total
    link = goal.get('link')
    if link:
        asset = assets.get((link.get('page'), link.get('asset_id')))
        return purchases_in_window(asset, window.start, end, base, prices, missing) if asset else 0.0
    return sum(purchases_in_window(a, window.start, end, base, prices, missing) for a in assets.values())


def track_goal(goal: dict, base: str, prices=price_service, today: Optional[date] = None,
               assets=None, savings_cache: Optional[Dict[date, float]] = None) -> GoalProgress:
    today = today or date.today()
    assets = assets if assets is not None else _asset_index()
    cache = savings_cache if savings_cache is not None else {}
    progress = GoalProgress(goal=goal)
    progress.windows, progress.open_ended = goal_windows(goal, today)

    for w in progress.windows:
        w.actual = _measure(goal, w, base, assets, prices, progress.missing_currencies, cache, today)
        if w.end < today:
            w.state = 'done' if w.actual + 1e-9 >= w.target else 'missed'
        elif w.start <= today:
            w.state = 'current'
        else:
            w.state = 'future'
    progress.current = next((w for w in progress.windows if w.state == 'current'), None)
    progress.not_started = bool(progress.windows) and progress.windows[0].start > today
    progress.finished = bool(progress.windows) and progress.windows[-1].end < today and not progress.open_ended
    progress.total_actual = sum(w.actual for w in progress.windows)
    if not progress.open_ended:
        progress.total_target = sum(w.target for w in progress.windows)

    # objectif attendu à ce jour : périodes terminées + part écoulée de la période en cours
    expected = 0.0
    for w in progress.windows:
        if w.state in ('done', 'missed'):
            expected += w.target
        elif w.state == 'current':
            days = (w.end - w.start).days + 1
            elapsed = (today - w.start).days + 1
            expected += w.target * elapsed / days
    progress.target_to_date = expected
    return progress
