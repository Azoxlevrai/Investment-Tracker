#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prix de marché : récupération (via Market/yfinance.py), cache disque et conversion de devise

- Les derniers prix sont gardés dans data/prices_cache.json : au démarrage l'application
  affiche tout de suite les derniers prix connus, puis les met à jour en arrière-plan.
- Si la devise de cotation d'un ticker diffère de la devise de l'actif, le prix est converti
  avec un taux de change (ex: EURUSD=X). Sans taux, le prix est considéré comme indisponible
  plutôt que faux.
- La récupération se fait dans un thread : l'interface interroge le RefreshHandle.
"""

import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

from app.utils.json_utils import read_json_file, write_json_file

CACHE_FILE = 'prices_cache.json'

# Devises cotées en sous-unité : (devise réelle, facteur)
_SUBUNITS = {'GBp': ('GBP', 0.01), 'GBX': ('GBP', 0.01)}


@dataclass
class PriceInfo:
    price: float                       # prix dans la devise de l'actif
    timestamp: Optional[str] = None
    previous_close: Optional[float] = None


@dataclass
class RefreshHandle:
    """Suivi d'une actualisation (lu par l'interface)"""
    done: bool = False
    ok: int = 0
    total: int = 0
    failed: List[str] = field(default_factory=list)   # "TICKER : raison"
    error: Optional[str] = None


class PriceService:
    def __init__(self):
        self._lock = threading.Lock()
        self.quotes: Dict[str, dict] = {}
        self.fx: Dict[str, float] = {}
        self.updated_at: Optional[str] = None
        self._load()

    # ------------------------------------------------------------------
    # Cache disque
    # ------------------------------------------------------------------
    def _load(self):
        data = read_json_file(CACHE_FILE)
        if isinstance(data, dict):
            self.quotes = data.get('quotes') or {}
            self.fx = data.get('fx') or {}
            self.updated_at = data.get('updated_at')

    def _save(self):
        write_json_file(CACHE_FILE, {
            'updated_at': self.updated_at, 'quotes': self.quotes, 'fx': self.fx,
        })

    # ------------------------------------------------------------------
    # Lecture
    # ------------------------------------------------------------------
    def _rate(self, from_cur: str, to_cur: str) -> Optional[float]:
        if from_cur == to_cur:
            return 1.0
        direct = self.fx.get(f"{from_cur}{to_cur}")
        if direct:
            return direct
        inverse = self.fx.get(f"{to_cur}{from_cur}")
        if inverse:
            return 1.0 / inverse
        return None

    def price_for(self, ticker: Optional[str], currency: str) -> Optional[PriceInfo]:
        """Dernier prix connu d'un ticker, exprimé dans la devise de l'actif (ou None)"""
        if not ticker:
            return None
        quote = self.quotes.get(ticker.strip())
        if not quote or not quote.get('price'):
            return None
        quote_cur = quote.get('currency') or currency
        rate = self._rate(quote_cur, currency)
        if rate is None:
            return None
        prev = quote.get('previous_close')
        return PriceInfo(
            price=quote['price'] * rate,
            timestamp=quote.get('timestamp'),
            previous_close=(prev * rate) if prev else None,
        )

    def convert(self, amount: float, from_cur: str, to_cur: str) -> Optional[float]:
        """Montant converti avec le dernier taux connu (None si aucun taux n'est connu)"""
        if not from_cur or not to_cur or from_cur == to_cur:
            return amount
        rate = self._rate(from_cur, to_cur)
        return amount * rate if rate is not None else None

    def status_text(self) -> str:
        if not self.updated_at:
            return "Prix : jamais actualisés"
        try:
            dt = datetime.fromisoformat(self.updated_at)
            return "Prix : " + dt.strftime("%d/%m %H:%M")
        except ValueError:
            return "Prix : actualisés"

    # ------------------------------------------------------------------
    # Actualisation
    # ------------------------------------------------------------------
    def refresh(self, requests: Iterable[Tuple[str, str]], handle: Optional[RefreshHandle] = None,
                fx_pairs: Iterable[Tuple[str, str]] = ()) -> RefreshHandle:
        """
        Met à jour les prix (bloquant).

        Args:
            requests: couples (ticker, devise de l'actif)
            fx_pairs: couples (devise, devise de base) à convertir en plus (patrimoine consolidé)
        """
        handle = handle or RefreshHandle()
        pairs = [(t.strip(), (c or 'USD')) for t, c in requests if t and t.strip()]
        tickers = list(dict.fromkeys(t for t, _ in pairs))
        extra_fx = [f"{a}{b}" for a, b in fx_pairs if a and b and a != b]
        handle.total = len(tickers)
        if not tickers and not extra_fx:
            handle.done = True
            return handle

        try:
            from Market.yfinance import get_last_prices
        except Exception as e:  # yfinance non installé, module introuvable...
            handle.error = f"Module de prix indisponible : {e}"
            handle.done = True
            return handle

        try:
            results = get_last_prices(tickers) if tickers else {}
            new_quotes = dict(self.quotes)
            for ticker in tickers:
                r = results.get(ticker) or {}
                if r.get('error') or not r.get('price'):
                    handle.failed.append(f"{ticker} : {r.get('error', 'prix introuvable')}")
                    continue
                price, cur = r['price'], r.get('currency')
                prev = r.get('previous_close')
                if cur in _SUBUNITS:
                    cur, factor = _SUBUNITS[cur]
                    price *= factor
                    prev = prev * factor if prev else prev
                new_quotes[ticker] = {
                    'price': price, 'previous_close': prev, 'currency': cur,
                    'timestamp': r.get('timestamp') or datetime.now().isoformat(),
                }
                handle.ok += 1

            # Taux de change nécessaires (cotation dans une autre devise que l'actif)
            needed = []
            for ticker, asset_cur in pairs:
                q = new_quotes.get(ticker)
                quote_cur = (q or {}).get('currency')
                if q and quote_cur and quote_cur != asset_cur:
                    needed.append(f"{quote_cur}{asset_cur}")
            needed = list(dict.fromkeys(needed + extra_fx))
            new_fx = dict(self.fx)
            if needed:
                fx_results = get_last_prices([f"{p}=X" for p in needed])
                failed_pairs = []
                for pair in needed:
                    r = fx_results.get(f"{pair}=X") or {}
                    if r.get('price'):
                        new_fx[pair] = r['price']
                    else:
                        failed_pairs.append((pair, r.get('error', 'taux introuvable')))
                # repli : certaines paires n'existent que dans l'autre sens (le taux inverse est déduit)
                if failed_pairs:
                    inverse = {f"{p[3:]}{p[:3]}": (p, err) for p, err in failed_pairs}
                    inv_results = get_last_prices([f"{p}=X" for p in inverse])
                    for inv_pair, (pair, err) in inverse.items():
                        r = inv_results.get(f"{inv_pair}=X") or {}
                        if r.get('price'):
                            new_fx[inv_pair] = r['price']
                        else:
                            handle.failed.append(f"{pair} (change) : {err}")

            with self._lock:
                self.quotes, self.fx = new_quotes, new_fx
                if handle.ok or (extra_fx and not handle.error):
                    self.updated_at = datetime.now().isoformat(timespec='seconds')
                self._save()
        except Exception as e:
            handle.error = str(e)
        handle.done = True
        return handle

    def refresh_async(self, requests: Iterable[Tuple[str, str]],
                      fx_pairs: Iterable[Tuple[str, str]] = ()) -> RefreshHandle:
        """Lance l'actualisation dans un thread ; l'appelant surveille handle.done"""
        handle = RefreshHandle()
        pairs, fx = list(requests), list(fx_pairs)
        thread = threading.Thread(target=self.refresh, args=(pairs, handle, fx), daemon=True)
        thread.start()
        return handle


# Instance unique partagée par toute l'application
prices = PriceService()
