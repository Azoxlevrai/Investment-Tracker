#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Thème et préférences de l'interface

Ce module centralise :
- Les palettes de couleurs (Clair, Sombre, Noir)
- La couleur d'accentuation
- La taille et la famille de police
- La densité d'affichage (compact / confortable)
- L'enregistrement des options dans data/settings.json
- Le style des widgets ttk (tableaux, barres de défilement, listes déroulantes)

Utilisation dans une page :
    from app.Ui.theme import theme
    bg = theme.c('surface')          # couleur
    font = theme.font(12, 'bold')    # police (déjà mise à l'échelle)
"""

import json
import os
import sys
import zlib
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import ttk
from typing import Callable, Dict, List

# data/settings.json à la racine du projet
# (app/Ui/theme.py -> racine = parents[2] ; en exécutable : à côté du .exe)
if getattr(sys, 'frozen', False):
    SETTINGS_FILE = Path(sys.executable).resolve().parent / "data" / "settings.json"
else:
    SETTINGS_FILE = Path(__file__).resolve().parents[2] / "data" / "settings.json"

NBSP = "\u00a0"


# ----------------------------------------------------------------------
# Outils couleur
# ----------------------------------------------------------------------
def _hex_to_rgb(color: str):
    color = color.lstrip('#')
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb) -> str:
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def mix(c1: str, c2: str, t: float) -> str:
    """Mélange c1 et c2 (t=0 -> c1, t=1 -> c2)"""
    a, b = _hex_to_rgb(c1), _hex_to_rgb(c2)
    return _rgb_to_hex(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))


def shade(color: str, amount: float) -> str:
    """Éclaircit (amount > 0) ou assombrit (amount < 0) une couleur"""
    target = '#ffffff' if amount > 0 else '#000000'
    return mix(color, target, abs(amount))


# ----------------------------------------------------------------------
# Palettes
# ----------------------------------------------------------------------
THEMES: Dict[str, dict] = {
    'light': {
        'label': 'Clair',
        'dark': False,
        'colors': {
            'bg': '#f3f5f9', 'surface': '#ffffff', 'surface_alt': '#eef1f6',
            'input_bg': '#ffffff', 'border': '#dfe3ea',
            'text': '#171c2b', 'text_muted': '#667085', 'text_faint': '#98a2b3',
            'sidebar': '#111827', 'sidebar_hover': '#1c2536',
            'sidebar_text': '#cbd2e0', 'sidebar_muted': '#7b869c',
            'titlebar': '#0b111d', 'titlebar_text': '#e6e9f0',
            'success': '#15803d', 'danger': '#dc2626', 'warning': '#d97706',
        },
    },
    'dark': {
        'label': 'Sombre',
        'dark': True,
        'colors': {
            'bg': '#0f1420', 'surface': '#171d2c', 'surface_alt': '#1f2739',
            'input_bg': '#121827', 'border': '#2a3449',
            'text': '#e9edf5', 'text_muted': '#93a0b8', 'text_faint': '#65718a',
            'sidebar': '#0b0f19', 'sidebar_hover': '#151c2c',
            'sidebar_text': '#c7cfdf', 'sidebar_muted': '#6f7b93',
            'titlebar': '#070a12', 'titlebar_text': '#dfe4ee',
            'success': '#34d399', 'danger': '#f87171', 'warning': '#fbbf24',
        },
    },
    'noir': {
        'label': 'Noir',
        'dark': True,
        'colors': {
            'bg': '#000000', 'surface': '#0e0e10', 'surface_alt': '#18181b',
            'input_bg': '#09090b', 'border': '#27272a',
            'text': '#fafafa', 'text_muted': '#a1a1aa', 'text_faint': '#71717a',
            'sidebar': '#050505', 'sidebar_hover': '#131315',
            'sidebar_text': '#d4d4d8', 'sidebar_muted': '#71717a',
            'titlebar': '#000000', 'titlebar_text': '#e4e4e7',
            'success': '#4ade80', 'danger': '#f87171', 'warning': '#fbbf24',
        },
    },
}

ACCENTS: Dict[str, tuple] = {
    'blue': ('Bleu', '#2563eb'),
    'green': ('Vert', '#059669'),
    'purple': ('Violet', '#7c3aed'),
    'orange': ('Orange', '#ea580c'),
    'pink': ('Rose', '#db2777'),
}

FONT_SCALES: Dict[str, tuple] = {
    'small': ('Petit', 0.9),
    'normal': ('Normal', 1.0),
    'large': ('Grand', 1.15),
    'xlarge': ('Très grand', 1.3),
}

DENSITIES: Dict[str, tuple] = {
    'compact': ('Compact', 0.75),
    'comfortable': ('Confortable', 1.0),
}

FONT_CANDIDATES = [
    'Segoe UI', 'Helvetica Neue', 'Inter', 'Roboto', 'Calibri', 'Arial',
    'Verdana', 'Tahoma', 'Trebuchet MS', 'Ubuntu', 'DejaVu Sans',
    'Liberation Sans', 'Helvetica',
]

# Couleurs stables pour distinguer rapidement les portefeuilles
TAG_COLORS = [
    '#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#ec4899',
    '#14b8a6', '#f97316', '#6366f1', '#84cc16', '#ef4444',
]

DEFAULTS = {
    'theme': 'light',
    'accent': 'blue',
    'font_scale': 'normal',
    'font_family': '',
    'density': 'comfortable',
    'hide_amounts': False,
    'default_currency': 'USD',
    'benchmark': 'IWDA.AS',
}


class ThemeManager:
    """Gère les options de l'interface et notifie l'application des changements"""

    def __init__(self):
        self.s: dict = dict(DEFAULTS)
        self.available_fonts: List[str] = []
        self._listeners: List[Callable[[], None]] = []
        self._colors: Dict[str, str] = {}
        self.load()

    # ------------------------------------------------------------------
    # Persistance
    # ------------------------------------------------------------------
    def _valid(self, key: str, value) -> bool:
        if key not in DEFAULTS:
            return False
        if key == 'theme':
            return value in THEMES
        if key == 'accent':
            return value in ACCENTS
        if key == 'font_scale':
            return value in FONT_SCALES
        if key == 'density':
            return value in DENSITIES
        if key == 'hide_amounts':
            return isinstance(value, bool)
        if key == 'default_currency':
            return isinstance(value, str) and bool(value.strip())
        if key == 'font_family':
            return isinstance(value, str)
        if key == 'benchmark':
            return isinstance(value, str) and bool(value.strip())
        return False

    def load(self):
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            for key, value in data.items():
                if self._valid(key, value):
                    self.s[key] = value
        except (OSError, ValueError, AttributeError):
            pass
        self._rebuild_colors()

    def save(self):
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = SETTINGS_FILE.with_suffix('.tmp')
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.s, f, indent=2, ensure_ascii=False)
            os.replace(tmp, SETTINGS_FILE)
        except OSError as e:
            print(f"Impossible d'enregistrer les options : {e}")

    # ------------------------------------------------------------------
    # Modification des options
    # ------------------------------------------------------------------
    def add_listener(self, callback: Callable[[], None]):
        self._listeners.append(callback)

    def set(self, notify: bool = True, **changes):
        """Modifie une ou plusieurs options, les enregistre et notifie l'UI"""
        changed = False
        for key, value in changes.items():
            if self._valid(key, value) and self.s.get(key) != value:
                self.s[key] = value
                changed = True
        if not changed:
            return
        self._rebuild_colors()
        self.save()
        if notify:
            for callback in list(self._listeners):
                callback()

    def reset(self):
        self.s = dict(DEFAULTS)
        self._resolve_font_family()
        self._rebuild_colors()
        self.save()
        for callback in list(self._listeners):
            callback()

    # ------------------------------------------------------------------
    # Couleurs
    # ------------------------------------------------------------------
    def _rebuild_colors(self):
        theme_def = THEMES[self.s['theme']]
        p = dict(theme_def['colors'])
        accent = ACCENTS[self.s['accent']][1]
        p['accent'] = accent
        p['accent_hover'] = shade(accent, -0.12)
        p['accent_press'] = shade(accent, -0.22)
        p['accent_soft'] = mix(p['surface'], accent, 0.14)
        p['accent_text'] = shade(accent, 0.30) if theme_def['dark'] else accent
        p['on_accent'] = '#ffffff'
        p['sidebar_active'] = mix(p['sidebar'], accent, 0.30)
        p['danger_soft'] = mix(p['surface'], p['danger'], 0.14)
        p['success_soft'] = mix(p['surface'], p['success'], 0.14)
        p['row_alt'] = mix(p['surface'], p['surface_alt'], 0.55)
        self._colors = p

    def c(self, name: str) -> str:
        return self._colors[name]

    @property
    def is_dark(self) -> bool:
        return THEMES[self.s['theme']]['dark']

    def tag_color(self, name: str) -> str:
        """Couleur stable associée à un nom (portefeuille, devise...)"""
        return TAG_COLORS[zlib.crc32(name.encode('utf-8')) % len(TAG_COLORS)]

    # ------------------------------------------------------------------
    # Polices et espacements
    # ------------------------------------------------------------------
    def init_fonts(self, root: tk.Misc):
        try:
            installed = set(tkfont.families(root))
        except tk.TclError:
            installed = set()
        self.available_fonts = [f for f in FONT_CANDIDATES if f in installed]
        if not self.available_fonts:
            self.available_fonts = [tkfont.nametofont('TkDefaultFont').actual('family')]
        self._resolve_font_family()

    def _resolve_font_family(self):
        if self.available_fonts and self.s['font_family'] not in self.available_fonts:
            self.s['font_family'] = self.available_fonts[0]

    @property
    def family(self) -> str:
        return self.s['font_family'] or 'Arial'

    @property
    def scale(self) -> float:
        return FONT_SCALES[self.s['font_scale']][1]

    @property
    def density(self) -> float:
        return DENSITIES[self.s['density']][1]

    def font(self, size: float, weight: str = 'normal') -> tuple:
        return (self.family, max(7, int(round(size * self.scale))), weight)

    def pad(self, value: float) -> int:
        """Espacement adapté à la densité choisie"""
        return max(1, int(round(value * self.density)))

    def row_height(self) -> int:
        factor = 2.7 if self.s['density'] == 'comfortable' else 2.1
        return int(round(11 * self.scale * factor))

    # ------------------------------------------------------------------
    # Formatage (respecte l'option « masquer les montants »)
    # ------------------------------------------------------------------
    def number(self, value, decimals: int = 2) -> str:
        try:
            v = float(value)
        except (TypeError, ValueError):
            return str(value)
        txt = f"{v:,.{decimals}f}"
        return txt.replace(',', NBSP).replace('.', ',')

    def quantity(self, value) -> str:
        try:
            v = float(value)
        except (TypeError, ValueError):
            return str(value)
        txt = f"{v:,.6f}".rstrip('0').rstrip('.')
        return txt.replace(',', NBSP).replace('.', ',')

    def money(self, value, currency: str = '') -> str:
        txt = '••••••' if self.s['hide_amounts'] else self.number(value, 2)
        return f"{txt}{NBSP}{currency}".strip()

    def money_signed(self, value, currency: str = '') -> str:
        """Montant avec signe explicite (+1 200,00 / -350,00), masqué si besoin"""
        if self.s['hide_amounts']:
            txt = '••••••'
        else:
            v = float(value or 0)
            sign = '+' if v > 0.004 else ('-' if v < -0.004 else '')
            txt = sign + self.number(abs(v), 2)
        return f"{txt}{NBSP}{currency}".strip()

    def pct(self, value, digits: int = 2, signed: bool = True) -> str:
        """Pourcentage à la française (+8,25 %) ; '—' si inconnu"""
        if value is None:
            return '—'
        v = float(value)
        if abs(v) < 0.5 * 10 ** (-digits):
            return f"{0:.{digits}f}".replace('.', ',') + f"{NBSP}%"
        txt = f"{v:+.{digits}f}" if signed else f"{v:.{digits}f}"
        return txt.replace('.', ',') + f"{NBSP}%"

    def pnl_color(self, value) -> str:
        """Nom de couleur du thème selon le signe (vert gain, rouge perte)"""
        if value is None:
            return 'text_muted'
        if value > 0.004:
            return 'success'
        if value < -0.004:
            return 'danger'
        return 'text_muted'

    # ------------------------------------------------------------------
    # Style ttk (Treeview, Scrollbar, Combobox)
    # ------------------------------------------------------------------
    def apply_ttk(self, root: tk.Misc):
        c = self.c
        style = ttk.Style(root)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass

        style.configure(
            'Treeview',
            background=c('surface'), fieldbackground=c('surface'),
            foreground=c('text'), borderwidth=0, relief='flat',
            bordercolor=c('surface'), lightcolor=c('surface'), darkcolor=c('surface'),
            rowheight=self.row_height(), font=self.font(11),
        )
        style.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        style.configure(
            'Treeview.Heading',
            background=c('surface_alt'), foreground=c('text_muted'),
            relief='flat', borderwidth=0, font=self.font(10, 'bold'),
            padding=(6, self.pad(9)),
        )
        style.map(
            'Treeview',
            background=[('selected', c('accent_soft'))],
            foreground=[('selected', c('text'))],
        )
        style.map('Treeview.Heading', background=[('active', c('border'))])

        # Barres de défilement fines, sans flèches
        scroll_layout = lambda orient: [(
            f'{orient}.Scrollbar.trough',
            {'children': [(f'{orient}.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'})],
             'sticky': 'ns' if orient == 'Vertical' else 'we'},
        )]
        for orient in ('Vertical', 'Horizontal'):
            style.layout(f'{orient}.TScrollbar', scroll_layout(orient))
            style.configure(
                f'{orient}.TScrollbar', background=c('border'), troughcolor=c('bg'),
                bordercolor=c('bg'), lightcolor=c('border'), darkcolor=c('border'),
                relief='flat', arrowsize=12, gripcount=0,
            )
            style.map(f'{orient}.TScrollbar', background=[('active', c('text_faint'))])
            style.configure(
                f'Card.{orient}.TScrollbar', background=c('border'), troughcolor=c('surface'),
                bordercolor=c('surface'), lightcolor=c('border'), darkcolor=c('border'),
                relief='flat', arrowsize=12, gripcount=0,
            )
            style.map(f'Card.{orient}.TScrollbar', background=[('active', c('text_faint'))])

        # Liste déroulante
        style.configure(
            'TCombobox',
            fieldbackground=c('input_bg'), background=c('surface_alt'),
            foreground=c('text'), arrowcolor=c('text_muted'),
            bordercolor=c('border'), lightcolor=c('border'), darkcolor=c('border'),
            arrowsize=14, padding=6,
        )
        style.map(
            'TCombobox',
            fieldbackground=[('readonly', c('input_bg'))],
            foreground=[('readonly', c('text'))],
            selectbackground=[('readonly', c('input_bg'))],
            selectforeground=[('readonly', c('text'))],
            bordercolor=[('focus', c('accent'))],
        )
        root.option_add('*TCombobox*Listbox.background', c('surface'), 'interactive')
        root.option_add('*TCombobox*Listbox.foreground', c('text'), 'interactive')
        root.option_add('*TCombobox*Listbox.selectBackground', c('accent'), 'interactive')
        root.option_add('*TCombobox*Listbox.selectForeground', c('on_accent'), 'interactive')
        root.option_add('*TCombobox*Listbox.font', self.font(11), 'interactive')


# Instance unique utilisée par toute l'application
theme = ThemeManager()
