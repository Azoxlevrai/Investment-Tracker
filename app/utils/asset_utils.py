#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fonctions utilitaires pour la gestion des assets (actifs)

Ce module permet de :
- Créer un nouvel asset (action, ETF, crypto, livret, immobilier, autre) avec ses dettes
- Gérer le carnet d'ordres d'un asset (chaque ordre est daté)
- Sauvegarder et charger les assets pour chaque page
- Chaque page a son propre fichier JSON dans data/

Modèle de données (schema_version 2)
------------------------------------
On ne stocke QUE ce qui est saisi : l'identité de l'actif, son carnet d'ordres, ses dettes
et quelques paramètres (taux, loyer, valeur estimée...).
Tout ce qui est calculable (quantité détenue, PRU, valeur actuelle, P&L, rendement annualisé,
capital restant dû, etc.) est calculé à la volée par app/backend/portfolio.py et n'est jamais écrit.

Les anciens fichiers (sans schema_version) sont sauvegardés une fois dans
<page>.v1-backup.json puis ignorés : on repart de zéro, sans rien effacer.
"""

import os
import uuid
from datetime import datetime, date
from typing import Dict, List, Optional, Union, Any
from app.utils.json_utils import get_data_dir, read_json_file, write_json_file


SCHEMA_VERSION = 2

# Types d'actifs. kind :
#   market  -> coté (ticker + prix en ligne), ordres = achats/ventes de parts
#   savings -> épargne à taux (livret, fonds euros), ordres = versements/retraits
#   manual  -> valeur estimée à la main (immobilier, autre), ordres = apports/ventes
# Pour ajouter un type, il suffit d'ajouter une ligne ici.
ASSET_TYPES: Dict[str, Dict[str, str]] = {
    'stock':       {'label': 'Action',            'short': 'Action',     'kind': 'market',  'color': '#3b82f6'},
    'etf':         {'label': 'ETF / Fonds',       'short': 'ETF',        'kind': 'market',  'color': '#8b5cf6'},
    'crypto':      {'label': 'Crypto',            'short': 'Crypto',     'kind': 'market',  'color': '#f59e0b'},
    'savings':     {'label': 'Livret / Épargne',  'short': 'Épargne',    'kind': 'savings', 'color': '#10b981'},
    'cash':        {'label': 'Compte courant / Liquidités', 'short': 'Cash', 'kind': 'savings', 'color': '#64748b'},
    'real_estate': {'label': 'Immobilier',        'short': 'Immo',       'kind': 'manual',  'color': '#ec4899'},
    'bond':        {'label': 'Obligation',        'short': 'Oblig.',     'kind': 'manual',  'color': '#0ea5e9'},
    'metal':       {'label': 'Métal précieux',    'short': 'Métaux',     'kind': 'market',  'color': '#eab308'},
    'collectible': {'label': 'Objet rare / précieux', 'short': 'Objets', 'kind': 'manual',  'color': '#a855f7'},
    'other':       {'label': 'Autre actif',       'short': 'Autre',      'kind': 'manual',  'color': '#14b8a6'},
}

# Métaux précieux : les cours Yahoo (GC=F...) sont en prix par once troy ; la quantité de l'actif
# peut être saisie en grammes ou en onces. Facteur = prix par unité choisie / prix par once.
OUNCE_IN_GRAMS = 31.1034768
METAL_UNITS = {'g': ('Grammes', 1.0 / OUNCE_IN_GRAMS), 'oz': ('Onces troy', 1.0)}
METAL_TICKERS = [('GC=F', 'Or'), ('SI=F', 'Argent'), ('PL=F', 'Platine'), ('PA=F', 'Palladium')]
BOND_FREQUENCIES = {1: 'Annuel', 2: 'Semestriel', 4: 'Trimestriel'}


def metal_price_factor(asset: Dict[str, Any]) -> float:
    """Facteur à appliquer au cours par once pour obtenir le prix par unité de l'actif (1 hors métaux)"""
    if asset.get('type') != 'metal':
        return 1.0
    return METAL_UNITS.get(asset.get('unit') or 'oz', METAL_UNITS['oz'])[1]

