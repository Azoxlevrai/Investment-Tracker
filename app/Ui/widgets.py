#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Composants d'interface réutilisables (thème automatique)

Tous les composants lisent leurs couleurs et polices dans `theme`.
Quand une option change, les pages sont reconstruites : il n'y a donc
rien à "rafraîchir" à la main dans ces widgets.
"""

import tkinter as tk
from tkinter import ttk
from typing import Callable, List, Optional, Tuple

from app.Ui.theme import theme, mix


# ----------------------------------------------------------------------
# Petits utilitaires
# ----------------------------------------------------------------------
def F(size: float, weight: str = 'normal') -> tuple:
    return theme.font(size, weight)


def _bg_of(widget) -> str:
    try:
        return widget.cget('bg')
    except tk.TclError:
        return theme.c('bg')


def _color(value: str) -> str:
    return value if value.startswith('#') else theme.c(value)


def display_name(page_name: str) -> str:
    """Nom d'affichage d'une page ('mon-pea' -> 'Mon Pea')"""
    text = page_name.replace('-', ' ').replace('_', ' ').strip()
    return text.title() if text == text.lower() else text


def lbl(parent, text: str = '', size: float = 11, weight: str = 'normal',
        color: str = 'text', bg: Optional[str] = None, **kw) -> tk.Label:
    """Label stylé (color = nom de couleur du thème ou code hexa)"""
    anchor = kw.pop('anchor', 'w')
    return tk.Label(parent, text=text, bg=bg or _bg_of(parent), fg=_color(color),
                    font=F(size, weight), anchor=anchor, **kw)


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def bind_tree(widget, sequence: str, func):
    for w in walk(widget):
        w.bind(sequence, func, add='+')


# ----------------------------------------------------------------------
# Bouton
# ----------------------------------------------------------------------
class Button(tk.Label):
    """Bouton plat avec survol (fonctionne partout, y compris macOS)"""

    def __init__(self, parent, text: str, command: Optional[Callable] = None,
                 variant: str = 'primary', size: str = 'md', **kw):
        self.command = command
        self.variant = variant
        parent_bg = _bg_of(parent)
        c = theme.c
        palette = {
            'primary': (c('accent'), c('accent_hover'), c('accent_press'), c('on_accent')),
            'secondary': (c('surface_alt'), mix(c('surface_alt'), c('text'), .08),
                          mix(c('surface_alt'), c('text'), .15), c('text')),
            'danger': (c('danger'), mix(c('danger'), '#000000', .12),
                       mix(c('danger'), '#000000', .22), '#ffffff'),
            'success_soft': (c('success_soft'), mix(c('success_soft'), c('success'), .2),
                             mix(c('success_soft'), c('success'), .35), c('success')),
            'danger_soft': (c('danger_soft'), mix(c('danger_soft'), c('danger'), .2),
                            mix(c('danger_soft'), c('danger'), .35), c('danger')),
            'ghost': (parent_bg, c('surface_alt'), c('border'), c('text_muted')),
            'danger_ghost': (parent_bg, c('danger_soft'),
                             mix(c('danger_soft'), c('danger'), .2), c('danger')),
        }[variant]
        self._normal, self._hover, self._press, fg = palette
        px = theme.pad({'sm': 10, 'md': 16, 'lg': 22}[size])
        py = theme.pad({'sm': 4, 'md': 8, 'lg': 11}[size])
        font_size = {'sm': 10, 'md': 11, 'lg': 12}[size]
        weight = 'normal' if variant == 'ghost' else 'bold'
        super().__init__(parent, text=text, bg=self._normal, fg=fg,
                         font=F(font_size, weight), padx=px, pady=py,
                         cursor='hand2', **kw)
        self._nav_skip = True  # ne déclenche pas le clic d'une carte parente
        self.bind('<Enter>', lambda e: self.config(bg=self._hover))
        self.bind('<Leave>', lambda e: self.config(bg=self._normal))
        self.bind('<ButtonPress-1>', lambda e: self.config(bg=self._press))
        self.bind('<ButtonRelease-1>', self._on_release)

    def _on_release(self, event):
        inside = 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        self.config(bg=self._hover if inside else self._normal)
        if inside and self.command:
            self.command()


# ----------------------------------------------------------------------
# Cartes, statistiques, badges
# ----------------------------------------------------------------------
class Card(tk.Frame):
    """Conteneur à fond de surface avec bordure fine ; ajouter les widgets dans .body"""

    def __init__(self, parent, padding: float = 18, bg: Optional[str] = None,
                 border: Optional[str] = None, **kw):
        bg = bg or theme.c('surface')
        border = border or theme.c('border')
        super().__init__(parent, bg=bg, highlightthickness=1, highlightbackground=border,
                         highlightcolor=border, bd=0, **kw)
        self.card_bg = bg
        self.body = tk.Frame(self, bg=bg)
        self.body.pack(fill=tk.BOTH, expand=True, padx=theme.pad(padding), pady=theme.pad(padding))


class StatCard(Card):
    """Indicateur : liseré de couleur, titre, grande valeur, sous-texte"""

    def __init__(self, parent, title: str, value: str, sub: str = '',
                 color: Optional[str] = None, value_color: str = 'text',
                 sub_color: str = 'text_muted'):
        super().__init__(parent, padding=0)
        tk.Frame(self.body, bg=color or theme.c('accent'), height=3).pack(fill=tk.X)
        inner = tk.Frame(self.body, bg=self.card_bg)
        inner.pack(fill=tk.BOTH, expand=True, padx=theme.pad(18), pady=theme.pad(16))
        lbl(inner, title.upper(), 9, 'bold', 'text_muted').pack(anchor='w')
        lbl(inner, value, 24, 'bold', value_color).pack(anchor='w', pady=(theme.pad(6), 0))
        if sub:
            lbl(inner, sub, 10, color=sub_color).pack(anchor='w', pady=(theme.pad(2), 0))


class Badge(tk.Label):
    """Petite pastille colorée"""

    def __init__(self, parent, text: str, color: Optional[str] = None):
        color = _color(color) if color else theme.c('accent_text')
        super().__init__(parent, text=text, fg=color, bg=mix(_bg_of(parent), color, .16),
                         font=F(9, 'bold'), padx=8, pady=2)


class Avatar(tk.Canvas):
    """Pastille ronde avec initiale, couleur stable selon le nom"""

    def __init__(self, parent, name: str, size: int = 40, color: Optional[str] = None):
        color = color or theme.tag_color(name)
        super().__init__(parent, width=size, height=size, bg=_bg_of(parent),
                         highlightthickness=0, bd=0)
        self.create_oval(1, 1, size - 1, size - 1, fill=color, outline=color)
        initial = next((ch for ch in display_name(name) if ch.isalnum()), '?').upper()
        self.create_text(size / 2, size / 2, text=initial, fill='#ffffff',
                         font=(theme.family, int(size * 0.38), 'bold'))


# ----------------------------------------------------------------------
# Champ de saisie
# ----------------------------------------------------------------------
class TextInput(tk.Frame):
    """Champ de texte avec bordure, focus coloré et texte indicatif"""

    def __init__(self, parent, placeholder: str = '', value: str = '',
                 width: Optional[int] = None, on_change: Optional[Callable] = None,
                 on_commit: Optional[Callable] = None, show: str = ''):
        field_bg = theme.c('input_bg')
        super().__init__(parent, bg=field_bg, highlightthickness=1,
                         highlightbackground=theme.c('border'),
                         highlightcolor=theme.c('border'))
        self.placeholder = placeholder
        self._placeholder_on = False
        self._on_change = on_change
        self._on_commit = on_commit
        self.entry = tk.Entry(self, bd=0, relief='flat', bg=field_bg, fg=theme.c('text'),
                              insertbackground=theme.c('text'), font=F(11),
                              highlightthickness=0, width=width or 20, show=show)
        self.entry.pack(fill=tk.X, expand=True, padx=theme.pad(10), pady=theme.pad(7))
        self.entry.bind('<FocusIn>', self._focus_in)
        self.entry.bind('<FocusOut>', self._focus_out)
        self.entry.bind('<KeyRelease>', self._key_release)
        self.entry.bind('<Return>', self._commit, add='+')
        if value:
            self.entry.insert(0, value)
        else:
            self._show_placeholder()

    def _show_placeholder(self):
        if self.placeholder:
            self.entry.delete(0, tk.END)
            self.entry.insert(0, self.placeholder)
            self.entry.config(fg=theme.c('text_faint'))
            self._placeholder_on = True

    def _focus_in(self, _event=None):
        accent = theme.c('accent')
        self.config(highlightbackground=accent, highlightcolor=accent)
        if self._placeholder_on:
            self.entry.delete(0, tk.END)
            self.entry.config(fg=theme.c('text'))
            self._placeholder_on = False

    def _focus_out(self, _event=None):
        border = theme.c('border')
        self.config(highlightbackground=border, highlightcolor=border)
        if not self.entry.get():
            self._show_placeholder()
        self._commit()

    def _key_release(self, _event=None):
        if self._on_change:
            self._on_change(self.get())

    def _commit(self, _event=None):
        if self._on_commit:
            self._on_commit(self.get())

    def get(self) -> str:
        return '' if self._placeholder_on else self.entry.get()

    def set(self, text: str):
        self._placeholder_on = False
        self.entry.config(fg=theme.c('text'))
        self.entry.delete(0, tk.END)
        self.entry.insert(0, text)
        if not text:
            self._show_placeholder()

    def focus(self):
        self.entry.focus_set()

    def set_show(self, show: str):
        """'' pour afficher le texte, '•' pour le masquer (mot de passe)"""
        self.entry.config(show=show)

    def mark_error(self, on: bool = True):
        color = theme.c('danger') if on else theme.c('border')
        self.config(highlightbackground=color, highlightcolor=color)


# ----------------------------------------------------------------------
# Contrôles pour la page Options
# ----------------------------------------------------------------------
class Segmented(tk.Frame):
    """Sélecteur à segments (un seul choix)"""

    def __init__(self, parent, options: List[Tuple[str, str]], value: str,
                 command: Optional[Callable[[str], None]] = None):
        super().__init__(parent, bg=theme.c('surface_alt'), highlightthickness=1,
                         highlightbackground=theme.c('border'))
        self.value = value
        self.command = command
        self.buttons = {}
        for key, text in options:
            b = tk.Label(self, text=text, font=F(10, 'bold'), cursor='hand2',
                         padx=theme.pad(14), pady=theme.pad(6))
            b.pack(side=tk.LEFT, padx=2, pady=2)
            b.bind('<Button-1>', lambda e, k=key: self._select(k))
            b.bind('<Enter>', lambda e, k=key: self._hover(k, True))
            b.bind('<Leave>', lambda e, k=key: self._hover(k, False))
            self.buttons[key] = b
        self._style()

    def _style(self):
        for key, b in self.buttons.items():
            if key == self.value:
                b.config(bg=theme.c('accent'), fg=theme.c('on_accent'))
            else:
                b.config(bg=theme.c('surface_alt'), fg=theme.c('text_muted'))

    def _hover(self, key, inside):
        if key != self.value:
            bg = mix(theme.c('surface_alt'), theme.c('text'), .08) if inside else theme.c('surface_alt')
            self.buttons[key].config(bg=bg)

    def _select(self, key):
        if key == self.value:
            return
        self.value = key
        self._style()
        if self.command:
            self.command(key)


class Switch(tk.Canvas):
    """Interrupteur on/off"""
    W, H = 46, 26

    def __init__(self, parent, value: bool = False,
                 command: Optional[Callable[[bool], None]] = None):
        super().__init__(parent, width=self.W, height=self.H, bg=_bg_of(parent),
                         highlightthickness=0, bd=0, cursor='hand2')
        self.value = value
        self.command = command
        self.bind('<Button-1>', self._toggle)
        self._draw()

    def _draw(self):
        self.delete('all')
        W, H = self.W, self.H
        track = theme.c('accent') if self.value else mix(theme.c('surface'), theme.c('text_muted'), .45)
        self.create_oval(0, 0, H, H, fill=track, outline=track)
        self.create_oval(W - H, 0, W, H, fill=track, outline=track)
        self.create_rectangle(H / 2, 0, W - H / 2, H, fill=track, outline=track)
        x = W - H + 3 if self.value else 3
        self.create_oval(x, 3, x + H - 6, H - 3, fill='#ffffff', outline='#ffffff')

    def _toggle(self, _event=None):
        self.value = not self.value
        self._draw()
        if self.command:
            self.command(self.value)


class SwatchPicker(tk.Frame):
    """Choix de couleur (pastilles rondes avec légende)"""

    def __init__(self, parent, options: List[Tuple[str, str, str]], value: str,
                 command: Optional[Callable[[str], None]] = None):
        super().__init__(parent, bg=_bg_of(parent))
        bg = _bg_of(parent)
        for key, name, hex_color in options:
            cell = tk.Frame(self, bg=bg, cursor='hand2')
            cell.pack(side=tk.LEFT, padx=(0, 14))
            cv = tk.Canvas(cell, width=36, height=36, bg=bg, highlightthickness=0, bd=0,
                           cursor='hand2')
            cv.pack()
            selected = key == value
            if selected:
                cv.create_oval(1, 1, 35, 35, outline=theme.c('text'), width=2)
            cv.create_oval(5, 5, 31, 31, fill=hex_color, outline=hex_color)
            if selected:
                cv.create_text(18, 18, text='✓', fill='#ffffff', font=(theme.family, 12, 'bold'))
            caption = lbl(cell, name, 9, 'bold' if selected else 'normal',
                          'text' if selected else 'text_muted', bg=bg, anchor='center')
            caption.pack()
            for w in (cell, cv, caption):
                w.bind('<Button-1>', lambda e, k=key: command and command(k))


# ----------------------------------------------------------------------
# Zone défilante (avec molette)
# ----------------------------------------------------------------------
_scrollers: List['ScrollFrame'] = []
_wheel_installed = False


def _on_wheel(event):
    num = getattr(event, 'num', None)
    if num == 4:
        step = -3
    elif num == 5:
        step = 3
    else:
        step = -3 if event.delta > 0 else 3
    try:
        target = event.widget.winfo_containing(event.x_root, event.y_root)
    except (KeyError, tk.TclError):
        return
    for sf in list(_scrollers):
        if not sf.winfo_exists():
            _scrollers.remove(sf)
            continue
        if sf._contains(target) and sf._vsb_visible:
            sf.canvas.yview_scroll(step, 'units')
            break


class ScrollFrame(tk.Frame):
    """Frame défilante verticalement ; mettre le contenu dans .inner"""

    def __init__(self, parent, bg: Optional[str] = None, max_width: Optional[int] = None):
        global _wheel_installed
        bg = bg or theme.c('bg')
        super().__init__(parent, bg=bg)
        self.max_width = max_width
        self._vsb_visible = False
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0, yscrollincrement=24)
        self.vsb = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._on_yset)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor='nw')
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.inner.bind('<Configure>', self._on_inner)
        self.canvas.bind('<Configure>', self._on_canvas)
        _scrollers.append(self)
        if not _wheel_installed:
            for seq in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
                self.bind_all(seq, _on_wheel, add='+')
            _wheel_installed = True

    def _contains(self, widget) -> bool:
        while widget is not None:
            if widget is self:
                return True
            widget = getattr(widget, 'master', None)
        return False

    def _on_yset(self, lo, hi):
        self.vsb.set(lo, hi)
        needed = not (float(lo) <= 0.0 and float(hi) >= 1.0)
        if needed and not self._vsb_visible:
            self.vsb.pack(side=tk.RIGHT, fill=tk.Y, before=self.canvas)
            self._vsb_visible = True
        elif not needed and self._vsb_visible:
            self.vsb.pack_forget()
            self._vsb_visible = False

    def _on_inner(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))

    def _on_canvas(self, event):
        width = min(event.width, self.max_width) if self.max_width else event.width
        self.canvas.itemconfigure(self._win, width=width)
        self.canvas.coords(self._win, (event.width - width) // 2, 0)


# ----------------------------------------------------------------------
# Notifications (toast) et fenêtres modales
# ----------------------------------------------------------------------
def toast(widget, message: str, kind: str = 'success', duration: int = 2800):
    """Notification discrète en bas à droite (remplace les pop-ups bloquants)"""
    root = widget.winfo_toplevel()
    old = getattr(root, '_toast', None)
    if old is not None:
        try:
            old.destroy()
        except tk.TclError:
            pass
    color = {'success': theme.c('success'), 'error': theme.c('danger'),
             'info': theme.c('accent')}.get(kind, theme.c('accent'))
    icon = {'success': '✓', 'error': '!', 'info': 'i'}.get(kind, 'i')
    frame = tk.Frame(root, bg=theme.c('border'))
    inner = tk.Frame(frame, bg=theme.c('surface'))
    inner.pack(padx=1, pady=1)
    tk.Frame(inner, bg=color, width=4).pack(side=tk.LEFT, fill=tk.Y)
    tk.Label(inner, text=icon, fg=color, bg=theme.c('surface'),
             font=F(13, 'bold'), padx=12).pack(side=tk.LEFT)
    tk.Label(inner, text=message, fg=theme.c('text'), bg=theme.c('surface'),
             font=F(11), padx=2, pady=theme.pad(14)).pack(side=tk.LEFT, padx=(0, 18))
    frame.place(relx=1.0, rely=1.0, x=-28, y=-28, anchor='se')
    frame.lift()
    root._toast = frame

    def dismiss():
        try:
            if getattr(root, '_toast', None) is frame:
                root._toast = None
            frame.destroy()
        except tk.TclError:
            pass

    root.after(duration, dismiss)


class Modal:
    """Boîte de dialogue intégrée à la fenêtre (thème respecté, sans fenêtre système)"""

    def __init__(self, widget, title: str, subtitle: str = '', width: int = 480,
                 scrollable: bool = False):
        self.root = widget.winfo_toplevel()
        self.width = width
        self._closed = False
        self._prev_grab = None
        self.scroll = None
        surface = theme.c('surface')
        self.outer = tk.Frame(self.root, bg=theme.c('accent'))
        self.card = tk.Frame(self.outer, bg=surface)
        self.card.pack(padx=1, pady=1, fill=tk.BOTH, expand=True)

        self.head = tk.Frame(self.card, bg=surface)
        self.head.pack(fill=tk.X, padx=24, pady=(theme.pad(22), 4))
        titles = tk.Frame(self.head, bg=surface)
        titles.pack(side=tk.LEFT, fill=tk.X, expand=True)
        lbl(titles, title, 16, 'bold').pack(anchor='w')
        if subtitle:
            lbl(titles, subtitle, 10, color='text_muted').pack(anchor='w', pady=(2, 0))
        Button(self.head, '✕', self.close, variant='ghost', size='sm').pack(side=tk.RIGHT, anchor='n')

        # Le pied de page est packé avant le corps pour rester visible quand le corps défile
        self.footer = tk.Frame(self.card, bg=surface)
        self.footer.pack(side=tk.BOTTOM, fill=tk.X, padx=24, pady=(theme.pad(10), theme.pad(22)))
        if scrollable:
            self.scroll = ScrollFrame(self.card, bg=surface)
            self.scroll.pack(fill=tk.BOTH, expand=True, padx=(24, 12), pady=(theme.pad(10), theme.pad(6)))
            self.body = self.scroll.inner
        else:
            self.body = tk.Frame(self.card, bg=surface)
            self.body.pack(fill=tk.BOTH, expand=True, padx=24, pady=(theme.pad(10), theme.pad(6)))

    def fit(self):
        """Ajuste la hauteur d'un dialogue défilant à son contenu (max 90 % de la fenêtre)"""
        if not self.scroll or self._closed:
            return
        self.card.update_idletasks()
        inner_h = self.scroll.inner.winfo_reqheight()
        chrome = self.head.winfo_reqheight() + self.footer.winfo_reqheight() + 60
        avail = max(240, int(self.root.winfo_height() * 0.92) - chrome)
        self.scroll.canvas.config(height=min(inner_h, avail))

    def open(self, focus: Optional[tk.Widget] = None):
        self.fit()
        self.outer.place(relx=0.5, rely=0.5, anchor='center', width=self.width)
        self.outer.lift()
        self.outer.update_idletasks()
        self.fit()
        try:
            self._prev_grab = self.root.grab_current()
            self.outer.grab_set()
        except tk.TclError:
            pass
        bind_tree(self.outer, '<Escape>', lambda e: self.close())
        (focus or self.outer).focus_set()

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.outer.grab_release()
        except tk.TclError:
            pass
        self.outer.destroy()
        prev = self._prev_grab
        if prev is not None:
            try:
                if prev.winfo_exists():
                    prev.grab_set()
            except tk.TclError:
                pass


