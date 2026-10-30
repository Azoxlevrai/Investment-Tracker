#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Historique des cours (clôtures journalières) avec cache disque : data/history_cache.json

Sert à reconstituer l'évolution passée du patrimoine à partir des ordres, et à comparer
le portefeuille à un indice. Les symboles de change s'écrivent comme sur Yahoo : EURUSD=X.
"""

from bisect import bisect_right
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

from app.backend.prices import RefreshHandle
from app.utils.json_utils import read_json_file, write_json_file

CACHE_FILE = 'history_cache.json'
_SUBUNITS = {'GBp': ('GBP', 0.01), 'GBX': ('GBP', 0.01)}


class MarketHistory:
    def __init__(self):
        self.data: Dict[str, dict] = {}
        self._index: Dict[str, Tuple[List[int], List[float]]] = {}
        cached = read_json_file(CACHE_FILE)
        if isinstance(cached, dict):
            self.data = cached

    # ------------------------------------------------------------------
    def _arrays(self, symbol: str) -> Tuple[List[int], List[float]]:
        if symbol not in self._index:
            series = (self.data.get(symbol) or {}).get('series') or []
            ordinals, values = [], []
            for iso, value in series:
                try:
                    ordinals.append(date.fromisoformat(iso).toordinal())
                    values.append(float(value))
                except (ValueError, TypeError):
                    continue
            self._index[symbol] = (ordinals, values)
        return self._index[symbol]

    def has(self, symbol: str) -> bool:
        return bool(self._arrays(symbol)[0])

    def currency(self, symbol: str) -> Optional[str]:
        cur = (self.data.get(symbol) or {}).get('currency')
        return _SUBUNITS[cur][0] if cur in _SUBUNITS else cur

    def close_at(self, symbol: str, on: date) -> Optional[float]:
        """Dernière clôture connue à la date donnée (devise de cotation, sous-unités converties)"""
        ordinals, values = self._arrays(symbol)
        if not ordinals:
            return None
        i = bisect_right(ordinals, on.toordinal()) - 1
        if i < 0:
            return None
        cur = (self.data.get(symbol) or {}).get('currency')
        factor = _SUBUNITS[cur][1] if cur in _SUBUNITS else 1.0
        return values[i] * factor

    def fx_at(self, from_cur: str, to_cur: str, on: date, latest_rate=None) -> Optional[float]:
        """Taux de change à une date (historique Yahoo, sinon dernier taux connu)"""
        if not from_cur or not to_cur or from_cur == to_cur:
            return 1.0
        direct = self.close_at(f"{from_cur}{to_cur}=X", on)
        if direct:
            return direct
        inverse = self.close_at(f"{to_cur}{from_cur}=X", on)
        if inverse:
            return 1.0 / inverse
        return latest_rate(from_cur, to_cur) if latest_rate else None

    # ------------------------------------------------------------------
    def needs_refresh(self, symbol: str, start: date) -> bool:
        entry = self.data.get(symbol)
        if not entry or not entry.get('series'):
            return True
        if entry.get('start', '9999') > start.isoformat():
            return True
        return entry.get('fetched') != date.today().isoformat()

    def refresh(self, symbols: Iterable[str], start: date,
                handle: Optional[RefreshHandle] = None) -> RefreshHandle:
        """Télécharge les historiques manquants ou périmés (bloquant, à lancer dans un thread)"""
        handle = handle or RefreshHandle()
        wanted = list(dict.fromkeys(s for s in symbols if s))
        todo = [s for s in wanted if self.needs_refresh(s, start)]
        handle.total = len(todo)
        if not todo:
            handle.done = True
            return handle
        try:
            from Market.yfinance import get_price_history
            fetch_from = (start - timedelta(days=10)).isoformat()
            results = get_price_history(todo, fetch_from)
            # repli : une paire de change absente est cherchée dans l'autre sens (EURUSD=X <-> USDEUR=X)
            retry = {f"{s[3:6]}{s[0:3]}=X": s for s in todo
                     if s.endswith('=X') and len(s) == 8 and (results.get(s) or {}).get('error')}
            if retry:
                for inv, original in retry.items():
                    r = get_price_history([inv], fetch_from).get(inv) or {}
                    if r.get('series'):
                        results[inv] = r
                        todo.append(inv)
                        results[original] = {'series': [[d, 1.0 / v] for d, v in r['series']],
                                             'currency': None}
            for symbol in todo:
                r = results.get(symbol) or {}
                if r.get('error') or not r.get('series'):
                    handle.failed.append(f"{symbol} : {r.get('error', 'historique introuvable')}")
                    continue
                self.data[symbol] = {
                    'start': fetch_from, 'fetched': date.today().isoformat(),
                    'currency': r.get('currency'), 'series': r['series'],
                }
                self._index.pop(symbol, None)
                handle.ok += 1
            if handle.ok:
                write_json_file(CACHE_FILE, self.data)
        except Exception as e:
            handle.error = str(e)
        handle.done = True
        return handle


market_history = MarketHistory()