INCOME_KINDS = {
    'dividend': 'Dividende',
    'interest': 'Intérêts',
    'rent': 'Loyer',
    'other': 'Autre revenu',
}

LOAN_KINDS = {
    'amortizing': 'Amortissable (mensualités constantes)',
    'interest_only': 'In fine / marge (intérêts seuls)',
}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def today_iso() -> str:
    return date.today().isoformat()


def asset_kind(asset: Dict[str, Any]) -> str:
    return ASSET_TYPES.get(asset.get('type', 'stock'), ASSET_TYPES['stock'])['kind']


def create_loan(
    principal: float,
    annual_rate: float,
    start_date: Optional[str] = None,
    duration_months: Optional[int] = None,
    kind: str = 'amortizing',
    insurance_monthly: float = 0.0,
    label: Optional[str] = None
) -> Dict[str, Any]:
    """
    Crée une dette rattachée à un actif (prêt immobilier, crédit, marge sur titres...)

    Args:
        principal: Montant emprunté
        annual_rate: Taux annuel en % (ex: 3.5)
        start_date: Date de début (ISO), par défaut aujourd'hui
        duration_months: Durée en mois (obligatoire pour un prêt amortissable)
        kind: 'amortizing' ou 'interest_only'
        insurance_monthly: Assurance mensuelle (montant)
        label: Nom libre (ex: "Prêt Crédit Agricole")
    """
    return {
        "id": new_id(),
        "label": label or "",
        "kind": kind,
        "principal": float(principal),
        "annual_rate": float(annual_rate),
        "start_date": start_date or today_iso(),
        "duration_months": int(duration_months) if duration_months else None,
        "insurance_monthly": float(insurance_monthly or 0.0),
    }


def create_asset(
    name: str,
    invested_value: float = 0.0,
    quantity: float = 0.0,
    currency: str = "USD",
    ticker: Optional[str] = None,
    tax_rate: Optional[float] = None,
    fees: Optional[Union[float, str]] = None,
    platform: Optional[str] = None,
    dividends: Optional[List[Dict[str, Any]]] = None,
    order_book: Optional[List[Dict[str, Any]]] = None,
    asset_type: str = "stock",
    interest_rate: Optional[float] = None,
    manual_value: Optional[float] = None,
    manual_value_date: Optional[str] = None,
    monthly_rent: Optional[float] = None,
    monthly_charges: Optional[float] = None,
    loans: Optional[List[Dict[str, Any]]] = None,
    notes: Optional[str] = None,
    face_value: Optional[float] = None,
    coupon_rate: Optional[float] = None,
    coupon_frequency: Optional[int] = None,
    maturity_date: Optional[str] = None,
    unit: Optional[str] = None
) -> Dict[str, Any]:
    """
    Crée un nouvel asset

    Args:
        name: Nom de l'actif (ex: "Apple", "Bitcoin", "Appartement Lyon")
        invested_value, quantity: conservés pour compatibilité. L'UI ne les utilise plus :
            elle passe un carnet d'ordres. Si quantity > 0 et qu'aucun carnet n'est fourni,
            un ordre d'achat initial daté d'aujourd'hui est créé à partir de ces deux valeurs.
        currency: Devise de l'actif (USD, EUR, etc.)
        ticker: Symbole boursier (ex: "AAPL", "IWDA.AS") pour les prix via yfinance
        tax_rate: Taux d'imposition à la revente, en DÉCIMAL (0.30 pour 30 %)
        fees: Frais annualisés (% en float comme 0.001, ou fixe en string comme "$5")
        platform: Plateforme utilisée (ex: "eToro", "Binance")
        dividends: Liste des dividendes reçus (create_dividend)
        order_book: Carnet d'ordres (create_order)
        asset_type: Clé de ASSET_TYPES ('stock', 'etf', 'crypto', 'savings', 'real_estate', 'other')
        interest_rate: Taux annuel en % (épargne)
        manual_value / manual_value_date: Valeur estimée à la main et sa date (immobilier, autre)
        monthly_rent / monthly_charges: Loyer et charges mensuels (immobilier)
        loans: Dettes rattachées (create_loan)
        notes: Remarques libres
        face_value / coupon_rate / coupon_frequency / maturity_date : obligation (nominal total à
            l'échéance, coupon annuel en %, coupons par an : 1, 2 ou 4, date de remboursement)
        unit: métal précieux, 'g' (grammes) ou 'oz' (onces troy)

    Returns:
        dict: L'asset complet (jamais de valeur calculée : P&L, PRU, etc.)
    """
    if asset_type not in ASSET_TYPES:
        asset_type = "other"

    orders = list(order_book or [])
    if not orders and float(quantity or 0) > 0:
        price = float(invested_value or 0) / float(quantity)
        orders = [create_order('buy', float(quantity), price, currency=currency)]

    return {
        "schema_version": SCHEMA_VERSION,
        "id": new_id(),
        "type": asset_type,
        "name": name,
        "ticker": ticker,
        "currency": currency,
        "platform": platform,
        "tax_rate": tax_rate,
        "fees": fees,
        "created_at": datetime.now().isoformat(timespec='seconds'),
        "order_book": orders,
        "dividends": dividends or [],
        "loans": loans or [],
        "interest_rate": interest_rate,
        "manual_value": manual_value,
        "manual_value_date": manual_value_date,
        "monthly_rent": monthly_rent,
        "monthly_charges": monthly_charges,
        "face_value": face_value,
        "coupon_rate": coupon_rate,
        "coupon_frequency": coupon_frequency,
        "maturity_date": maturity_date,
        "unit": unit,
        "notes": notes,
        "closed": False,
        "closed_date": None,
    }