def confirm(widget, title: str, message: str, confirm_text: str = 'Confirmer',
            cancel_text: str = 'Annuler', danger: bool = False,
            on_confirm: Optional[Callable] = None):
    """Demande de confirmation (non bloquante : on_confirm est appelé si validé)"""
    m = Modal(widget, title, width=460)
    lbl(m.body, message, 11, color='text_muted', wraplength=400, justify='left').pack(anchor='w')

    def accept():
        m.close()
        if on_confirm:
            on_confirm()

    Button(m.footer, confirm_text, accept, variant='danger' if danger else 'primary').pack(side=tk.RIGHT)
    Button(m.footer, cancel_text, m.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
    m.open()
    return m


# ----------------------------------------------------------------------
# Rendre une carte entière cliquable
# ----------------------------------------------------------------------
def make_clickable(card: Card, command: Callable, area: Optional[tk.Widget] = None):
    """Carte cliquable avec bordure d'accent au survol (area : sous-zone qui réagit au clic)"""
    accent, border = theme.c('accent'), theme.c('border')

    def enter(_e):
        card.config(highlightbackground=accent, highlightcolor=accent)

    def leave(_e):
        try:
            x, y = card.winfo_pointerxy()
            w = card.winfo_containing(x, y)
        except (KeyError, tk.TclError):
            w = None
        while w is not None:
            if w is card:
                return
            w = getattr(w, 'master', None)
        card.config(highlightbackground=border, highlightcolor=border)

    def click(e):
        if 0 <= e.x_root - card.winfo_rootx() < card.winfo_width():
            command()

    for w in walk(area or card):
        if getattr(w, '_nav_skip', False):
            continue
        w.bind('<Enter>', enter, add='+')
        w.bind('<Leave>', leave, add='+')
        w.bind('<ButtonRelease-1>', click, add='+')
        try:
            w.config(cursor='hand2')
        except tk.TclError:
            pass
