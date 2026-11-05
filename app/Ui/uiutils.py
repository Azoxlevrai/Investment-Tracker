#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fonctions utilitaires pour l'UI

Ce module contient :
- La création dynamique des pages
- La barre latérale de navigation (Accueil / Portefeuilles / Options)
- La gestion de l'ordre des portefeuilles avec drag & drop
- L'enregistrement de l'ordre dans data/page_order.json

Les pages sont gérées dynamiquement depuis data/pages.json.

Ce fichier est EXCLU de la création automatique de pages.
"""

import tkinter as tk
from typing import Dict, List

from app.Ui.base_page import BasePage
from app.Ui.theme import theme
from app.Ui.widgets import F, display_name, toast
from app.backend.history import earliest_date, history_symbols, take_snapshot
from app.backend.market_history import market_history
from app.backend.networth import all_currencies, compute_networth
from app.backend.portfolio import collect_price_requests
from app.backend.prices import RefreshHandle, prices as price_service
import threading
from app.utils.json_utils import (
    get_page_order_config, save_page_order,
    get_all_pages, add_page, remove_page
)
from app.Ui.templates import TemplatePage


# Page par défaut qui ne peut pas être supprimée
DEFAULT_PAGE = "home"
# Page des options (n'est pas un portefeuille, jamais enregistrée dans pages.json)
SETTINGS_PAGE = "options"
# Pages de suivi du patrimoine (ne sont pas des portefeuilles)
NETWORTH_PAGE, BUDGET_PAGE, LIABILITIES_PAGE, GOALS_PAGE = "networth", "budget", "liabilities", "goals"
CALCULATORS_PAGE = "calculators"
TRACKING_PAGES = [
    (NETWORTH_PAGE, "Patrimoine", "◈"),
    (BUDGET_PAGE, "Budget", "◧"),
    (LIABILITIES_PAGE, "Dettes", "↘"),
    (GOALS_PAGE, "Objectifs", "◎"),
    (CALCULATORS_PAGE, "Calculateur", "∑"),
]
RESERVED_PAGES = {DEFAULT_PAGE, SETTINGS_PAGE} | {key for key, _, _ in TRACKING_PAGES}

SIDEBAR_WIDTH = 260
DRAG_THRESHOLD = 5


class PageManager:
    """
    Gère la création, la navigation et l'ordre des pages.

    - Charge la liste des pages depuis data/pages.json
    - Affiche une barre latérale : Accueil, portefeuilles (réorganisables
      par drag & drop) et Options
    - Sauvegarde l'ordre dans data/page_order.json
    - Chaque portefeuille utilise la classe TemplatePage
    - La page "home" est toujours présente et ne peut pas être supprimée
    """

    EXCLUDED_PAGES = ['base_page.py', 'uiutils.py', '__init__.py', 'accueil.py',
                      'templates.py', 'theme.py', 'widgets.py', 'options.py']

    def __init__(self, root: tk.Tk, nav_frame: tk.Frame, content_frame: tk.Frame):
        self.root = root
        self.nav_frame = nav_frame
        self.content_frame = content_frame
        self.pages: Dict[str, BasePage] = {}
        self.current_page = None
        self.current_name = None

        # Références pour la barre latérale et le drag & drop
        self.nav_items: Dict[str, dict] = {}
        self.portfolio_frame = None
        self._drag = None

        # Prix de marché
        self.price_status = price_service.status_text()
        self.price_status_label = None
        self._refresh_handle = None

        self.available_pages = self.load_available_pages()
        self.ensure_home_page()
        self.page_order = self.load_page_order()

        self.build_sidebar()
        self.load_page(DEFAULT_PAGE)

    # ------------------------------------------------------------------
    # Données
    # ------------------------------------------------------------------
    def ensure_home_page(self):
        """S'assure que la page 'home' existe toujours"""
        if DEFAULT_PAGE not in self.available_pages:
            add_page(DEFAULT_PAGE)
            self.available_pages.append(DEFAULT_PAGE)

    def load_available_pages(self) -> List[str]:
        """Charge la liste des pages disponibles depuis data/pages.json"""
        return get_all_pages()

    def load_page_order(self) -> List[str]:
        """Charge l'ordre des pages depuis le fichier de configuration"""
        config = get_page_order_config()
        saved_order = config.get('page_order', [])
        valid_order = [p for p in saved_order if p in self.available_pages]
        for page in self.available_pages:
            if page not in valid_order:
                valid_order.append(page)
        if not valid_order:
            valid_order = self.available_pages.copy()
        return valid_order

    @property
    def portfolio_order(self) -> List[str]:
        """Portefeuilles dans l'ordre d'affichage (sans la page home)"""
        return [p for p in self.page_order if p not in RESERVED_PAGES]

    def get_display_name(self, page_name: str) -> str:
        return display_name(page_name)

    # ------------------------------------------------------------------
    # Barre latérale
    # ------------------------------------------------------------------
    def build_sidebar(self):
        """(Re)construit toute la barre latérale"""
        nav = self.nav_frame
        sb = theme.c('sidebar')
        for child in nav.winfo_children():
            child.destroy()
        nav.configure(bg=sb)
        self.nav_items = {}

        # --- Logo
        brand = tk.Frame(nav, bg=sb)
        brand.pack(fill=tk.X, padx=18, pady=(theme.pad(22), theme.pad(20)))
        logo = tk.Canvas(brand, width=38, height=38, bg=sb, highlightthickness=0, bd=0)
        logo.pack(side=tk.LEFT)
        logo.create_oval(1, 1, 37, 37, fill=theme.c('accent'), outline=theme.c('accent'))
        logo.create_text(19, 19, text='IT', fill='#ffffff', font=(theme.family, 12, 'bold'))
        texts = tk.Frame(brand, bg=sb)
        texts.pack(side=tk.LEFT, padx=(12, 0))
        tk.Label(texts, text='Investment', bg=sb, fg='#ffffff', font=F(13, 'bold'),
                 anchor='w').pack(anchor='w')
        tk.Label(texts, text='Tracker', bg=sb, fg=theme.c('sidebar_muted'), font=F(10),
                 anchor='w').pack(anchor='w')

        # --- Bas de la barre (packé en premier pour réserver sa place)
        tk.Label(nav, text='Prototype', bg=sb, fg=theme.c('sidebar_muted'),
                 font=F(9)).pack(side=tk.BOTTOM, anchor='w', padx=20, pady=(4, 14))
        self.price_status_label = tk.Label(nav, text=self.price_status, bg=sb,
                                           fg=theme.c('sidebar_muted'), font=F(9), anchor='w')
        self.price_status_label.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=(0, 8))
        self._make_item(nav, SETTINGS_PAGE, 'Options', icon='⚙', side=tk.BOTTOM)
        tk.Frame(nav, bg=theme.c('sidebar_hover'), height=1).pack(
            side=tk.BOTTOM, fill=tk.X, padx=18, pady=(0, 8))

        # --- Menu
        self._section_label(nav, 'MENU')
        self._make_item(nav, DEFAULT_PAGE, 'Accueil', icon='⌂')

        # --- Suivi du patrimoine
        self._section_label(nav, 'SUIVI')
        for key, label, icon in TRACKING_PAGES:
            self._make_item(nav, key, label, icon=icon)

        # --- Portefeuilles
        self._section_label(nav, 'PORTEFEUILLES', action=self._go_create)
        self.portfolio_frame = tk.Frame(nav, bg=sb)
        self.portfolio_frame.pack(fill=tk.X)
        portfolios = self.portfolio_order
        if not portfolios:
            tk.Label(self.portfolio_frame, text='Aucun portefeuille', bg=sb,
                     fg=theme.c('sidebar_muted'), font=F(10), anchor='w').pack(
                fill=tk.X, padx=22, pady=6)
        for name in portfolios:
            self._make_item(self.portfolio_frame, name, display_name(name),
                            dot_color=theme.tag_color(name), draggable=True)

        self.update_nav_button_colors(self.current_name)

    # compatibilité avec l'ancien nom
    create_nav_buttons = build_sidebar

    def _section_label(self, parent, text: str, action=None):
        sb = theme.c('sidebar')
        row = tk.Frame(parent, bg=sb)
        row.pack(fill=tk.X, padx=(20, 14), pady=(theme.pad(14), theme.pad(6)))
        tk.Label(row, text=text, bg=sb, fg=theme.c('sidebar_muted'),
                 font=F(9, 'bold')).pack(side=tk.LEFT)
        if action:
            plus = tk.Label(row, text='＋', bg=sb, fg=theme.c('sidebar_muted'),
                            font=F(12, 'bold'), cursor='hand2')
            plus.pack(side=tk.RIGHT)
            plus.bind('<Enter>', lambda e: plus.config(fg='#ffffff'))
            plus.bind('<Leave>', lambda e: plus.config(fg=theme.c('sidebar_muted')))
            plus.bind('<Button-1>', lambda e: action())

    def _make_item(self, parent, key: str, text: str, icon: str = None,
                   dot_color: str = None, draggable: bool = False, side=None):
        sb = theme.c('sidebar')
        row = tk.Frame(parent, bg=sb, cursor='hand2')
        bar = tk.Frame(row, bg=sb, width=3)
        bar.pack(side=tk.LEFT, fill=tk.Y)
        inner = tk.Frame(row, bg=sb, cursor='hand2')
        inner.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(16, 10), pady=theme.pad(9))
        if dot_color:
            mark = tk.Label(inner, text='●', fg=dot_color, bg=sb, font=F(9), cursor='hand2')
        else:
            mark = tk.Label(inner, text=icon or '', fg=theme.c('sidebar_muted'), bg=sb,
                            font=F(13), width=2, cursor='hand2')
        mark.pack(side=tk.LEFT, padx=(0, 10))
        shown = text if len(text) <= 24 else text[:23] + '…'
        name_lbl = tk.Label(inner, text=shown, fg=theme.c('sidebar_text'), bg=sb,
                            font=F(11), anchor='w', cursor='hand2')
        name_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        if side:
            row.pack(side=side, fill=tk.X)
        else:
            row.pack(fill=tk.X)

        item = {'row': row, 'bar': bar, 'inner': inner, 'mark': mark, 'label': name_lbl,
                'icon_item': dot_color is None, 'hover': False}
        self.nav_items[key] = item

        for w in (row, bar, inner, mark, name_lbl):
            w.bind('<Enter>', lambda e, k=key: self._hover(k, True))
            w.bind('<Leave>', lambda e, k=key: self._hover(k, False))
            w.bind('<ButtonPress-1>', lambda e, k=key: self._press(e, k, draggable))
            w.bind('<B1-Motion>', lambda e, k=key: self._motion(e, k, draggable))
            w.bind('<ButtonRelease-1>', lambda e, k=key: self._release(e, k, draggable))
        return item

    def _style_item(self, key: str):
        item = self.nav_items.get(key)
        if not item:
            return
        active = key == self.current_name
        if active:
            bg, fg, bar = theme.c('sidebar_active'), '#ffffff', theme.c('accent')
        elif item['hover']:
            bg, fg, bar = theme.c('sidebar_hover'), '#ffffff', theme.c('sidebar_hover')
        else:
            bg, fg, bar = theme.c('sidebar'), theme.c('sidebar_text'), theme.c('sidebar')
        for w in (item['row'], item['inner'], item['mark'], item['label']):
            w.config(bg=bg)
        item['bar'].config(bg=bar)
        item['label'].config(fg=fg, font=F(11, 'bold' if active else 'normal'))
        if item['icon_item']:
            item['mark'].config(fg=theme.c('accent_text') if active else theme.c('sidebar_muted'))

    def _hover(self, key: str, inside: bool):
        if key in self.nav_items:
            self.nav_items[key]['hover'] = inside
            self._style_item(key)

    def update_nav_button_colors(self, active_page: str = None):
        """Met à jour le style des éléments de la barre latérale"""
        self.current_name = active_page
        for key in list(self.nav_items):
            self._style_item(key)

    def _go_create(self):
        """Bouton « + » : ouvre l'accueil et place le curseur dans le champ de création"""
        self.load_page(DEFAULT_PAGE)
        page = self.pages.get(DEFAULT_PAGE)
        if page and hasattr(page, 'focus_create'):
            page.focus_create()

    # ------------------------------------------------------------------
    # Clic et drag & drop (portefeuilles uniquement)
    # ------------------------------------------------------------------
    def _press(self, event, key: str, draggable: bool):
        self._drag = {'key': key, 'y0': event.y_root, 'moved': False,
                      'order': self.page_order.copy()}

    def _motion(self, event, key: str, draggable: bool):
        drag = self._drag
        if not draggable or not drag or drag['key'] != key:
            return
        if not drag['moved'] and abs(event.y_root - drag['y0']) < DRAG_THRESHOLD:
            return
        drag['moved'] = True

        ordered = self.portfolio_order
        for other in ordered:
            if other == key or other not in self.nav_items:
                continue
            row = self.nav_items[other]['row']
            top, height = row.winfo_rooty(), row.winfo_height()
            if top <= event.y_root < top + height:
                new_list = ordered.copy()
                target = new_list.index(other)
                new_list.remove(key)
                new_list.insert(target, key)
                self._apply_portfolio_order(new_list)
                self._repack_portfolios()
                break

    def _release(self, event, key: str, draggable: bool):
        drag, self._drag = self._drag, None
        if not drag or drag['key'] != key:
            return
        if drag['moved']:
            if self.page_order != drag['order']:
                save_page_order(self.page_order)
        else:
            inside = (0 <= event.x_root - self.nav_items[key]['row'].winfo_rootx()
                      < self.nav_items[key]['row'].winfo_width())
            if inside:
                self.load_page(key)

    def _apply_portfolio_order(self, new_portfolios: List[str]):
        """Réinjecte le nouvel ordre des portefeuilles dans page_order (home inclus)"""
        order = self.page_order.copy()
        slots = [i for i, p in enumerate(order) if p not in RESERVED_PAGES]
        for slot, name in zip(slots, new_portfolios):
            order[slot] = name
        self.page_order = order

    def _repack_portfolios(self):
        for name in self.portfolio_order:
            if name in self.nav_items:
                self.nav_items[name]['row'].pack_forget()
        for name in self.portfolio_order:
            if name in self.nav_items:
                self.nav_items[name]['row'].pack(fill=tk.X)

    def reorder_buttons(self):
        self._repack_portfolios()

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------
    def _create_page(self, page_name: str) -> BasePage:
        if page_name == DEFAULT_PAGE:
            from app.Ui.home import HomePage
            return HomePage(self.content_frame, page_manager=self)
        if page_name == SETTINGS_PAGE:
            from app.Ui.options import OptionsPage
            return OptionsPage(self.content_frame, page_manager=self)
        if page_name == NETWORTH_PAGE:
            from app.Ui.networth_page import NetWorthPage
            return NetWorthPage(self.content_frame, page_manager=self)
        if page_name == BUDGET_PAGE:
            from app.Ui.budget_page import BudgetPage
            return BudgetPage(self.content_frame, page_manager=self)
        if page_name == LIABILITIES_PAGE:
            from app.Ui.liabilities_page import LiabilitiesPage
            return LiabilitiesPage(self.content_frame, page_manager=self)
        if page_name == GOALS_PAGE:
            from app.Ui.goals_page import GoalsPage
            return GoalsPage(self.content_frame, page_manager=self)
        if page_name == CALCULATORS_PAGE:
            from app.Ui.calculators_page import CalculatorsPage
            return CalculatorsPage(self.content_frame, page_manager=self)
        return TemplatePage(self.content_frame, page_name, page_manager=self)

    def load_page(self, page_name: str):
        """Charge et affiche une page spécifique"""
        if self.current_page:
            self.current_page.hide()

        if page_name not in self.pages:
            self.pages[page_name] = self._create_page(page_name)

        self.pages[page_name].show()
        self.current_page = self.pages[page_name]
        self.update_nav_button_colors(page_name)

    # ------------------------------------------------------------------
    # Prix de marché (au démarrage et à la demande)
    # ------------------------------------------------------------------
    def _set_price_status(self, text: str):
        self.price_status = text
        try:
            if self.price_status_label is not None:
                self.price_status_label.config(text=text)
        except tk.TclError:
            pass
        for page in self.pages.values():
            if hasattr(page, 'set_price_status'):
                page.set_price_status(text)

    def refresh_prices(self, manual: bool = False):
        """
        Actualise en arrière-plan les prix, les taux de change et l'historique des cours,
        puis enregistre l'instantané du jour et réaffiche la page courante.
        (Les fichiers JSON ne sont lus que par ce fil principal ; le fil secondaire ne fait que du réseau.)
        """
        if self._refresh_handle is not None and not self._refresh_handle.done:
            return
        base = theme.s['default_currency']
        requests = collect_price_requests()
        fx_pairs = [(c, base) for c in all_currencies() if c != base]
        start = earliest_date()
        symbols = history_symbols(base, theme.s['benchmark']) if start else set()
        if manual and not requests and not fx_pairs and not symbols:
            toast(self.root, "Rien à actualiser : aucun actif coté ni devise étrangère", 'info')
        self._set_price_status("Actualisation des prix…")

        outer = RefreshHandle()
        self._refresh_handle = outer

        def worker():
            try:
                prices_handle = price_service.refresh(requests, fx_pairs=fx_pairs)
                outer.ok, outer.total = prices_handle.ok, prices_handle.total
                outer.failed, outer.error = list(prices_handle.failed), prices_handle.error
                outer.history_failed = []
                if symbols and start:
                    hist_handle = market_history.refresh(symbols, start)
                    outer.history_failed = list(hist_handle.failed)
            except Exception as e:     # ne jamais laisser le fil mourir sans signaler la fin
                outer.error = str(e)
            outer.done = True

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(200, lambda: self._poll_refresh(manual))

    def _poll_refresh(self, manual: bool):
        handle = self._refresh_handle
        if handle is None:
            return
        try:
            if not handle.done:
                self.root.after(200, lambda: self._poll_refresh(manual))
                return
            self._set_price_status(price_service.status_text())
            if handle.error:
                toast(self.root, handle.error, 'error', 5000)
            elif handle.failed:
                names = ", ".join(f.split(' :')[0] for f in handle.failed[:4])
                if handle.ok == 0:
                    toast(self.root, f"Aucun prix récupéré ({names}). Derniers prix connus conservés.",
                          'error', 5000)
                else:
                    toast(self.root, f"{handle.ok}/{handle.total} prix mis à jour. Échec : {names}",
                          'info', 5000)
            elif manual:
                extra = getattr(handle, 'history_failed', [])
                suffix = f" (historique incomplet : {len(extra)} symbole(s))" if extra else ''
                toast(self.root, f"{handle.ok} prix mis à jour{suffix}", 'success')
            # instantané du jour du patrimoine (ignoré s'il est partiel et qu'un complet existe)
            try:
                take_snapshot(compute_networth(theme.s['default_currency']))
            except Exception as e:
                print(f"Instantané du patrimoine impossible : {e}")
            if self.current_page is not None:
                self.current_page.on_show()
        except tk.TclError:
            pass  # fenêtre fermée pendant l'actualisation

    def reload_from_disk(self):
        """Relit toutes les données (après un import) et repart de l'accueil"""
        for page in list(self.pages.values()):
            page.frame.destroy()
        self.pages.clear()
        self.current_page = None
        self.available_pages = self.load_available_pages()
        self.ensure_home_page()
        self.page_order = self.load_page_order()
        self.build_sidebar()
        self.load_page(DEFAULT_PAGE)
        self.refresh_prices()

    def refresh_theme(self):
        """Reconstruit la barre latérale et toutes les pages déjà chargées"""
        self.build_sidebar()
        for page in self.pages.values():
            page.rebuild()

    def add_new_page(self, page_name: str) -> bool:
        """Ajoute un nouveau portefeuille, l'affiche dans la barre latérale et l'ouvre"""
        if page_name in RESERVED_PAGES:
            return False
        if add_page(page_name):
            if page_name not in self.available_pages:
                self.available_pages.append(page_name)
            if page_name not in self.page_order:
                self.page_order.append(page_name)
            self.build_sidebar()
            self.load_page(page_name)
            save_page_order(self.page_order)
            return True
        return False

    def remove_page(self, page_name: str) -> bool:
        """
        Supprime un portefeuille de la liste.

        NOTE: Les données de la page NE SONT PAS supprimées du dossier data/
        pour éviter la perte accidentelle de données.
        """
        if page_name in RESERVED_PAGES or page_name not in self.available_pages:
            return False

        if remove_page(page_name):
            self.available_pages.remove(page_name)
            if page_name in self.page_order:
                self.page_order.remove(page_name)
            save_page_order(self.page_order)

            was_current = self.current_name == page_name
            page = self.pages.pop(page_name, None)
            if page:
                if page is self.current_page:
                    self.current_page = None
                page.frame.destroy()

            self.build_sidebar()
            if was_current:
                self.load_page(DEFAULT_PAGE)
            return True
        return False


def create_page_manager(root: tk.Tk, nav_frame: tk.Frame, content_frame: tk.Frame) -> PageManager:
    """
    Crée un PageManager

    Args:
        root: Fenêtre Tkinter principale
        nav_frame: Frame de la barre latérale
        content_frame: Frame pour le contenu des pages
    """
    return PageManager(root, nav_frame, content_frame)
