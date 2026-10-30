#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Graphiques dessinés sur Canvas (aucune dépendance externe)

- LineChart  : courbes datées avec survol, partie estimée en pointillés
- DonutChart : répartition en anneau
- BarChart   : histogramme vertical (ex: revenus par mois)
- bar_rows   : barres horizontales avec libellés (répartitions, positions)
Les montants respectent l'option « masquer les montants ».
"""

import math
import tkinter as tk
from datetime import date
from typing import Callable, List, Optional, Tuple

from app.Ui.theme import theme, mix
from app.Ui.widgets import _bg_of, F, lbl

NBSP = '\u00a0'


def short_money(value: float, currency: str = '') -> str:
    """Montant compact pour les axes : 1 250 -> 1,3 k ; 2 400 000 -> 2,4 M"""
    if theme.s['hide_amounts']:
        return '••'
    a = abs(value)
    if a >= 1_000_000:
        txt = f"{value / 1_000_000:.1f} M"
    elif a >= 10_000:
        txt = f"{value / 1000:.0f} k"
    elif a >= 1_000:
        txt = f"{value / 1000:.1f} k"
    else:
        txt = f"{value:.0f}"
    return (txt.replace('.', ',') + (NBSP + currency if currency else '')).replace(' ', NBSP)


def _nice_ticks(lo: float, hi: float, count: int = 5) -> List[float]:
    if hi - lo < 1e-9:
        hi = lo + 1
    raw = (hi - lo) / count
    magnitude = 10 ** math.floor(math.log10(raw))
    for step in (1, 2, 2.5, 5, 10):
        if raw <= step * magnitude:
            step *= magnitude
            break
    start = math.floor(lo / step) * step
    ticks = []
    t = start
    while t <= hi + step * 0.5:
        ticks.append(t)
        t += step
    return ticks


class LineChart(tk.Canvas):
    """
    Courbes datées.
    series : [{'name','color','points':[(date, valeur)], 'width':2, 'dash_before': date|None}]
    """

    def __init__(self, parent, height: int = 300):
        super().__init__(parent, height=height, bg=_bg_of(parent), highlightthickness=0, bd=0)
        self.series: List[dict] = []
        self.currency = ''
        self.empty_text = "Pas encore de données"
        self.margins = (64, 14, 16, 30)   # gauche, haut, droite, bas
        self.bind('<Configure>', lambda e: self.redraw())
        self.bind('<Motion>', self._on_motion)
        self.bind('<Leave>', lambda e: self.delete('hover'))

    def set_data(self, series: List[dict], currency: str = ''):
        self.series = [s for s in series if s.get('points')]
        self.currency = currency
        self.redraw()

    # ------------------------------------------------------------------
    def _bounds(self):
        points = [p for s in self.series for p in s['points']]
        d0 = min(p[0] for p in points).toordinal()
        d1 = max(p[0] for p in points).toordinal()
        values = [p[1] for p in points]
        lo, hi = min(values), max(values)
        pad = (hi - lo) * 0.08 or max(abs(hi) * 0.05, 1)
        return d0, max(d1, d0 + 1), lo - pad, hi + pad

    def _xy(self, d: date, v: float):
        left, top, right, bottom = self.margins
        w, h = self.winfo_width(), self.winfo_height()
        d0, d1, lo, hi = self._b
        x = left + (d.toordinal() - d0) / (d1 - d0) * (w - left - right)
        y = top + (1 - (v - lo) / (hi - lo)) * (h - top - bottom)
        return x, y

    def redraw(self):
        self.delete('all')
        self.configure(bg=_bg_of(self.master))
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50:
            return
        if not self.series:
            self.create_text(w / 2, h / 2, text=self.empty_text, fill=theme.c('text_muted'), font=F(11))
            return
        self._b = self._bounds()
        d0, d1, lo, hi = self._b
        left, top, right, bottom = self.margins
        grid, muted = theme.c('border'), theme.c('text_muted')

        # grille et axe Y
        for tick in _nice_ticks(lo, hi):
            if not (lo <= tick <= hi):
                continue
            _, y = self._xy(date.fromordinal(d0), tick)
            self.create_line(left, y, w - right, y, fill=grid)
            self.create_text(left - 8, y, text=short_money(tick), anchor='e', fill=muted, font=F(9))

        # axe X
        span_years = (d1 - d0) / 365.25
        for i in range(5):
            ordinal = d0 + (d1 - d0) * i / 4
            d = date.fromordinal(int(ordinal))
            x, _ = self._xy(d, lo)
            text = d.strftime('%m/%Y') if span_years > 1.2 else d.strftime('%d/%m')
            anchor = 'w' if i == 0 else ('e' if i == 4 else 'center')
            self.create_text(x, h - bottom + 14, text=text, anchor=anchor, fill=muted, font=F(9))

        # courbes
        for s in self.series:
            color, width = s['color'], s.get('width', 2)
            pts = s['points']
            cut = s.get('dash_before')
            estimated = [p for p in pts if cut and p[0] <= cut]
            real = [p for p in pts if not cut or p[0] >= cut]
            if len(estimated) > 1:
                coords = [c for p in estimated for c in self._xy(p[0], p[1])]
                self.create_line(*coords, fill=mix(color, _bg_of(self), .35), width=width, dash=(4, 4))
            if len(real) > 1:
                coords = [c for p in real for c in self._xy(p[0], p[1])]
                self.create_line(*coords, fill=color, width=width, smooth=False)
            elif len(pts) == 1:
                x, y = self._xy(pts[0][0], pts[0][1])
                self.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline=color)

        # légende
        x = left + 4
        if len(self.series) > 1 or self.series[0].get('name'):
            for s in self.series:
                self.create_oval(x, top + 2, x + 8, top + 10, fill=s['color'], outline=s['color'])
                item = self.create_text(x + 13, top + 6, text=s.get('name', ''), anchor='w',
                                        fill=muted, font=F(9))
                x = self.bbox(item)[2] + 16

    # ------------------------------------------------------------------
    def _on_motion(self, event):
        self.delete('hover')
        if not self.series or self.winfo_width() < 50:
            return
        ref = self.series[0]['points']
        d0, d1, lo, hi = self._b
        left, top, right, bottom = self.margins
        w, h = self.winfo_width(), self.winfo_height()
        if not (left <= event.x <= w - right):
            return
        target = d0 + (event.x - left) / (w - left - right) * (d1 - d0)
        nearest = min(ref, key=lambda p: abs(p[0].toordinal() - target))
        x, _ = self._xy(nearest[0], lo)
        self.create_line(x, top, x, h - bottom, fill=theme.c('text_faint'), dash=(2, 3), tags='hover')
        lines = [nearest[0].strftime('%d/%m/%Y')]
        for s in self.series:
            p = min(s['points'], key=lambda q: abs(q[0] - nearest[0]).days)
            if abs((p[0] - nearest[0]).days) > 10:
                continue
            px, py = self._xy(p[0], p[1])
            self.create_oval(px - 4, py - 4, px + 4, py + 4, fill=s['color'], outline=_bg_of(self),
                             width=2, tags='hover')
            value = '••••••' if theme.s['hide_amounts'] else f"{theme.number(p[1], 0)}{NBSP}{self.currency}"
            lines.append(f"{s.get('name', '')}: {value}" if s.get('name') else value)
        text = "\n".join(lines)
        box_w, box_h = 190, 16 * len(lines) + 12
        bx = x + 12 if x + 12 + box_w < w else x - 12 - box_w
        by = top + 24
        self.create_rectangle(bx, by, bx + box_w, by + box_h, fill=theme.c('surface_alt'),
                              outline=theme.c('border'), tags='hover')
        self.create_text(bx + 10, by + 6, text=text, anchor='nw', fill=theme.c('text'),
                         font=F(10), tags='hover', justify='left')


class DonutChart(tk.Canvas):
    """Répartition en anneau ; slices : [(libellé, valeur, couleur)]"""

    def __init__(self, parent, size: int = 210, thickness: int = 30):
        super().__init__(parent, width=size, height=size, bg=_bg_of(parent), highlightthickness=0, bd=0)
        self.size, self.thickness = size, thickness

    def set_data(self, slices: List[Tuple[str, float, str]], center: str = '', sub: str = ''):
        self.delete('all')
        total = sum(v for _, v, _ in slices if v > 0)
        s, t = self.size, self.thickness
        box = (t / 2 + 2, t / 2 + 2, s - t / 2 - 2, s - t / 2 - 2)
        if total <= 0:
            self.create_oval(*box, outline=theme.c('border'), width=t)
        else:
            start = 90.0
            for _, value, color in slices:
                if value <= 0:
                    continue
                extent = -360.0 * value / total
                gap = 1.2 if len(slices) > 1 else 0
                self.create_arc(*box, start=start, extent=extent + gap if extent < -gap else extent,
                                style=tk.ARC, outline=color, width=t)
                start += extent
        if center:
            self.create_text(s / 2, s / 2 - (8 if sub else 0), text=center, fill=theme.c('text'),
                             font=F(16, 'bold'))
        if sub:
            self.create_text(s / 2, s / 2 + 14, text=sub, fill=theme.c('text_muted'), font=F(9))


class BarChart(tk.Canvas):
    """Histogramme vertical ; items : [(libellé, valeur, couleur)]"""

    def __init__(self, parent, height: int = 200):
        super().__init__(parent, height=height, bg=_bg_of(parent), highlightthickness=0, bd=0)
        self.items: List[Tuple[str, float, str]] = []
        self.target: Optional[float] = None
        self.bind('<Configure>', lambda e: self.redraw())

    def set_data(self, items: List[Tuple[str, float, str]], target: Optional[float] = None):
        """target : ligne pointillée de référence (objectif ou budget)"""
        self.items = items
        self.target = target
        self.redraw()

    def redraw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or not self.items:
            return
        top, bottom = 22, 24
        peak = max([v for _, v, _ in self.items] + [self.target or 0]) or 1
        slot = w / len(self.items)
        bar_w = min(46, slot * 0.6)
        base_y = h - bottom
        self.create_line(0, base_y, w, base_y, fill=theme.c('border'))
        for i, (label, value, color) in enumerate(self.items):
            cx = slot * (i + 0.5)
            bar_h = (h - top - bottom) * value / peak
            if value > 0:
                self.create_rectangle(cx - bar_w / 2, base_y - bar_h, cx + bar_w / 2, base_y,
                                      fill=color, outline=color)
                self.create_text(cx, base_y - bar_h - 8, text=short_money(value), fill=theme.c('text_muted'),
                                 font=F(9))
            elif self.target:       # période à zéro : repère visible (manquée ou à venir)
                self.create_rectangle(cx - bar_w / 2, base_y - 3, cx + bar_w / 2, base_y, fill=color, outline=color)
            self.create_text(cx, h - 10, text=label, fill=theme.c('text_muted'), font=F(9))
        if self.target:
            y = base_y - (h - top - bottom) * self.target / peak
            self.create_line(0, y, w, y, fill=theme.c('warning'), dash=(5, 4))
            self.create_text(w - 4, y - 8, text=f"objectif {short_money(self.target)}", anchor='e',
                             fill=theme.c('warning'), font=F(9))


def bar_rows(parent: tk.Frame, items: List[Tuple[str, float, str, float]], value_text: Callable[[float], str],
             label_width: int = 190):
    """
    Barres horizontales : items = [(libellé, valeur, couleur, pourcentage)].
    Retourne le frame contenant les lignes.
    """
    bg = _bg_of(parent)
    box = tk.Frame(parent, bg=bg)
    for label, value, color, pct in items:
        row = tk.Frame(box, bg=bg)
        row.pack(fill=tk.X, pady=theme.pad(5))
        row.grid_columnconfigure(1, weight=1)
        shown = label if len(label) <= 26 else label[:25] + '…'
        lbl(row, shown, 11, bg=bg).grid(row=0, column=0, sticky='w', padx=(0, 12))
        track = tk.Canvas(row, height=10, bg=bg, highlightthickness=0, bd=0)
        track.grid(row=0, column=1, sticky='ew')

        def draw(event=None, c=track, p=pct, col=color):
            c.delete('all')
            width = c.winfo_width()
            c.create_rectangle(0, 2, width, 8, fill=theme.c('surface_alt'), outline='')
            c.create_rectangle(0, 2, max(3, width * min(p, 100) / 100), 8, fill=col, outline='')

        track.bind('<Configure>', draw)
        lbl(row, f"{theme.pct(pct, 1, signed=False)}", 11, 'bold', bg=bg, anchor='e', width=8).grid(
            row=0, column=2, sticky='e', padx=(12, 0))
        lbl(row, value_text(value), 10, color='text_muted', bg=bg, anchor='e', width=14).grid(
            row=0, column=3, sticky='e')
    return box
