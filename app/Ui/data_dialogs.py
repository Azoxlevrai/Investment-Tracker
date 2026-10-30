#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Export / import des données en CSV, avec chiffrement optionnel

- ExportDialog : un seul fichier CSV (une ligne par ordre), chiffré ou non ; code aléatoire de
                 5 mots ou code choisi
- ImportDialog : réimporte un export (CSV ou chiffré) en fusionnant ou en remplaçant
"""

import os
import tkinter as tk
from tkinter import filedialog
from typing import Dict, Optional

from app.Ui.asset_dialogs import FormError, add_fields, clear_errors, read_text, show_error
from app.Ui.theme import theme
from app.Ui.widgets import Button, Card, Modal, Segmented, Switch, TextInput, lbl, toast
from app.backend import data_io
from app.utils.crypto import (
    CryptoUnavailable, WrongPassphrase, custom_passphrase_problem, generate_passphrase,
    passphrase_bits,
)

WORDS_IN_CODE = 5


# ----------------------------------------------------------------------
# Export
# ----------------------------------------------------------------------
class ExportDialog:
    def __init__(self, widget, base_currency: str = ''):
        self.widget, self.base = widget, base_currency
        self.encrypt = True
        self.mode = 'random'
        self.code = generate_passphrase(WORDS_IN_CODE)
        self.inputs: Dict[str, TextInput] = {}
        surface = theme.c('surface')

        self.modal = Modal(widget, "Exporter mes données", "Un seul fichier CSV, avec chiffrement optionnel",
                           width=640, scrollable=True)
        body = self.modal.body

        row = tk.Frame(body, bg=surface)
        row.pack(fill=tk.X, pady=(0, theme.pad(10)))
        Switch(row, True, self._on_encrypt).pack(side=tk.LEFT)
        texts = tk.Frame(row, bg=surface)
        texts.pack(side=tk.LEFT, padx=12)
        lbl(texts, "Chiffrer le fichier", 12, 'bold').pack(anchor='w')
        lbl(texts, "Recommandé : le CSV contient tout votre patrimoine.", 10, color='text_muted').pack(anchor='w')

        self.options = tk.Frame(body, bg=surface)
        self.options.pack(fill=tk.X)
        self._build_options()

        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=300, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.export_button = Button(self.modal.footer, "Exporter…", self._export, variant='primary')
        self.export_button.pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open()

    # ------------------------------------------------------------------
    def _on_encrypt(self, value: bool):
        self.encrypt = value
        self._build_options()
        self.modal.fit()

    def _build_options(self):
        for w in self.options.winfo_children():
            w.destroy()
        self.inputs = {}
        surface = theme.c('surface')
        if not self.encrypt:
            card = Card(self.options, padding=14, bg=theme.c('danger_soft'), border=theme.c('danger'))
            card.pack(fill=tk.X, pady=(6, 0))
            lbl(card.body, "⚠  Le fichier sera lisible par n'importe qui qui le trouve (cloud, mail, clé USB…).",
                11, color='danger', wraplength=520, justify='left').pack(anchor='w')
            return

        lbl(self.options, "Code de déchiffrement", 10, 'bold', 'text_muted').pack(anchor='w', pady=(6, 4))
        Segmented(self.options, [('random', f"Code aléatoire ({WORDS_IN_CODE} mots)"), ('custom', "Mon propre code")],
                  self.mode, self._on_mode).pack(anchor='w', pady=(0, theme.pad(12)))
        if self.mode == 'random':
            card = Card(self.options, padding=16, bg=theme.c('surface_alt'))
            card.pack(fill=tk.X)
            self.code_label = lbl(card.body, self.code, 17, 'bold', 'accent_text', wraplength=520, justify='left')
            self.code_label.pack(anchor='w')
            lbl(card.body, f"Force ≈ {passphrase_bits(WORDS_IN_CODE):.0f} bits (tirage cryptographique) : "
                           "impossible à deviner en pratique.", 10, color='text_muted').pack(anchor='w', pady=(6, 10))
            buttons = tk.Frame(card.body, bg=card.card_bg)
            buttons.pack(anchor='w')
            Button(buttons, "Copier", self._copy, variant='secondary', size='sm').pack(side=tk.LEFT, padx=(0, 8))
            Button(buttons, "Nouveau code", self._new_code, variant='secondary', size='sm').pack(side=tk.LEFT)
            row = tk.Frame(self.options, bg=surface)
            row.pack(fill=tk.X, pady=(theme.pad(12), 0))
            self.noted = Switch(row, False)
            self.noted.pack(side=tk.LEFT)
            texts = tk.Frame(row, bg=surface)
            texts.pack(side=tk.LEFT, padx=12)
            lbl(texts, "J'ai noté ce code", 11, 'bold').pack(anchor='w')
            lbl(texts, "Il n'est enregistré nulle part : sans lui, le fichier est irrécupérable.", 10,
                color='text_muted').pack(anchor='w')
        else:
            add_fields(self.options, [('code', "Votre code (8 caractères minimum)", True, '', '')],
                       self.inputs, self._export)
            add_fields(self.options, [('confirm', "Confirmer le code", True, '', '')],
                       self.inputs, self._export)
            for field in self.inputs.values():
                field.set_show('•')
            lbl(self.options, "Astuce : une phrase de plusieurs mots est plus solide qu'un mot compliqué. "
                              "Le code n'est enregistré nulle part.", 10, color='text_muted',
                wraplength=540, justify='left').pack(anchor='w')

    def _on_mode(self, key: str):
        self.mode = key
        self._build_options()
        self.modal.fit()

    def _new_code(self):
        self.code = generate_passphrase(WORDS_IN_CODE)
        self.code_label.config(text=self.code)
        self.noted.value = False
        self.noted._draw()

    def _copy(self):
        self.widget.clipboard_clear()
        self.widget.clipboard_append(self.code)
        toast(self.widget, "Code copié dans le presse-papiers", 'info')

    # ------------------------------------------------------------------
    def _passphrase(self) -> Optional[str]:
        if not self.encrypt:
            return None
        if self.mode == 'random':
            if not self.noted.value:
                raise FormError("Cochez « J'ai noté ce code » avant d'exporter.")
            return self.code
        code = self.inputs['code'].get()
        problem = custom_passphrase_problem(code)
        if problem:
            raise FormError(problem, 'code', self.inputs)
        if code != self.inputs['confirm'].get():
            raise FormError("Les deux codes ne sont pas identiques.", 'confirm', self.inputs)
        return code

    def _export(self):
        clear_errors(self.inputs)
        self.error.config(text='')
        try:
            passphrase = self._passphrase()
        except FormError as e:
            show_error(self.error, e)
            return
        path = filedialog.asksaveasfilename(
            parent=self.widget.winfo_toplevel(), title="Enregistrer l'export",
            initialfile=data_io.suggested_filename(bool(passphrase)),
            defaultextension='.enc' if passphrase else '.csv',
            filetypes=[("Export chiffré", "*.enc")] if passphrase else [("Fichier CSV", "*.csv")])
        if not path:
            return
        try:
            blob = data_io.export_bytes(passphrase, self.base)
            with open(path, 'wb') as f:
                f.write(blob)
        except CryptoUnavailable as e:
            self.error.config(text=str(e))
            return
        except OSError as e:
            self.error.config(text=f"Impossible d'écrire le fichier : {e}")
            return
        self.modal.close()
        toast(self.widget, f"Export {'chiffré ' if passphrase else ''}enregistré : {os.path.basename(path)}",
              'success', 4500)


# ----------------------------------------------------------------------
# Import
# ----------------------------------------------------------------------
class ImportDialog:
    def __init__(self, widget, page_manager=None, path: Optional[str] = None):
        self.widget, self.page_manager = widget, page_manager
        self.root = widget.winfo_toplevel()      # le widget peut disparaître pendant le rechargement
        path = path or filedialog.askopenfilename(
            parent=widget.winfo_toplevel(), title="Choisir un export à importer",
            filetypes=[("Exports Investment Tracker", "*.csv *.enc"), ("Tous les fichiers", "*.*")])
        if not path:
            return
        try:
            with open(path, 'rb') as f:
                self.blob = f.read()
        except OSError as e:
            toast(widget, f"Lecture impossible : {e}", 'error')
            return
        self.path = path
        self.encrypted = data_io.needs_passphrase(self.blob)
        self.mode = 'merge'
        self.parsed: Optional[data_io.ImportData] = None
        self.inputs: Dict[str, TextInput] = {}
        surface = theme.c('surface')

        self.modal = Modal(widget, "Importer des données", os.path.basename(path), width=620, scrollable=True)
        body = self.modal.body
        if self.encrypted:
            add_fields(body, [('code', "Code de déchiffrement", True, '', '')], self.inputs, self._next)
            self.inputs['code'].set_show('•')
            row = tk.Frame(body, bg=surface)
            row.pack(fill=tk.X, pady=(0, theme.pad(12)))
            Switch(row, False, lambda v: self.inputs['code'].set_show('' if v else '•')).pack(side=tk.LEFT)
            lbl(row, "Afficher le code", 11).pack(side=tk.LEFT, padx=10)
        lbl(body, "Mode d'import", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        Segmented(body, [('merge', "Fusionner"), ('replace', "Remplacer tout")], self.mode,
                  self._on_mode).pack(anchor='w')
        self.mode_hint = lbl(body, '', 10, color='text_muted', wraplength=540, justify='left')
        self.mode_hint.pack(anchor='w', pady=(6, theme.pad(10)))
        self._on_mode(self.mode)
        self.preview = lbl(body, '', 11, 'bold', wraplength=540, justify='left')
        self.preview.pack(anchor='w')

        self.error = lbl(self.modal.footer, '', 10, color='danger', wraplength=330, justify='left')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.action = Button(self.modal.footer, "Vérifier le fichier", self._next,
                             variant='primary')
        self.action.pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        self.modal.open(focus=self.inputs['code'].entry if self.encrypted else None)

    def _on_mode(self, key: str):
        self.mode = key
        self.mode_hint.config(text={
            'merge': "Ajoute ce qui manque (portefeuilles, actifs, ordres, revenus, dettes…) sans modifier "
                     "l'existant : les éléments déjà présents sont ignorés.",
            'replace': "Remplace tout par le contenu du fichier. Une sauvegarde automatique (zip dans "
                       "data/backups) est créée juste avant.",
        }[key])
        if self.parsed is not None:        # le mode change : on redemande la confirmation
            self.parsed = None
            self.action.config(text="Vérifier le fichier")
            self.preview.config(text='')

    def _next(self):
        self.error.config(text='')
        clear_errors(self.inputs)
        if self.parsed is None:
            self._check()
        else:
            self._apply()

    def _check(self):
        try:
            code = read_text(self.inputs, 'code') if self.encrypted else None
            if self.encrypted and not code:
                raise FormError("Saisissez le code de déchiffrement.", 'code', self.inputs)
            self.parsed = data_io.parse_export(self.blob, code)
        except FormError as e:
            show_error(self.error, e)
            return
        except WrongPassphrase as e:
            self.error.config(text=str(e))
            if 'code' in self.inputs:
                self.inputs['code'].mark_error(True)
            return
        except CryptoUnavailable as e:
            self.error.config(text=str(e))
            return
        except (data_io.ImportError_, ValueError) as e:
            self.error.config(text=str(e))
            return
        counts = ", ".join(f"{n} {label}" for label, n in self.parsed.counts.items() if n)
        self.preview.config(text=f"Contenu du fichier : {counts or 'vide'}.")
        self.action.config(text="Remplacer mes données" if self.mode == 'replace' else "Fusionner")
        self.modal.fit()

    def _apply(self):
        try:
            result = data_io.apply_import(self.parsed, self.mode)
        except OSError as e:
            self.error.config(text=f"Écriture impossible : {e}")
            return
        self.modal.close()
        if self.page_manager:
            self.page_manager.reload_from_disk()
        added = result['added']
        summary = ", ".join(f"{n} {label}" for label, n in added.items() if n) or "rien de nouveau"
        suffix = "  (sauvegarde créée)" if result.get('backup') else ''
        toast(self.root, f"Import terminé : {summary}{suffix}", 'success', 5000)