def add_order_to_asset(
    asset: Dict[str, Any],
    order_type: str,
    quantity: float,
    price: float,
    date: Optional[str] = None,
    fees: Optional[Union[float, str]] = None,
    total_amount: Optional[float] = None,
    currency: Optional[str] = None,
    note: Optional[str] = None
) -> None:
    """
    Ajoute un ordre au carnet d'ordres d'un asset

    Args:
        asset: L'asset auquel ajouter l'ordre
        order_type: Type d'ordre ('buy' ou 'sell')
        quantity: Quantité (pour l'épargne et l'immobilier : le montant, avec price = 1)
        price: Prix par unité
        date: Date de l'ordre (format ISO), par défaut la date du jour
        fees: Frais de l'ordre (optionnel)
        total_amount: Montant total (optionnel, calculé automatiquement si non fourni)
        currency: Devise de l'ordre (optionnel, par défaut celle de l'asset)
        note: Remarque libre (optionnel)
    """
    if 'order_book' not in asset:
        asset['order_book'] = []

    order = create_order(
        order_type, quantity, price, date=date, fees=fees,
        total_amount=total_amount,
        currency=currency or asset.get('currency', 'USD'), note=note
    )
    asset['order_book'].append(order)


def get_assets_filename(page_name: str) -> str:
    """
    Retourne le nom du fichier JSON pour les assets d'une page

    Args:
        page_name: Nom de la page

    Returns:
        str: Nom du fichier JSON (ex: "stock_market.json")
    """
    # Remplacer les caractères spéciaux par des tirets
    safe_name = page_name.replace('_', '-').replace(' ', '-').lower()
    return f"{safe_name}.json"


def _backup_legacy(filename: str, data: List[Any]) -> None:
    """Copie une seule fois un ancien fichier (schéma v1) avant de l'ignorer"""
    backup_name = filename.replace('.json', '.v1-backup.json')
    if not os.path.exists(os.path.join(get_data_dir(), backup_name)):
        write_json_file(backup_name, data)


def get_assets(page_name: str) -> List[Dict[str, Any]]:
    """
    Charge la liste des assets (schéma v2) pour une page

    Les anciens assets (sans schema_version) sont sauvegardés dans <page>.v1-backup.json
    puis ignorés : ils disparaissent du fichier actif à la prochaine sauvegarde.

    Args:
        page_name: Nom de la page

    Returns:
        list: Liste des assets (dicts) ou liste vide si pas de données
    """
    filename = get_assets_filename(page_name)
    data = read_json_file(filename)

    if not isinstance(data, list):
        return []

    current = [a for a in data if isinstance(a, dict) and a.get('schema_version') == SCHEMA_VERSION]
    if len(current) != len(data):
        _backup_legacy(filename, data)
    return current


