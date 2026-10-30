#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Objectifs - objectifs de patrimoine net, projection et épargne nécessaire
"""

import tkinter as tk
from datetime import date, timedelta
from typing import Optional

from app.Ui.asset_dialogs import fmt_date
from app.Ui.base_page import BasePage
from app.Ui.charts import BarChart, LineChart
from app.Ui.finance_dialogs import GoalDialog
from app.Ui.theme import theme
from app.Ui.widgets import Badge, Button, Card, ScrollFrame, confirm, lbl, toast
from app.backend.budget import _asset_index
from app.backend.goal_tracking import GoalProgress, track_goal
from app.backend.history import build_series
from app.backend.networth import compute_networth
from app.math.finance import parse_date
from app.math.projection import (
    add_months, future_value, months_between, months_to_target, projection_curve, required_monthly,
)
from app.utils import GOAL_MEASURES, delete_goal, get_goals

SCENARIO_SPREAD = 2.0   # points de rendement en plus / en moins


def format_months(months: Optional[int]) -> str:
    if months is None:
        return "plus de 80 ans"
    if months <= 0:
        return "atteint"
    years, rest = divmod(months, 12)
    parts = []
    if years:
        parts.append(f"{years} an{'s' if years > 1 else ''}")
    if rest:
        parts.append(f"{rest} mois")
    return " ".join(parts)


class GoalsPage(BasePage):
    def __init__(self, parent_frame: tk.Frame, page_manager=None):
        self.page_manager = page_manager
        super().__init__(parent_frame)
        self.build()

    def on_show(self):
        self.rebuild()

    def build(self):
        bg = theme.c('bg')
        base = theme.s['default_currency']
        self.scroll = ScrollFrame(self.frame, max_width=1300)
        self.scroll.pack(fill=tk.BOTH, expand=True)
        page = tk.Frame(self.scroll.inner, bg=bg)
        page.pack(fill=tk.X, padx=theme.pad(36), pady=theme.pad(28))

        head = tk.Frame(page, bg=bg)
        head.pack(fill=tk.X)
        left = tk.Frame(head, bg=bg)
        left.pack(side=tk.LEFT)
        lbl(left, "Objectifs", 28, 'bold').pack(anchor='w')
        lbl(left, f"Patrimoine, investissement et épargne, en {base}", 12, color='text_muted').pack(anchor='w')
        Button(head, "＋  Nouvel objectif", lambda: GoalDialog(self.frame, self.rebuild),
               variant='primary', size='lg').pack(side=tk.RIGHT)

        nw = compute_networth(base)
        goals = get_goals()
        global_goals = [g for g in goals if g.get('scope', 'global') == 'global']
        tracked = [g for g in goals if g.get('scope', 'global') != 'global']
        if not goals:
            empty = Card(page, padding=40)
            empty.pack(fill=tk.X, pady=(theme.pad(20), 0))
            lbl(empty.body, "Aucun objectif pour l'instant", 16, 'bold', anchor='center').pack(fill=tk.X)
            lbl(empty.body, "Trois types : un patrimoine global à atteindre, un montant à investir ou épargner "
                            "chaque mois / chaque année (récurrent ou non), ou un total sur une période "
                            "(ex. 50 000 € en 12 mois).", 11, color='text_muted',
                anchor='center', wraplength=640).pack(pady=(8, 16))
            Button(empty.body, "＋  Créer un objectif", lambda: GoalDialog(self.frame, self.rebuild),
                   variant='primary', size='lg').pack()
            return

        if tracked:
            lbl(page, "Objectifs d'investissement et d'épargne", 16, 'bold').pack(
                anchor='w', pady=(theme.pad(22), 0))
            assets = _asset_index()
            savings_cache = {}
            for goal in tracked:
                progress = track_goal(goal, base, assets=assets, savings_cache=savings_cache)
                self._tracked_card(page, progress, base)
        if global_goals:
            lbl(page, "Objectifs de patrimoine global", 16, 'bold').pack(anchor='w', pady=(theme.pad(26), 0))
            if nw.partial:
                lbl(page, "Certaines valeurs sont incomplètes (prix ou taux de change manquants) : "
                          "le patrimoine de départ est sous-estimé.", 11, color='warning').pack(
                    anchor='w', pady=(theme.pad(6), 0))
            series = build_series(base, nw)
            for goal in global_goals:
                self._goal_card(page, goal, nw.net_worth, series, base)

    # ------------------------------------------------------------------
    # Objectifs mensuels, annuels, sur une période
    # ------------------------------------------------------------------
    def _tracked_card(self, parent, p: GoalProgress, base: str):
        goal = p.goal
        scope = goal.get('scope')
        target = float(goal.get('target_amount') or 0)
        card = Card(parent, padding=22)
        card.pack(fill=tk.X, pady=(theme.pad(14), 0))
        body, surface = card.body, card.card_bg

        per = {'monthly': "par mois", 'annual': "par an", 'period': "au total"}[scope]
        measure = GOAL_MEASURES.get(goal.get('measure'), '')
        if goal.get('measure') == 'invest':
            link = goal.get('link')
            where = "tous les actifs"
            if link:
                asset = _asset_index().get((link.get('page'), link.get('asset_id')))
                where = asset.get('name', 'actif supprimé') if asset else "actif supprimé"
            measure = f"{measure} · {where}"
        first, last = p.windows[0].start, p.windows[-1].end
        if scope == 'period':
            span = f"du {fmt_date(first)} au {fmt_date(last)}"
        elif goal.get('recurring'):
            unit = 'mois' if scope == 'monthly' else 'ans'
            span = (f"{goal.get('duration')} {unit} depuis le {fmt_date(first)}" if goal.get('duration')
                    else f"récurrent depuis le {fmt_date(first)}, sans fin")
        else:
            span = f"une seule période ({p.windows[0].label})"

        top = tk.Frame(body, bg=surface)
        top.pack(fill=tk.X)
        titles = tk.Frame(top, bg=surface)
        titles.pack(side=tk.LEFT)
        line = tk.Frame(titles, bg=surface)
        line.pack(anchor='w')
        lbl(line, goal.get('name', ''), 17, 'bold').pack(side=tk.LEFT)
        if p.not_started:
            Badge(line, f"commence le {fmt_date(first)}", 'warning').pack(side=tk.LEFT, padx=10)
        elif p.finished:
            ok = p.total_actual + 1e-9 >= (p.total_target or 0)
            Badge(line, "terminé · atteint" if ok else "terminé · non atteint",
                  'success' if ok else 'danger').pack(side=tk.LEFT, padx=10)
        elif p.on_track:
            Badge(line, "dans le rythme", 'success').pack(side=tk.LEFT, padx=10)
        else:
            Badge(line, "en retard", 'danger').pack(side=tk.LEFT, padx=10)
        lbl(titles, f"{theme.money(target, base)} {per}  ·  {measure}  ·  {span}", 11,
            color='text_muted').pack(anchor='w', pady=(2, 0))
        actions = tk.Frame(top, bg=surface)
        actions.pack(side=tk.RIGHT)
        Button(actions, "✎", lambda: GoalDialog(self.frame, self.rebuild, goal), variant='secondary',
               size='sm').pack(side=tk.LEFT, padx=(0, 6))
        Button(actions, "✕", lambda: self._delete(goal), variant='danger_ghost', size='sm').pack(side=tk.LEFT)

        # --- période en cours
        w = p.current or (p.windows[-1] if p.finished else p.windows[0])
        pct = min(w.pct, 100.0)
        row = tk.Frame(body, bg=surface)
        row.pack(fill=tk.X, pady=(14, 4))
        title = {'monthly': "Ce mois-ci", 'annual': "Cette année", 'period': "Sur la période"}[scope]
        if p.finished:
            title = "Dernière période"
        if p.not_started:
            title = "Première période"
        lbl(row, f"{title} ({w.label}) : {theme.money(w.actual, base)} sur {theme.money(w.target, base)}",
            12, 'bold').pack(side=tk.LEFT)
        lbl(row, theme.pct(w.pct, 0, signed=False), 12, 'bold',
            'success' if w.actual >= w.target else 'accent_text', anchor='e').pack(side=tk.RIGHT)
        bar = tk.Canvas(body, height=10, bg=surface, highlightthickness=0, bd=0)
        bar.pack(fill=tk.X)

        def draw(event=None, c=bar, v=pct, done=w.actual >= w.target):
            c.delete('all')
            width = c.winfo_width()
            c.create_rectangle(0, 0, width, 10, fill=theme.c('surface_alt'), outline='')
            if v > 0:
                c.create_rectangle(0, 0, max(4, width * v / 100), 10,
                                   fill=theme.c('success' if done else 'accent'), outline='')

        bar.bind('<Configure>', draw)

        # --- indicateurs
        tiles = tk.Frame(body, bg=surface)
        tiles.pack(fill=tk.X, pady=(16, 6))
        for i in range(4):
            tiles.grid_columnconfigure(i, weight=1, uniform='tg')

        def tile(col, label, value, sub='', color='text', sub_color='text_muted'):
            cell = tk.Frame(tiles, bg=surface)
            cell.grid(row=0, column=col, sticky='nw', padx=(0, 12))
            lbl(cell, label.upper(), 9, 'bold', 'text_muted').pack(anchor='w')
            lbl(cell, value, 15, 'bold', color).pack(anchor='w', pady=(2, 0))
            if sub:
                lbl(cell, sub, 10, color=sub_color, wraplength=250, justify='left').pack(anchor='w')

        gap = p.actual_to_date - p.target_to_date
        tile(0, "Cumul réalisé", theme.money(p.actual_to_date, base),
             f"attendu à ce jour : {theme.money(p.target_to_date, base)}")
        tile(1, "Avance / retard", theme.money_signed(gap, base),
             "en avance sur le rythme" if gap >= 0 else "à rattraper", theme.pnl_color(gap), theme.pnl_color(gap))
        if p.total_target is not None:
            remaining = p.remaining_total or 0.0
            tile(2, "Total visé", theme.money(p.total_target, base),
                 f"reste {theme.money(remaining, base)}" if remaining > 0 else "objectif total atteint")
            left = p.periods_left
            unit = {'monthly': 'mois', 'annual': 'an', 'period': 'période'}[scope]
            if remaining > 0 and left > 0 and scope != 'period':
                tile(3, "Rythme nécessaire", f"{theme.money(remaining / left, base)} / {unit}",
                     f"sur {left} {unit}{'s' if left > 1 and unit != 'mois' else ''} restant(s)")
            elif remaining > 0 and scope == 'period':
                days = max(1, (last - date.today()).days)
                tile(3, "Rythme nécessaire", f"{theme.money(remaining / max(days / 30.4375, 0.1), base)} / mois",
                     f"{days} jour(s) restant(s)")
            else:
                tile(3, "Rythme nécessaire", '—', "rien à rattraper")
        else:
            tile(2, "Total visé", "sans fin", "objectif récurrent")
            done = sum(1 for x in p.windows if x.state == 'done')
            tile(3, "Périodes réussies", f"{done} / {sum(1 for x in p.windows if x.state != 'future')}",
                 "objectif atteint sur la période")

        # --- une barre par période
        if scope != 'period' and len(p.windows) > 1:
            shown = p.windows if len(p.windows) <= 24 else p.windows[-24:]
            colors = {'done': theme.c('success'), 'missed': theme.c('danger'),
                      'current': theme.c('accent'), 'future': theme.c('border')}
            short = ['janv', 'févr', 'mars', 'avr', 'mai', 'juin', 'juil', 'août', 'sept', 'oct', 'nov', 'déc']
            items = [((short[x.start.month - 1] if scope == 'monthly' else str(x.start.year)),
                      x.actual, colors[x.state]) for x in shown]
            chart = BarChart(body, height=170)
            chart.pack(fill=tk.X, pady=(10, 0))
            chart.set_data(items, target=target)
        if p.missing_currencies:
            lbl(body, "Taux de change manquant pour " + ", ".join(sorted(p.missing_currencies)) +
                " : certains achats ne sont pas comptés.", 10, color='warning').pack(anchor='w', pady=(8, 0))

    def _goal_card(self, parent, goal: dict, current: float, series, base: str):
        today = date.today()
        target = float(goal.get('target_amount') or 0)
        monthly = float(goal.get('monthly_contribution') or 0)
        rate = float(goal.get('expected_return') or 0)
        target_date = parse_date(goal.get('target_date'))

        card = Card(parent, padding=22)
        card.pack(fill=tk.X, pady=(theme.pad(18), 0))
        body, surface = card.body, card.card_bg

        # --- en-tête
        top = tk.Frame(body, bg=surface)
        top.pack(fill=tk.X)
        titles = tk.Frame(top, bg=surface)
        titles.pack(side=tk.LEFT)
        lbl(titles, goal.get('name', ''), 17, 'bold').pack(anchor='w')
        lbl(titles, f"Objectif {theme.money(target, base)}"
                    + (f"  ·  pour le {fmt_date(target_date)}" if target_date else '')
                    + f"  ·  {theme.money(monthly, base)} / mois  ·  {theme.number(rate, 1)} % par an",
            11, color='text_muted').pack(anchor='w', pady=(2, 0))
        actions = tk.Frame(top, bg=surface)
        actions.pack(side=tk.RIGHT)
        Button(actions, "✎", lambda: GoalDialog(self.frame, self.rebuild, goal), variant='secondary',
               size='sm').pack(side=tk.LEFT, padx=(0, 6))
        Button(actions, "✕", lambda: self._delete(goal), variant='danger_ghost', size='sm').pack(side=tk.LEFT)

        # --- progression
        progress = max(0.0, min(100.0, current / target * 100)) if target > 0 else 0.0
        row = tk.Frame(body, bg=surface)
        row.pack(fill=tk.X, pady=(14, 4))
        lbl(row, f"{theme.money(current, base)} sur {theme.money(target, base)}", 12, 'bold').pack(side=tk.LEFT)
        lbl(row, theme.pct(progress, 1, signed=False), 12, 'bold', 'accent_text', anchor='e').pack(side=tk.RIGHT)
        bar = tk.Canvas(body, height=10, bg=surface, highlightthickness=0, bd=0)
        bar.pack(fill=tk.X)

        def draw(event=None, c=bar, p=progress):
            c.delete('all')
            w = c.winfo_width()
            c.create_rectangle(0, 0, w, 10, fill=theme.c('surface_alt'), outline='')
            c.create_rectangle(0, 0, max(4, w * p / 100) if p > 0 else 0, 10, fill=theme.c('accent'), outline='')

        bar.bind('<Configure>', draw)

        # --- scénarios
        scenarios = [("Prudent", max(rate - SCENARIO_SPREAD, 0.0)), ("Central", rate),
                     ("Optimiste", rate + SCENARIO_SPREAD)]
        months = {name: months_to_target(current, target, monthly, r) for name, r in scenarios}
        tiles = tk.Frame(body, bg=surface)
        tiles.pack(fill=tk.X, pady=(16, 6))
        for i in range(4):
            tiles.grid_columnconfigure(i, weight=1, uniform='goal')

        def tile(col, label, value, sub='', color='text'):
            cell = tk.Frame(tiles, bg=surface)
            cell.grid(row=0, column=col, sticky='nw', padx=(0, 12))
            lbl(cell, label.upper(), 9, 'bold', 'text_muted').pack(anchor='w')
            lbl(cell, value, 15, 'bold', color).pack(anchor='w', pady=(2, 0))
            if sub:
                lbl(cell, sub, 10, color='text_muted', wraplength=260, justify='left').pack(anchor='w')

        central = months["Central"]
        if current >= target:
            tile(0, "Résultat", "Objectif atteint", f"+{theme.money(current - target, base)} au-dessus", 'success')
        else:
            when = add_months(today, central).strftime('%m/%Y') if central is not None else '—'
            tile(0, "Date estimée (central)", format_months(central), f"vers {when}", 'text')
        fast, slow = months["Optimiste"], months["Prudent"]
        def years(m):
            return "—" if m is None else f"{m / 12:.1f}".replace('.', ',')

        tile(1, "Fourchette", f"{years(fast)} à {years(slow)} ans" if current < target else '—', f"optimiste {theme.number(rate + SCENARIO_SPREAD, 1)} %  ·  "
                                         f"prudent {theme.number(max(rate - SCENARIO_SPREAD, 0), 1)} %")
        tile(2, "Reste à atteindre", theme.money(max(0.0, target - current), base),
             f"avec {theme.money(monthly, base)} / mois")
        if target_date:
            horizon = max(1, months_between(today, target_date))
            needed = required_monthly(current, target, horizon, rate)
            projected = future_value(current, monthly, rate, horizon)
            ok = projected >= target
            tile(3, "Épargne nécessaire", theme.money(needed, base) + " / mois",
                 (f"pour le {fmt_date(target_date)} : votre épargne suffit" if ok else
                  f"pour le {fmt_date(target_date)} : il manque {theme.money(needed - monthly, base)} / mois"),
                 'success' if ok else 'danger')
        else:
            tile(3, "Valeur dans 10 ans", theme.money(future_value(current, monthly, rate, 120), base),
                 "scénario central")

        # --- graphique : historique + trois projections
        horizon_months = central if central is not None else 12 * 30
        if target_date:
            horizon_months = max(horizon_months, months_between(today, target_date))
        horizon_months = max(12, min(horizon_months + 6, 12 * 40))
        step = max(1, horizon_months // 120)
        history = [(d, net) for d, net, _, _ in series.points if d >= today - timedelta(days=3 * 365)]
        chart_series = [
            {'name': "Historique", 'color': theme.c('accent'), 'width': 3, 'points': history},
            {'name': "Prudent", 'color': theme.c('text_faint'), 'width': 1,
             'points': projection_curve(current, monthly, scenarios[0][1], horizon_months, today, step)},
            {'name': "Central", 'color': theme.c('success'), 'width': 2,
             'points': projection_curve(current, monthly, rate, horizon_months, today, step)},
            {'name': "Optimiste", 'color': theme.c('warning'), 'width': 1,
             'points': projection_curve(current, monthly, scenarios[2][1], horizon_months, today, step)},
            {'name': "Objectif", 'color': theme.c('danger'), 'width': 1,
             'points': [(history[0][0] if history else today, target),
                        (add_months(today, horizon_months), target)]},
        ]
        chart = LineChart(body, height=260)
        chart.pack(fill=tk.X, pady=(10, 0))
        chart.set_data(chart_series, base)

    def _delete(self, goal: dict):
        confirm(self.frame, "Supprimer l'objectif", f"Supprimer « {goal.get('name', '')} » ?",
                confirm_text="Supprimer", danger=True, on_confirm=lambda: self._do_delete(goal))

    def _do_delete(self, goal: dict):
        delete_goal(goal['id'])
        self.rebuild()
        toast(self.frame, "Objectif supprimé", 'info')
