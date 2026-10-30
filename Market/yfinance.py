#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module pour récupérer les statistiques des actifs financiers via l'API yfinance

Utilisation :
    from Market.yfinance import get_asset_stats
    stats = get_asset_stats("AAPL")  # Récupère les stats pour Apple
    stats = get_asset_stats("MSFT")  # Récupère les stats pour Microsoft
    stats = get_asset_stats(["AAPL", "MSFT", "GOOGL"])  # Plusieurs actifs
"""

import yfinance as yf
from typing import Union, List, Dict, Any
from datetime import datetime, timedelta
import warnings
from concurrent.futures import ThreadPoolExecutor

# Supprimer les warnings de yfinance
warnings.filterwarnings('ignore', category=UserWarning)


def get_asset_stats(
    symbols: Union[str, List[str]],
    period: str = "1d",
    interval: str = "1m"
) -> Union[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Récupère les statistiques d'un ou plusieurs actifs financiers via yfinance.
    
    Args:
        symbols: Symbole(s) de l'actif (ex: "AAPL", "MSFT") ou liste de symboles
        period: Période pour les données ("1d", "5d", "1mo", "3mo", "1y", "5y", "max")
        interval: Intervalle de temps ("1m", "5m", "15m", "30m", "60m", "90m", "1h", "1d", "5d", "1wk", "1mo", "3mo")
    
    Returns:
        Dictionnaire contenant les statistiques pour un symbole unique,
        ou liste de dictionnaires pour plusieurs symboles.
        
        Chaque dictionnaire contient :
        - symbol: Symbole de l'actif
        - name: Nom complet de l'entreprise
        - current_price: Prix actuel
        - previous_close: Prix de clôture précédent
        - open_price: Prix d'ouverture
        - day_high: Plus haut de la journée
        - day_low: Plus bas de la journée
        - volume: Volume échangé
        - market_cap: Capitalisation boursière
        - pe_ratio: Ratio P/E
        - dividend_yield: Rendement du dividende
        - fifty_two_week_high: Plus haut sur 52 semaines
        - fifty_two_week_low: Plus bas sur 52 semaines
        - currency: Devise
        - exchange: Marché boursier
        - timestamp: Horodatage des données
        - change: Variation absolue
        - change_percent: Variation en pourcentage
    
    Raises:
        ValueError: Si le symbole est invalide ou si yfinance ne trouve pas les données
        Exception: En cas d'erreur de connexion ou de traitement
    """
    try:
        # Convertir en liste si c'est un seul symbole
        single_symbol = False
        if isinstance(symbols, str):
            symbols = [symbols]
            single_symbol = True
        
        # Récupérer les tickers
        tickers = yf.Tickers(symbols)
        
        results = []
        
        for symbol in symbols:
            try:
                # Récupérer l'historique pour obtenir le prix actuel
                ticker = yf.Ticker(symbol)
                hist = ticker.history(period=period, interval=interval)
                
                if hist.empty:
                    raise ValueError(f"Aucune donnée trouvée pour {symbol}")
                
                # Récupérer les infos du ticker
                info = ticker.info
                
                # Calculer les statistiques
                stats = {
                    "symbol": symbol,
                    "name": info.get("longName", info.get("shortName", symbol)),
                    "current_price": round(hist['Close'].iloc[-1], 2) if not hist.empty else None,
                    "previous_close": round(info.get("regularMarketPreviousClose", info.get("previousClose")), 2) if info.get("regularMarketPreviousClose") or info.get("previousClose") else None,
                    "open_price": round(hist['Open'].iloc[-1], 2) if not hist.empty else None,
                    "day_high": round(hist['High'].iloc[-1], 2) if not hist.empty else None,
                    "day_low": round(hist['Low'].iloc[-1], 2) if not hist.empty else None,
                    "volume": hist['Volume'].iloc[-1] if not hist.empty else None,
                    "market_cap": info.get("marketCap", info.get("marketCapitalization")),
                    "pe_ratio": info.get("trailingPE", info.get("peRatio")),
                    "dividend_yield": info.get("dividendYield"),
                    "fifty_two_week_high": info.get("fiftyTwoWeekHigh"),
                    "fifty_two_week_low": info.get("fiftyTwoWeekLow"),
                    "currency": info.get("currency"),
                    "exchange": info.get("exchange"),
                    "timestamp": datetime.now().isoformat(),
                    "change": round(hist['Close'].iloc[-1] - hist['Open'].iloc[-1], 2) if not hist.empty and len(hist) > 0 else None,
                    "change_percent": round(((hist['Close'].iloc[-1] - hist['Open'].iloc[-1]) / hist['Open'].iloc[-1] * 100), 2) if not hist.empty and len(hist) > 0 and hist['Open'].iloc[-1] != 0 else None
                }
                
                results.append(stats)
                
            except Exception as e:
                # Si un symbole échoue, on continue avec les autres
                results.append({
                    "symbol": symbol,
                    "error": str(e),
                    "timestamp": datetime.now().isoformat()
                })
        
        # Retourner un seul dict si un seul symbole, sinon une liste
        return results[0] if single_symbol else results
        
    except Exception as e:
        raise Exception(f"Erreur lors de la récupération des statistiques : {str(e)}")


def get_multiple_assets_stats(symbols: List[str]) -> List[Dict[str, Any]]:
    """
    Récupère les statistiques pour plusieurs actifs en une seule appel.
    
    Args:
        symbols: Liste des symboles des actifs
        
    Returns:
        Liste de dictionnaires avec les statistiques de chaque actif
    """
    return get_asset_stats(symbols)


