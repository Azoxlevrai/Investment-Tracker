#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fonctions utilitaires pour la gestion des fichiers JSON

Ce module contient toutes les fonctions pour :
- Lire des fichiers JSON
- Écrire des fichiers JSON
- Gérer les chemins vers le dossier data/
- Gérer la liste des pages créées par l'utilisateur
"""

import json
import os
import sys
from typing import Any, Dict, List, Optional


def get_data_dir() -> str:
    """
    Retourne le chemin absolu du dossier data/
    
    Returns:
        str: Chemin absolu vers le dossier data
    """
    # En exécutable (PyInstaller) : data/ à côté du .exe, pas dans le
    # dossier temporaire d'extraction. Sinon, remonter de 2 niveaux depuis
    # ce fichier : app/utils/ -> app/ -> Investment tracker/
    if getattr(sys, 'frozen', False):
        project_dir = os.path.dirname(sys.executable)
    else:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        project_dir = os.path.dirname(os.path.dirname(current_dir))
    data_dir = os.path.join(project_dir, 'data')
    
    # Créer le dossier s'il n'existe pas
    if not os.path.exists(data_dir):
        os.makedirs(data_dir)
    
    return data_dir


def read_json_file(filename: str) -> Optional[Dict[str, Any]]:
    """
    Lit un fichier JSON depuis le dossier data/
    
    Args:
        filename: Nom du fichier JSON (sans le chemin)
        
    Returns:
        dict: Contenu du fichier JSON, ou None si erreur
    """
    data_dir = get_data_dir()
    filepath = os.path.join(data_dir, filename)
    
    if not os.path.exists(filepath):
        return None
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        print(f"Erreur lors de la lecture de {filename}: {e}")
        return None


def write_json_file(filename: str, data: Dict[str, Any]) -> bool:
    """
    Écrit des données dans un fichier JSON dans le dossier data/
    
    Args:
        filename: Nom du fichier JSON (sans le chemin)
        data: Données à écrire (doit être sérialisable en JSON)
        
    Returns:
        bool: True si succès, False si échec
    """
    data_dir = get_data_dir()
    filepath = os.path.join(data_dir, filename)
    
    try:
        # Créer le dossier s'il n'existe pas
        if not os.path.exists(data_dir):
            os.makedirs(data_dir)
        
        # Écrire le fichier avec indentation pour une meilleure lisibilité
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    except (IOError, TypeError) as e:
        print(f"Erreur lors de l'écriture de {filename}: {e}")
        return False


def ensure_json_file(filename: str, default_data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Garantit qu'un fichier JSON existe, sinon le crée avec des données par défaut
    
    Args:
        filename: Nom du fichier JSON
        default_data: Données par défaut si le fichier n'existe pas
        
    Returns:
        dict: Contenu du fichier (ou default_data s'il a été créé)
    """
    data = read_json_file(filename)
    if data is not None:
        return data
    
    # Créer avec les données par défaut ou un dict vide
    if default_data is None:
        default_data = {}
    
    write_json_file(filename, default_data)
    return default_data


# -- Fonctions pour la gestion des pages --


def get_pages_config() -> Dict[str, List[str]]:
    """
    Récupère la configuration des pages utilisateur
    
    Returns:
        dict: Configuration avec la clé 'pages' contenant la liste des noms de pages
    """
    return ensure_json_file('pages.json', {'pages': []})


def save_pages_config(pages: List[str]) -> bool:
    """
    Sauvegarde la liste des pages utilisateur
    
    Args:
        pages: Liste des noms de pages
        
    Returns:
        bool: True si succès, False si échec
    """
    return write_json_file('pages.json', {'pages': pages})


def add_page(page_name: str) -> bool:
    """
    Ajoute une nouvelle page à la liste des pages
    
    Args:
        page_name: Nom de la page à ajouter
        
    Returns:
        bool: True si succès, False si échec
    """
    config = get_pages_config()
    pages = config.get('pages', [])
    
    if page_name not in pages:
        pages.append(page_name)
        return save_pages_config(pages)
    
    return False  # Déjà existe


def remove_page(page_name: str) -> bool:
    """
    Supprime une page de la liste des pages
    
    NOTE: Les données de la page NE SONT PAS supprimées du dossier data/
    pour éviter la perte accidentelle de données.
    
    Args:
        page_name: Nom de la page à supprimer
        
    Returns:
        bool: True si succès, False si échec
    """
    config = get_pages_config()
    pages = config.get('pages', [])
    
    if page_name in pages:
        pages.remove(page_name)
        return save_pages_config(pages)
    
    return False  # Non trouvée


def get_all_pages() -> List[str]:
    """
    Récupère la liste de toutes les pages utilisateur
    
    Returns:
        list: Liste des noms de pages
    """
    config = get_pages_config()
    return config.get('pages', [])


def page_exists(page_name: str) -> bool:
    """
    Vérifie si une page existe dans la configuration
    
    Args:
        page_name: Nom de la page
        
    Returns:
        bool: True si la page existe, False sinon
    """
    return page_name in get_all_pages()


# -- Fonctions pour l'ordre des pages --


def get_page_order_config() -> Dict[str, List[str]]:
    """
    Récupère la configuration de l'ordre des pages
    
    Returns:
        dict: Configuration avec la clé 'page_order' contenant la liste des noms de pages
    """
    return ensure_json_file('page_order.json', {'page_order': []})


def save_page_order(page_order: List[str]) -> bool:
    """
    Sauvegarde l'ordre des pages dans le fichier JSON
    
    Args:
        page_order: Liste des noms de pages dans l'ordre souhaité
        
    Returns:
        bool: True si succès, False si échec
    """
    return write_json_file('page_order.json', {'page_order': page_order})
