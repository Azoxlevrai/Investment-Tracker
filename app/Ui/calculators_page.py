#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Page Calculateur - calculatrices et simulateurs financiers, avec enregistrement des simulations

À gauche, le catalogue classé par thème ; à droite, le formulaire (le résultat se met à jour pendant
la saisie), les indicateurs, la courbe et le tableau. Les calculs peuvent être enregistrés puis rouverts.
"""

import threading
import tkinter as tk
from datetime import datetime
from tkinter import ttk
from typing import Dict, List, Optional

from app.Ui.base_page import BasePage
from app.Ui.charts import LineChart
from app.Ui.theme import theme
from app.Ui.widgets import (
    Badge, Button, Card, F, Modal, ScrollFrame, Segmented, TextInput, confirm, lbl, toast,
)
from app.backend.calculators import (
    CALCULATORS, CATEGORIES, CalcError, Calculator, Field, Metric, Result, default_raw, get_calculator,
    parse_values, run, run_action,
)
from app.utils import (
    create_calculation, delete_calculation, get_calculations, upsert_calculation,
)

DEBOUNCE_MS = 350
COLOR_KEYS = {'accent': 'accent', 'success': 'success', 'warning': 'warning', 'danger': 'danger',
              'muted': 'text_faint'}


def format_metric(m: Metric, base: str) -> str:
    v = m.value
    if v is None or v == '':
        return '—'
    if m.fmt == 'money':
        return theme.money(v, base)
    if m.fmt == 'pct':
        return theme.pct(v, 2, signed=False)
    if m.fmt == 'number':
        return theme.number(v, 2)
    if m.fmt == 'years':
        return f"{v:.1f} ans".replace('.', ',')
    if m.fmt == 'multiple':
        return f"× {v:.2f}".replace('.', ',')
    return str(v)


def format_cell(value, fmt: str, base: str) -> str:
    if value is None:
        return '—'
    if fmt == 'money':
        return theme.money(value, base)
    if fmt == 'pct':
        return theme.pct(value, 2, signed=False)
    return str(value)


class CalculatorsPage(BasePage):
    def __init__(self, parent_frame: tk.Frame, page_manager=None):
        self.page_manager = page_manager
        self._view = 'calc'                      # 'calc' ou 'saved'
        self._calc_id = 'loan'
        self._raw: Dict[str, str] = {}
        self._loaded_id: Optional[str] = None    # calcul enregistré actuellement ouvert
        self._inputs: Dict[str, TextInput] = {}
        self._text_widgets: Dict[str, tk.Text] = {}
        self._after_id = None
        self._busy = False
        super().__init__(parent_frame)
        self.build()

    # ------------------------------------------------------------------
    def on_show(self):
        self.rebuild()

    @property
    def calc(self) -> Calculator:
        return get_calculator(self._calc_id) or CALCULATORS[0]

    def build(self):
        bg = theme.c('bg')
        self.base = theme.s['default_currency']
        self.scroll = ScrollFrame(self.frame, max_width=1500)
        self.scroll.pack(fill=tk.BOTH, expand=True)
        page = tk.Frame(self.scroll.inner, bg=bg)
        page.pack(fill=tk.X, padx=theme.pad(36), pady=theme.pad(28))

        head = tk.Frame(page, bg=bg)
        head.pack(fill=tk.X)
        left = tk.Frame(head, bg=bg)
        left.pack(side=tk.LEFT)
        lbl(left, "Calculateur", 28, 'bold').pack(anchor='w')
        lbl(left, f"Calculatrices et simulateurs financiers, en {self.base}", 12, color='text_muted').pack(anchor='w')
        saved = get_calculations()
        Segmented(head, [('calc', "Calculateurs"), ('saved', f"Mes calculs ({len(saved)})")], self._view,
                  self._on_view).pack(side=tk.RIGHT, anchor='n')

        if self._view == 'saved':
            self._build_saved(page, saved)
            return
        if not self._raw:
            self._raw = default_raw(self.calc)

        body = tk.Frame(page, bg=bg)
        body.pack(fill=tk.X, pady=(theme.pad(20), 0))
        body.grid_columnconfigure(1, weight=1)
        self._build_catalog(body).grid(row=0, column=0, sticky='nsw', padx=(0, 16))
        self.main = tk.Frame(body, bg=bg)
        self.main.grid(row=0, column=1, sticky='nsew')
        self._build_form(self.main)
        self.result_holder = tk.Frame(self.main, bg=bg)
        self.result_holder.pack(fill=tk.X, pady=(theme.pad(14), 0))
        if self.calc.slow:
            lbl(self.result_holder, "Cliquez sur « Lancer l'analyse » : les données sont téléchargées depuis Yahoo.",
                11, color='text_muted').pack(anchor='w', pady=10)
        else:
            self._compute()

    def _on_view(self, key: str):
        self._view = key
        self.rebuild()

    # ------------------------------------------------------------------
    # Catalogue
    # ------------------------------------------------------------------
    def _build_catalog(self, parent) -> Card:
        card = Card(parent, padding=14)
        card.configure(width=290)
        body = card.body
        for category in CATEGORIES:
            lbl(body, category.upper(), 9, 'bold', 'text_muted').pack(anchor='w', pady=(theme.pad(10), 4))
            for calc in [c for c in CALCULATORS if c.category == category]:
                active = calc.id == self._calc_id
                item = tk.Label(body, text=calc.name, anchor='w', cursor='hand2', width=30,
                                bg=theme.c('accent_soft') if active else card.card_bg,
                                fg=theme.c('accent_text') if active else theme.c('text'),
                                font=F(11, 'bold' if active else 'normal'), padx=10, pady=theme.pad(6))
                item.pack(fill=tk.X)
                item.bind('<Button-1>', lambda e, c=calc.id: self._select(c))
                if not active:
                    item.bind('<Enter>', lambda e, w=item: w.config(bg=theme.c('surface_alt')))
                    item.bind('<Leave>', lambda e, w=item, b=card.card_bg: w.config(bg=b))
        return card

    def _select(self, calc_id: str):
        self._calc_id = calc_id
        self._raw = {}
        self._loaded_id = None
        self.rebuild()

    # ------------------------------------------------------------------
    # Formulaire
    # ------------------------------------------------------------------
    def _build_form(self, parent):
        calc = self.calc
        card = Card(parent, padding=22)
        card.pack(fill=tk.X)
        body, surface = card.body, card.card_bg
        title = tk.Frame(body, bg=surface)
        title.pack(fill=tk.X)
        lbl(title, calc.name, 18, 'bold').pack(side=tk.LEFT)
        if self._loaded_id:
            saved = next((s for s in get_calculations() if s['id'] == self._loaded_id), None)
            if saved:
                Badge(title, f"Enregistré : {saved['name']}", 'success').pack(side=tk.LEFT, padx=12)
        lbl(body, calc.summary, 11, color='text_muted', wraplength=820, justify='left').pack(
            anchor='w', pady=(4, theme.pad(14)))

        self._inputs, self._text_widgets = {}, {}
        grid = tk.Frame(body, bg=surface)
        grid.pack(fill=tk.X)
        grid.grid_columnconfigure(0, weight=1, uniform='f')
        grid.grid_columnconfigure(1, weight=1, uniform='f')
        row = col = 0
        for f in calc.fields:
            if f.group:
                if col != 0:
                    row, col = row + 1, 0
                lbl(grid, f.group, 12, 'bold', bg=surface).grid(row=row, column=0, columnspan=2, sticky='w',
                                                                 pady=(theme.pad(8), theme.pad(8)))
                row += 1
            wide = f.kind == 'multiline' or (f.kind == 'choice' and len(f.options) > 2)
            if wide and col != 0:
                row, col = row + 1, 0
            cell = tk.Frame(grid, bg=surface)
            cell.grid(row=row, column=col, columnspan=2 if wide else 1, sticky='ew',
                      padx=(0, 8) if col == 0 and not wide else (8, 0) if col == 1 else 0,
                      pady=(0, theme.pad(12)))
            self._field_widget(cell, f)
            if wide:
                row, col = row + 1, 0
            else:
                col += 1
                if col == 2:
                    row, col = row + 1, 0

        bar = tk.Frame(body, bg=surface)
        bar.pack(fill=tk.X, pady=(theme.pad(6), 0))
        for action_id, label in calc.actions:
            Button(bar, label, lambda a=action_id: self._run_action(a), variant='secondary').pack(
                side=tk.LEFT, padx=(0, 8))
        if calc.slow:
            Button(bar, "Lancer l'analyse", self._compute, variant='primary').pack(side=tk.LEFT, padx=(0, 8))
        self.status = lbl(bar, '', 10, color='text_muted', bg=surface)
        self.status.pack(side=tk.LEFT, padx=8)
        Button(bar, "Réinitialiser", self._reset, variant='ghost').pack(side=tk.RIGHT)
        Button(bar, "Enregistrer ce calcul…", self._save, variant='secondary').pack(side=tk.RIGHT, padx=(0, 8))

    def _field_widget(self, parent, f: Field):
        surface = parent.cget('bg')
        label = f.label + (' *' if f.required and f.kind not in ('choice',) else '')
        lbl(parent, label, 10, 'bold', 'text_muted', bg=surface).pack(anchor='w', pady=(0, 4))
        value = self._raw.get(f.key, '' if f.default is None else str(f.default))

        if f.kind == 'choice':
            options = f.options
            if len(options) <= 3 and sum(len(label) for _, label in options) < 70:
                Segmented(parent, options, value if value in dict(options) else options[0][0],
                          lambda key, k=f.key: self._set_choice(k, key)).pack(anchor='w')
            else:
                combo = ttk.Combobox(parent, values=[label for _, label in options], state='readonly', font=F(11))
                keys = [k for k, _ in options]
                combo.current(keys.index(value) if value in keys else 0)
                combo.pack(fill=tk.X)
                combo.bind('<<ComboboxSelected>>', lambda e, c=combo, k=f.key, ks=keys: self._set_choice(k, ks[c.current()]))
        elif f.kind == 'multiline':
            box = tk.Frame(parent, bg=theme.c('input_bg'), highlightthickness=1,
                           highlightbackground=theme.c('border'))
            box.pack(fill=tk.X)
            text = tk.Text(box, height=7, bd=0, relief='flat', bg=theme.c('input_bg'), fg=theme.c('text'),
                           insertbackground=theme.c('text'), font=F(11), highlightthickness=0, padx=10, pady=8)
            text.pack(fill=tk.X)
            text.insert('1.0', value)
            text.bind('<KeyRelease>', lambda e: self._schedule())
            self._text_widgets[f.key] = text
        else:
            row = tk.Frame(parent, bg=surface)
            row.pack(fill=tk.X)
            suffix = self.base if f.kind == 'money' and not f.suffix else f.suffix
            if suffix:
                lbl(row, suffix, 10, color='text_muted', bg=surface, width=7, anchor='w').pack(side=tk.RIGHT, padx=(8, 0))
            inp = TextInput(row, value=value, on_change=lambda t: self._schedule(),
                            on_commit=lambda t: self._schedule())
            inp.pack(side=tk.LEFT, fill=tk.X, expand=True)
            self._inputs[f.key] = inp
        if f.help:
            lbl(parent, f.help, 9, color='text_faint', bg=surface, wraplength=380, justify='left').pack(anchor='w', pady=(3, 0))

    def _set_choice(self, key: str, value: str):
        self._raw = self._collect()
        self._raw[key] = value
        calc = self.calc
        if calc.preset_field == key and calc.presets.get(self._preset_name(value), None):
            for k, v in calc.presets[self._preset_name(value)].items():
                self._raw[k] = str(v).replace('.', ',') if isinstance(v, float) else str(v)
        self.rebuild()

    def _preset_name(self, value: str) -> str:
        return value

    def _collect(self) -> Dict[str, str]:
        raw = dict(self._raw)
        for key, inp in self._inputs.items():
            raw[key] = inp.get()
        for key, widget in self._text_widgets.items():
            raw[key] = widget.get('1.0', 'end').strip()
        return raw

    def _reset(self):
        self._raw = default_raw(self.calc)
        self._loaded_id = None
        self.rebuild()

    # ------------------------------------------------------------------
    # Calcul
    # ------------------------------------------------------------------
    def _schedule(self):
        if self.calc.slow:
            return
        if self._after_id is not None:
            self.frame.after_cancel(self._after_id)
        self._after_id = self.frame.after(DEBOUNCE_MS, self._compute)

    def _compute(self):
        self._after_id = None
        self._raw = self._collect()
        calc = self.calc
        if calc.slow:
            self._compute_async()
            return
        result, errors, message = run(calc, self._raw)
        self._show(result, errors, message)

    def _compute_async(self):
        if self._busy:
            return
        self._busy = True
        self.status.config(text="Calcul en cours…")
        raw, calc = dict(self._raw), self.calc
        box: Dict[str, object] = {}

        def work():
            box['out'] = run(calc, raw)

        threading.Thread(target=work, daemon=True).start()

        def poll():
            try:
                if 'out' not in box:
                    self.frame.after(200, poll)
                    return
                self._busy = False
                if self.calc is calc:
                    self.status.config(text='')
                    self._show(*box['out'])
            except tk.TclError:
                self._busy = False

        self.frame.after(200, poll)

    def _show(self, result: Optional[Result], errors: Dict[str, str], message: Optional[str]):
        for key, inp in self._inputs.items():
            inp.mark_error(key in errors)
        for w in self.result_holder.winfo_children():
            w.destroy()
        self._last_result = result
        if result is None:
            detail = ", ".join(f"{self._label(k)} ({v})" for k, v in errors.items())
            lbl(self.result_holder, (message or "Calcul impossible.") + (f"  {detail}" if detail else ''),
                11, color='danger', wraplength=900, justify='left').pack(anchor='w', pady=8)
            self.status.config(text='')
            return
        self._render_result(result)

    def _label(self, key: str) -> str:
        return next((f.label for f in self.calc.fields if f.key == key), key)

    # ------------------------------------------------------------------
    def _render_result(self, r: Result):
        holder, base = self.result_holder, self.base
        card = Card(holder, padding=22)
        card.pack(fill=tk.X)
        body, surface = card.body, card.card_bg
        lbl(body, "Résultat", 16, 'bold').pack(anchor='w', pady=(0, 12))
        grid = tk.Frame(body, bg=surface)
        grid.pack(fill=tk.X)
        columns = 3
        for i in range(columns):
            grid.grid_columnconfigure(i, weight=1, uniform='m')
        for idx, m in enumerate(r.metrics):
            cell = tk.Frame(grid, bg=surface)
            cell.grid(row=idx // columns, column=idx % columns, sticky='nw', padx=(0, 14), pady=(0, theme.pad(14)))
            color = {'good': 'success', 'bad': 'danger'}.get(m.tone, 'text')
            lbl(cell, m.label.upper(), 9, 'bold', 'text_muted', bg=surface).pack(anchor='w')
            lbl(cell, format_metric(m, base), 20 if m.big else 15, 'bold', color, bg=surface).pack(anchor='w', pady=(2, 0))
            if m.sub:
                lbl(cell, m.sub, 10, color='text_muted', bg=surface, wraplength=260, justify='left').pack(anchor='w')

        if r.series:
            lbl(body, "Évolution", 14, 'bold').pack(anchor='w', pady=(theme.pad(10), 6))
            chart = LineChart(body, height=280)
            chart.pack(fill=tk.X)
            chart.set_data([{'name': s['name'], 'color': theme.c(COLOR_KEYS.get(s.get('color', 'accent'), 'accent')),
                             'width': s.get('width', 2), 'points': s['points']} for s in r.series], base)

        if r.table and r.table.get('rows'):
            self._render_table(body, r.table)
        for note in r.notes:
            lbl(body, "ℹ  " + note, 10, color='text_muted', bg=surface, wraplength=900, justify='left').pack(
                anchor='w', pady=(10, 0))

    def _render_table(self, parent, table: dict):
        surface, base = parent.cget('bg'), self.base
        lbl(parent, table['title'], 14, 'bold').pack(anchor='w', pady=(theme.pad(14), 6))
        headers, formats, rows = table['headers'], table['formats'], table['rows']
        frame = tk.Frame(parent, bg=surface, highlightthickness=1, highlightbackground=theme.c('border'))
        frame.pack(fill=tk.X)
        keys = [f"c{i}" for i in range(len(headers))]
        tree = ttk.Treeview(frame, columns=keys, show='headings', height=min(len(rows), 12), selectmode='none')
        for key, head, fmt in zip(keys, headers, formats):
            anchor = 'w' if fmt == 'text' else 'e'
            tree.heading(key, text=head, anchor=anchor)
            tree.column(key, anchor=anchor, stretch=True, width=120, minwidth=80)
        tree.tag_configure('odd', background=theme.c('row_alt'))
        for i, row in enumerate(rows):
            tree.insert('', tk.END, values=[format_cell(v, fmt, base) for v, fmt in zip(row, formats)],
                        tags=('odd' if i % 2 else 'even',))
        tree.pack(side=tk.LEFT, fill=tk.X, expand=True)
        if len(rows) > 12:
            vsb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview, style='Card.Vertical.TScrollbar')
            tree.configure(yscrollcommand=vsb.set)
            vsb.pack(side=tk.RIGHT, fill=tk.Y)

    # ------------------------------------------------------------------
    # Actions (boutons de la fiche)
    # ------------------------------------------------------------------
    def _run_action(self, action_id: str):
        if self._busy:
            return
        self._raw = self._collect()
        values, _ = parse_values(self.calc, self._raw)
        self._busy = True
        self.status.config(text="Chargement…")
        box: Dict[str, object] = {}

        def work():
            try:
                box['updates'] = run_action(action_id, values, self.base)
            except CalcError as e:
                box['error'] = str(e)
            except Exception as e:
                box['error'] = f"Échec : {e}"

        threading.Thread(target=work, daemon=True).start()

        def poll():
            try:
                if 'updates' not in box and 'error' not in box:
                    self.frame.after(200, poll)
                    return
                self._busy = False
                if 'error' in box:
                    self.status.config(text='')
                    toast(self.frame, str(box['error']), 'error', 4500)
                    return
                for k, v in box['updates'].items():
                    self._raw[k] = str(v).replace('.', ',')
                self.rebuild()
                toast(self.frame, "Champs mis à jour", 'info')
            except tk.TclError:
                self._busy = False

        self.frame.after(200, poll)

    # ------------------------------------------------------------------
    # Enregistrement
    # ------------------------------------------------------------------
    def _summary(self) -> List[List[str]]:
        result = getattr(self, '_last_result', None)
        if result is None:
            return []
        return [[m.label, format_metric(m, self.base)] for m in result.metrics[:4]]

    def _save(self):
        self._raw = self._collect()
        values, errors = parse_values(self.calc, self._raw)
        if errors:
            toast(self.frame, "Corrigez les champs en rouge avant d'enregistrer", 'error')
            return
        SaveDialog(self.frame, self.calc, self._raw, self._summary(), self._loaded_id, self._after_save)

    def _after_save(self, saved_id: str):
        self._loaded_id = saved_id
        self.rebuild()

    # ------------------------------------------------------------------
    # Calculs enregistrés
    # ------------------------------------------------------------------
    def _build_saved(self, page, saved: List[dict]):
        bg = theme.c('bg')
        lbl(page, "Mes calculs et simulations", 16, 'bold').pack(anchor='w', pady=(theme.pad(20), theme.pad(10)))
        if not saved:
            card = Card(page, padding=40)
            card.pack(fill=tk.X)
            lbl(card.body, "Aucun calcul enregistré", 16, 'bold', anchor='center').pack(fill=tk.X)
            lbl(card.body, "Dans un calculateur, cliquez sur « Enregistrer ce calcul… » pour le retrouver ici "
                           "avec ses valeurs.", 11, color='text_muted', anchor='center').pack(pady=(6, 14))
            Button(card.body, "Ouvrir les calculateurs", lambda: self._on_view('calc'), variant='primary').pack()
            return
        for item in saved:
            calc = get_calculator(item.get('calculator_id', ''))
            card = Card(page, padding=18)
            card.pack(fill=tk.X, pady=(0, theme.pad(10)))
            body, surface = card.body, card.card_bg
            top = tk.Frame(body, bg=surface)
            top.pack(fill=tk.X)
            titles = tk.Frame(top, bg=surface)
            titles.pack(side=tk.LEFT)
            line = tk.Frame(titles, bg=surface)
            line.pack(anchor='w')
            lbl(line, item.get('name', ''), 15, 'bold').pack(side=tk.LEFT)
            Badge(line, calc.name if calc else "Calculateur supprimé", 'accent_text' if calc else 'danger').pack(
                side=tk.LEFT, padx=10)
            try:
                when = datetime.fromisoformat(item.get('updated_at', '')).strftime('%d/%m/%Y %H:%M')
            except ValueError:
                when = ''
            lbl(titles, f"modifié le {when}", 10, color='text_muted').pack(anchor='w', pady=(2, 0))
            actions = tk.Frame(top, bg=surface)
            actions.pack(side=tk.RIGHT)
            if calc:
                Button(actions, "Ouvrir", lambda i=item: self._open(i), variant='primary', size='sm').pack(
                    side=tk.LEFT, padx=(0, 6))
            Button(actions, "Renommer", lambda i=item: RenameDialog(self.frame, i, self.rebuild),
                   variant='secondary', size='sm').pack(side=tk.LEFT, padx=(0, 6))
            Button(actions, "✕", lambda i=item: self._delete(i), variant='danger_ghost', size='sm').pack(side=tk.LEFT)
            summary = item.get('summary') or []
            if summary:
                row = tk.Frame(body, bg=surface)
                row.pack(fill=tk.X, pady=(12, 0))
                for label, value in summary:
                    cell = tk.Frame(row, bg=surface)
                    cell.pack(side=tk.LEFT, padx=(0, 28))
                    lbl(cell, label.upper(), 9, 'bold', 'text_muted', bg=surface).pack(anchor='w')
                    lbl(cell, theme.s['hide_amounts'] and any(c.isdigit() for c in value) and '••••••' or value,
                        13, 'bold', bg=surface).pack(anchor='w')

    def _open(self, item: dict):
        calc = get_calculator(item.get('calculator_id', ''))
        if not calc:
            return
        self._calc_id = calc.id
        self._raw = {**default_raw(calc), **{k: str(v) for k, v in (item.get('values') or {}).items()}}
        self._loaded_id = item['id']
        self._view = 'calc'
        self.rebuild()

    def _delete(self, item: dict):
        confirm(self.frame, "Supprimer le calcul", f"Supprimer « {item.get('name', '')} » ?",
                confirm_text="Supprimer", danger=True, on_confirm=lambda: self._do_delete(item))

    def _do_delete(self, item: dict):
        delete_calculation(item['id'])
        if self._loaded_id == item['id']:
            self._loaded_id = None
        self.rebuild()
        toast(self.frame, "Calcul supprimé", 'info')


class SaveDialog:
    def __init__(self, widget, calc: Calculator, raw: Dict[str, str], summary: List[List[str]],
                 loaded_id: Optional[str], on_saved):
        self.widget, self.calc, self.raw, self.summary, self.on_saved = widget, calc, raw, summary, on_saved
        self.existing = next((s for s in get_calculations() if s['id'] == loaded_id), None) if loaded_id else None
        default = self.existing['name'] if self.existing else f"{calc.name} — {datetime.now().strftime('%d/%m/%Y')}"
        self.modal = Modal(widget, "Enregistrer ce calcul", calc.name, width=540)
        lbl(self.modal.body, "Nom *", 10, 'bold', 'text_muted').pack(anchor='w', pady=(0, 4))
        self.name = TextInput(self.modal.body, value=default)
        self.name.pack(fill=tk.X)
        self.name.entry.bind('<Return>', lambda e: self._save(update=bool(self.existing)), add='+')
        self.error = lbl(self.modal.footer, '', 10, color='danger')
        self.error.pack(side=tk.LEFT, fill=tk.X, expand=True)
        if self.existing:
            Button(self.modal.footer, "Mettre à jour", lambda: self._save(True), variant='primary').pack(side=tk.RIGHT)
            Button(self.modal.footer, "Enregistrer une copie", lambda: self._save(False),
                   variant='secondary').pack(side=tk.RIGHT, padx=(0, 10))
        else:
            Button(self.modal.footer, "Enregistrer", lambda: self._save(False), variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='ghost').pack(side=tk.RIGHT, padx=(0, 6))
        self.modal.open(focus=self.name.entry)

    def _save(self, update: bool):
        name = self.name.get().strip()
        if not name:
            self.error.config(text="Donnez un nom au calcul.")
            return
        if update and self.existing:
            item = dict(self.existing, name=name, values=dict(self.raw), summary=self.summary)
        else:
            item = create_calculation(self.calc.id, name, self.raw, self.summary)
        upsert_calculation(item)
        self.modal.close()
        toast(self.widget, f"« {name} » enregistré", 'success')
        self.on_saved(item['id'])


class RenameDialog:
    def __init__(self, widget, item: dict, on_saved):
        self.item, self.on_saved = item, on_saved
        self.modal = Modal(widget, "Renommer le calcul", width=500)
        self.name = TextInput(self.modal.body, value=item.get('name', ''))
        self.name.pack(fill=tk.X)
        self.name.entry.bind('<Return>', lambda e: self._save(), add='+')
        Button(self.modal.footer, "Enregistrer", self._save, variant='primary').pack(side=tk.RIGHT)
        Button(self.modal.footer, "Annuler", self.modal.close, variant='ghost').pack(side=tk.RIGHT, padx=(0, 6))
        self.modal.open(focus=self.name.entry)

    def _save(self):
        name = self.name.get().strip()
        if not name:
            return
        upsert_calculation(dict(self.item, name=name))
        self.modal.close()
        self.on_saved()
