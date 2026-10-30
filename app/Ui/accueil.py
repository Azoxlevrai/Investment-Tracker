#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Point d'entrée de l'UI - Lance l'application
"""

import sys
import time
import tkinter as tk
from app.Ui.theme import theme
from app.Ui.widgets import F
from app.Ui.uiutils import PageManager, create_page_manager, SIDEBAR_WIDTH


class AppNavigation:
    """Fenêtre principale : barre de titre, barre latérale et zone de contenu"""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.x_offset = 0
        self.y_offset = 0
        self.page_manager = None

        # Thème : charger les options, détecter les polices, styliser ttk
        theme.init_fonts(root)
        theme.apply_ttk(root)

        self.setup_window()
        self.create_title_bar()
        self.create_main_layout()

        # Le PageManager gère la barre latérale et les pages
        self.page_manager = create_page_manager(root, self.nav_frame, self.content_frame)

        # Reconstruire l'interface quand une option d'affichage change
        theme.add_listener(lambda: self.root.after_idle(self.apply_theme))

        # Windows : afficher la fenêtre dans Alt+Tab et la barre des tâches
        self._minimized = False
        self._minimized_at = 0.0
        self.root.after(80, self.set_appwindow)
        self.root.bind('<Map>', self._on_map, add='+')

        # Prix de marché : actualisation en arrière-plan au démarrage
        self.root.after(600, self.page_manager.refresh_prices)

    # ------------------------------------------------------------------
    # Fenêtre
    # ------------------------------------------------------------------
    def setup_window(self):
        """Configure la fenêtre principale"""
        self.root.title("Investment Tracker")
        self.root.resizable(True, True)
        self.root.minsize(1240, 720)

        # Supprimer la barre de titre par défaut
        self.root.overrideredirect(True)
        self.root.configure(bg=theme.c('bg'))
        self.center_window()

    def center_window(self):
        """Centre la fenêtre sur l'écran (1920x1080 maximum)"""
        self.root.update_idletasks()
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        window_width = min(1920, screen_width)
        window_height = min(1080, screen_height - 48)

        x = (screen_width - window_width) // 2
        y = max(0, (screen_height - window_height) // 2)
        self.root.geometry(f"{window_width}x{window_height}+{x}+{y}")

    def apply_theme(self):
        """Applique le thème courant à toute l'interface"""
        theme.apply_ttk(self.root)
        self.root.configure(bg=theme.c('bg'))
        self.body.configure(bg=theme.c('bg'))
        self.content_frame.configure(bg=theme.c('bg'))
        self.fill_title_bar()
        if self.page_manager:
            self.page_manager.refresh_theme()

    # ------------------------------------------------------------------
    # Barre de titre personnalisée
    # ------------------------------------------------------------------
    def create_title_bar(self):
        """Crée la barre de titre personnalisée"""
        self.title_bar = tk.Frame(self.root, bg=theme.c('titlebar'), height=38)
        self.title_bar.pack(fill=tk.X, side=tk.TOP)
        self.title_bar.pack_propagate(False)
        self.fill_title_bar()

    def fill_title_bar(self):
        bar = self.title_bar
        bg = theme.c('titlebar')
        for child in bar.winfo_children():
            child.destroy()
        bar.configure(bg=bg)

        # Titre
        title_label = tk.Label(bar, text="Investment Tracker", bg=bg,
                               fg=theme.c('titlebar_text'), font=F(10, 'bold'))
        title_label.pack(side=tk.LEFT, padx=16)

        # Boutons de la fenêtre
        self._window_button(bar, '✕', self.close_window, hover='#e81123', size=11)
        self._window_button(bar, '□', self.maximize_window, hover='#2d3548', size=11)
        self._window_button(bar, '—', self.minimize_window, hover='#2d3548', size=11)

        # Déplacement de la fenêtre + double-clic pour agrandir
        for w in (bar, title_label):
            w.bind('<Button-1>', self.start_move)
            w.bind('<B1-Motion>', self.on_move)
            w.bind('<Double-Button-1>', lambda e: self.maximize_window())

    def _window_button(self, parent, text, command, hover, size=11):
        bg = theme.c('titlebar')
        btn = tk.Label(parent, text=text, bg=bg, fg=theme.c('titlebar_text'),
                       font=F(size, 'bold'), width=5, cursor='hand2')
        btn.pack(side=tk.RIGHT, fill=tk.Y)
        btn.bind('<Enter>', lambda e: btn.config(bg=hover, fg='#ffffff'))
        btn.bind('<Leave>', lambda e: btn.config(bg=bg, fg=theme.c('titlebar_text')))
        btn.bind('<Button-1>', lambda e: command())
        return btn

    def start_move(self, event):
        """Début du déplacement de la fenêtre"""
        self.x_offset = event.x
        self.y_offset = event.y

    def on_move(self, event):
        """Déplacement de la fenêtre"""
        x = event.x_root - self.x_offset
        y = event.y_root - self.y_offset
        self.root.geometry(f"+{x}+{y}")

    def set_appwindow(self):
        """
        Une fenêtre sans bordure (overrideredirect) n'apparaît ni dans Alt+Tab ni dans la barre
        des tâches de Windows. On lui donne le style « fenêtre d'application » pour corriger ça.
        """
        if sys.platform != 'win32':
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            self.root.update_idletasks()
            hwnd = user32.GetParent(self.root.winfo_id())
            GWL_EXSTYLE, WS_EX_APPWINDOW, WS_EX_TOOLWINDOW = -20, 0x00040000, 0x00000080
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, (style & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW)
            # Windows ne relit le style qu'au réaffichage de la fenêtre
            self.root.withdraw()
            self.root.after(10, self.root.deiconify)
        except Exception as e:
            print(f"Impossible d'afficher la fenêtre dans Alt+Tab : {e}")

    def minimize_window(self):
        """Minimise la fenêtre (sous Windows, il faut retirer temporairement overrideredirect)"""
        if sys.platform == 'win32':
            self.root.update_idletasks()
            self.root.overrideredirect(False)
            self._minimized = True
            self._minimized_at = time.time()
            self.root.iconify()
        else:
            self.root.iconify()

    def _on_map(self, event):
        """Restauration depuis la barre des tâches : on remet la fenêtre sans bordure"""
        if event.widget is not self.root or not self._minimized:
            return
        if time.time() - self._minimized_at < 0.4:   # ignore le Map provoqué par la minimisation
            return
        self._minimized = False
        self.root.update_idletasks()
        self.root.overrideredirect(True)
        self.set_appwindow()

    def maximize_window(self):
        """Maximise/Restaure la fenêtre"""
        if self.root.attributes('-fullscreen'):
            self.root.attributes('-fullscreen', False)
            self.center_window()
        else:
            self.root.attributes('-fullscreen', True)

    def close_window(self):
        """Fermer la fenêtre"""
        self.root.quit()
        self.root.destroy()

    # ------------------------------------------------------------------
    # Layout principal
    # ------------------------------------------------------------------
    def create_main_layout(self):
        """Barre latérale à gauche, contenu des pages à droite"""
        self.body = tk.Frame(self.root, bg=theme.c('bg'))
        self.body.pack(fill=tk.BOTH, expand=True)

        # Barre latérale (remplie par le PageManager)
        self.nav_frame = tk.Frame(self.body, bg=theme.c('sidebar'), width=SIDEBAR_WIDTH)
        self.nav_frame.pack(side=tk.LEFT, fill=tk.Y)
        self.nav_frame.pack_propagate(False)

        # Contenu des pages
        self.content_frame = tk.Frame(self.body, bg=theme.c('bg'))
        self.content_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)


def run_app(root: tk.Tk):
    """Lance l'application avec la navigation"""
    return AppNavigation(root)