def get_asset_info(symbol: str) -> Dict[str, Any]:
    """
    Récupère les informations détaillées d'un actif.
    
    Args:
        symbol: Symbole de l'actif
        
    Returns:
        Dictionnaire avec toutes les informations disponibles de yfinance
    """
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info
        return {
            "symbol": symbol,
            "info": info,
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        return {
            "symbol": symbol,
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        }


def get_historical_data(
    symbol: str,
    period: str = "1mo",
    interval: str = "1d"
) -> Dict[str, Any]:
    """
    Récupère les données historiques d'un actif.
    
    Args:
        symbol: Symbole de l'actif
        period: Période ("1d", "5d", "1mo", "3mo", "1y", "5y", "max")
        interval: Intervalle ("1m", "5m", "15m", "30m", "60m", "1h", "1d", "1wk", "1mo")
        
    Returns:
        Dictionnaire avec les données historiques
    """
    try:
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period=period, interval=interval)
        
        if hist.empty:
            raise ValueError(f"Aucune donnée historique trouvée pour {symbol}")
        
        return {
            "symbol": symbol,
            "historical_data": hist.to_dict(orient='records'),
            "period": period,
            "interval": interval,
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        return {
            "symbol": symbol,
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        }


# ----------------------------------------------------------------------
# Prix rapides pour le suivi de portefeuille
# ----------------------------------------------------------------------

def _clean_number(value):
    """Convertit en float, ou None si absent / NaN / infini"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _fast_field(fast_info, key):
    """Lit un champ de fast_info (objet ou dictionnaire selon la version de yfinance)"""
    try:
        return fast_info[key]
    except Exception:
        try:
            return getattr(fast_info, key)
        except Exception:
            return None


def _get_one_last_price(symbol: str) -> Dict[str, Any]:
    ticker = yf.Ticker(symbol)
    price = previous = currency = None

    # 1) fast_info : une seule requête légère
    try:
        fast = ticker.fast_info
        price = _clean_number(_fast_field(fast, "last_price"))
        previous = _clean_number(_fast_field(fast, "previous_close"))
        currency = _fast_field(fast, "currency")
    except Exception:
        pass

    # 2) repli : dernières clôtures journalières
    if price is None or price <= 0:
        hist = ticker.history(period="5d", interval="1d")
        if hist is not None and not hist.empty:
            closes = hist["Close"].dropna()
            if len(closes) > 0:
                price = float(closes.iloc[-1])
                if len(closes) > 1:
                    previous = float(closes.iloc[-2])

    if price is None or price <= 0:
        raise ValueError(f"Aucun prix trouvé pour {symbol}")

    return {
        "symbol": symbol,
        "price": price,
        "previous_close": previous,
        "currency": currency,
        "timestamp": datetime.now().isoformat(),
    }


def get_last_prices(symbols: List[str], max_workers: int = 6) -> Dict[str, Dict[str, Any]]:
    """
    Récupère le dernier prix de plusieurs symboles en parallèle (plus rapide que get_asset_stats).

    Args:
        symbols: Liste de symboles ("AAPL", "IWDA.AS", "BTC-USD", "EURUSD=X"...)
        max_workers: Nombre de requêtes simultanées

    Returns:
        dict {symbole: {"price", "previous_close", "currency", "timestamp"}}
        ou {symbole: {"error": "...", "timestamp": ...}} si un symbole échoue
    """
    unique = list(dict.fromkeys(s.strip() for s in symbols if s and s.strip()))
    if not unique:
        return {}

    def work(symbol):
        try:
            return symbol, _get_one_last_price(symbol)
        except Exception as e:
            return symbol, {"symbol": symbol, "error": str(e), "timestamp": datetime.now().isoformat()}

    with ThreadPoolExecutor(max_workers=min(max_workers, len(unique))) as pool:
        return dict(pool.map(work, unique))


def get_price_history(symbols: List[str], start: str, max_workers: int = 6) -> Dict[str, Dict[str, Any]]:
    """
    Historique des clôtures journalières (non ajustées) de plusieurs symboles, en parallèle.

    Args:
        symbols: Symboles ("AAPL", "IWDA.AS", "EURUSD=X"...)
        start: Date de début ISO "AAAA-MM-JJ"

    Returns:
        dict {symbole: {"series": [["2024-01-02", 101.2], ...], "currency": "EUR"}}
        ou {symbole: {"error": "..."}} si un symbole échoue
    """
    unique = list(dict.fromkeys(s.strip() for s in symbols if s and s.strip()))
    if not unique:
        return {}

    def work(symbol):
        try:
            ticker = yf.Ticker(symbol)
            hist = ticker.history(start=start, interval="1d", auto_adjust=False)
            if hist is None or hist.empty:
                raise ValueError(f"Aucun historique pour {symbol}")
            closes = hist["Close"].dropna()
            series = [[ts.date().isoformat(), float(v)] for ts, v in closes.items() if float(v) > 0]
            if not series:
                raise ValueError(f"Aucun historique pour {symbol}")
            currency = None
            try:
                currency = ticker.fast_info["currency"]
            except Exception:
                pass
            return symbol, {"series": series, "currency": currency}
        except Exception as e:
            return symbol, {"error": str(e)}

    with ThreadPoolExecutor(max_workers=min(max_workers, len(unique))) as pool:
        return dict(pool.map(work, unique))