def save_assets(page_name: str, assets: List[Dict[str, Any]]) -> bool:
    """
    Sauvegarde la liste des assets pour une page

    Args:
        page_name: Nom de la page
        assets: Liste des assets à sauvegarder

    Returns:
        bool: True si succès, False si échec
    """
    filename = get_assets_filename(page_name)
    return write_json_file(filename, assets)


def add_asset_to_page(page_name: str, asset: Dict[str, Any]) -> bool:
    """
    Ajoute un asset à la liste des assets d'une page

    Args:
        page_name: Nom de la page
        asset: L'asset à ajouter

    Returns:
        bool: True si succès, False si échec
    """
    assets = get_assets(page_name)
    assets.append(asset)
    return save_assets(page_name, assets)


def remove_asset_from_page(page_name: str, asset_name: str) -> bool:
    """
    Supprime un asset de la liste des assets d'une page (par nom)

    Args:
        page_name: Nom de la page
        asset_name: Nom de l'asset à supprimer

    Returns:
        bool: True si succès, False si échec
    """
    assets = get_assets(page_name)
    new_assets = [a for a in assets if a.get('name') != asset_name]

    if len(new_assets) < len(assets):
        return save_assets(page_name, new_assets)

    return False


def update_asset_in_page(page_name: str, old_name: str, new_asset: Dict[str, Any]) -> bool:
    """
    Met à jour un asset dans la liste des assets d'une page (par nom)

    Args:
        page_name: Nom de la page
        old_name: Ancien nom de l'asset à mettre à jour
        new_asset: Nouveau dict asset avec les données mises à jour

    Returns:
        bool: True si succès, False si échec
    """
    assets = get_assets(page_name)

    for i, asset in enumerate(assets):
        if asset.get('name') == old_name:
            assets[i] = new_asset
            return save_assets(page_name, assets)

    return False


# -- Opérations par identifiant (fiables même si deux actifs ont le même nom) --


def get_asset_by_id(page_name: str, asset_id: str) -> Optional[Dict[str, Any]]:
    """Retourne un asset à partir de son id, ou None"""
    return next((a for a in get_assets(page_name) if a.get('id') == asset_id), None)


def update_asset_by_id(page_name: str, asset_id: str, new_asset: Dict[str, Any]) -> bool:
    """Remplace un asset identifié par son id"""
    assets = get_assets(page_name)
    for i, asset in enumerate(assets):
        if asset.get('id') == asset_id:
            assets[i] = new_asset
            return save_assets(page_name, assets)
    return False


def remove_asset_by_id(page_name: str, asset_id: str) -> bool:
    """Supprime un asset identifié par son id"""
    assets = get_assets(page_name)
    new_assets = [a for a in assets if a.get('id') != asset_id]
    if len(new_assets) < len(assets):
        return save_assets(page_name, new_assets)
    return False


def add_order_by_id(page_name: str, asset_id: str, order: Dict[str, Any],
                    updates: Optional[Dict[str, Any]] = None) -> bool:
    """
    Ajoute un ordre (create_order) à un asset et applique éventuellement d'autres
    modifications dans la même sauvegarde (ex: closed=True pour une vente totale)
    """
    assets = get_assets(page_name)
    for asset in assets:
        if asset.get('id') == asset_id:
            asset.setdefault('order_book', []).append(order)
            if updates:
                asset.update(updates)
            return save_assets(page_name, assets)
    return False


def delete_order_by_id(page_name: str, asset_id: str, order_id: str) -> bool:
    """Supprime un ordre du carnet d'ordres d'un asset"""
    assets = get_assets(page_name)
    for asset in assets:
        if asset.get('id') == asset_id:
            book = asset.get('order_book', [])
            kept = [o for o in book if o.get('id') != order_id]
            if len(kept) == len(book):
                return False
            asset['order_book'] = kept
            # un actif soldé dont on supprime l'ordre de vente redevient actif
            if asset.get('closed') and not any(o.get('type') == 'sell' for o in kept):
                asset['closed'] = False
                asset['closed_date'] = None
            return save_assets(page_name, assets)
    return False


