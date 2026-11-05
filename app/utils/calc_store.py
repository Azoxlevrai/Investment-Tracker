#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calculs et simulations enregistrés : data/calculations.json

On enregistre les saisies (valeurs des champs) et un court résumé des résultats pour l'affichage
de la liste ; les résultats complets sont recalculés à l'ouverture.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from app.utils.asset_utils import new_id
from app.utils.json_utils import read_json_file, write_json_file

CALCULATIONS_FILE = 'calculations.json'


def create_calculation(calculator_id: str, name: str, values: Dict[str, str],
                       summary: Optional[List[List[str]]] = None) -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec='seconds')
    return {"id": new_id(), "calculator_id": calculator_id, "name": name, "values": dict(values),
            "summary": summary or [], "created_at": now, "updated_at": now}


def get_calculations() -> List[Dict[str, Any]]:
    data = read_json_file(CALCULATIONS_FILE)
    items = [x for x in data if isinstance(x, dict) and x.get('id')] if isinstance(data, list) else []
    return sorted(items, key=lambda x: x.get('updated_at', ''), reverse=True)


def save_calculations(items: List[Dict[str, Any]]) -> bool:
    return write_json_file(CALCULATIONS_FILE, items)


def upsert_calculation(item: Dict[str, Any]) -> None:
    items = get_calculations()
    item = dict(item, updated_at=datetime.now().isoformat(timespec='seconds'))
    for i, existing in enumerate(items):
        if existing['id'] == item['id']:
            items[i] = item
            break
    else:
        items.append(item)
    save_calculations(items)


def delete_calculation(calculation_id: str) -> bool:
    items = get_calculations()
    kept = [x for x in items if x['id'] != calculation_id]
    return save_calculations(kept) if len(kept) < len(items) else False