def create_order(
    order_type: str,
    quantity: float,
    price: float,
    date: Optional[str] = None,
    fees: Optional[Union[float, str]] = None,
    total_amount: Optional[float] = None,
    currency: str = "USD",
    note: Optional[str] = None
) -> Dict[str, Any]:
    """
    Crée un nouvel ordre pour le carnet d'ordres

    Args:
        order_type: Type d'ordre ('buy' ou 'sell')
        quantity: Quantité
        price: Prix par unité
        date: Date d'exécution (ISO 'AAAA-MM-JJ'), par défaut la date du jour
        fees: Frais de l'ordre (optionnel)
        total_amount: Montant total (optionnel)
        currency: Devise
        note: Remarque libre (optionnel)

    Returns:
        dict: L'ordre créé (avec un id et created_at = moment de la saisie)
    """
    if date is None:
        date = today_iso()

    if total_amount is None:
        total_amount = quantity * price

    order = {
        "id": new_id(),
        "type": order_type,
        "quantity": float(quantity),
        "price": float(price),
        "date": date,
        "created_at": datetime.now().isoformat(timespec='seconds'),
        "fees": fees,
        "total_amount": float(total_amount),
        "currency": currency,
        "note": note,
    }

    return order


def create_dividend(
    amount: float,
    date: Optional[str] = None,
    currency: str = "USD",
    frequency: Optional[str] = None,
    kind: str = "dividend",
    note: Optional[str] = None
) -> Dict[str, Any]:
    """
    Crée un revenu rattaché à un actif (dividende, intérêts, loyer, autre)

    Args:
        amount: Montant encaissé
        date: Date d'encaissement (ISO 'AAAA-MM-JJ'), par défaut la date du jour
        currency: Devise
        frequency: Fréquence (ex: 'trimestriel', 'annuel') (optionnel)
        kind: 'dividend', 'interest', 'rent' ou 'other' (INCOME_KINDS)
        note: Remarque libre (optionnel)

    Returns:
        dict: Le revenu créé (avec un id)
    """
    if date is None:
        date = today_iso()

    return {
        "id": new_id(),
        "kind": kind if kind in INCOME_KINDS else "other",
        "amount": float(amount),
        "date": date,
        "currency": currency,
        "frequency": frequency,
        "note": note,
    }


def add_income_by_id(page_name: str, asset_id: str, income: Dict[str, Any]) -> bool:
    """Ajoute un revenu (create_dividend) à un actif"""
    assets = get_assets(page_name)
    for asset in assets:
        if asset.get('id') == asset_id:
            asset.setdefault('dividends', []).append(income)
            return save_assets(page_name, assets)
    return False


def delete_income_by_id(page_name: str, asset_id: str, income_id: str) -> bool:
    """Supprime un revenu d'un actif"""
    assets = get_assets(page_name)
    for asset in assets:
        if asset.get('id') == asset_id:
            entries = asset.get('dividends', [])
            kept = [d for d in entries if d.get('id') != income_id]
            if len(kept) == len(entries):
                return False
            asset['dividends'] = kept
            return save_assets(page_name, assets)
    return False


def get_page_assets_file(page_name: str) -> str:
    """
    Retourne le chemin complet du fichier JSON des assets pour une page

    Args:
        page_name: Nom de la page

    Returns:
        str: Chemin complet du fichier
    """
    filename = get_assets_filename(page_name)
    data_dir = get_data_dir()
    return os.path.join(data_dir, filename)


def initialize_page_assets(page_name: str) -> List[Dict[str, Any]]:
    """
    Initialise les assets pour une nouvelle page (si le fichier n'existe pas)

    Args:
        page_name: Nom de la page

    Returns:
        list: Liste vide des assets
    """
    filename = get_assets_filename(page_name)
    data_dir = get_data_dir()
    filepath = os.path.join(data_dir, filename)

    # Créer le fichier s'il n'existe pas
    if not os.path.exists(filepath):
        write_json_file(filename, [])

    return get_assets(page_name)
