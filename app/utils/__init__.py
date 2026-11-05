#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module utils - Fonctions utilitaires réutilisables

Ce module contient :
- json_utils : Gestion des fichiers JSON
- asset_utils : Gestion des assets, carnets d'ordres, dettes et revenus
- finance_store : dettes indépendantes, objectifs, historique du patrimoine
- budget_store : catégories, dépenses et revenus du budget
- calc_store : calculs et simulations enregistrés
- crypto : chiffrement des exports
"""

from app.utils.json_utils import (
    get_data_dir,
    read_json_file,
    write_json_file,
    ensure_json_file,
    get_page_order_config,
    save_page_order
)

from app.utils.asset_utils import (
    create_asset,
    add_order_to_asset,
    get_assets_filename,
    get_assets,
    save_assets,
    add_asset_to_page,
    remove_asset_from_page,
    update_asset_in_page,
    create_order,
    create_dividend,
    get_page_assets_file,
    initialize_page_assets,
    create_loan,
    get_asset_by_id,
    update_asset_by_id,
    remove_asset_by_id,
    add_order_by_id,
    delete_order_by_id,
    asset_kind,
    ASSET_TYPES,
    LOAN_KINDS,
    INCOME_KINDS,
    METAL_UNITS,
    METAL_TICKERS,
    BOND_FREQUENCIES,
    metal_price_factor,
    SCHEMA_VERSION,
    add_income_by_id,
    delete_income_by_id,
    new_id,
    today_iso
)

from app.utils.finance_store import (
    create_liability,
    get_liabilities,
    upsert_liability,
    delete_liability,
    create_goal,
    get_goals,
    upsert_goal,
    delete_goal,
    get_snapshots,
    record_snapshot,
    LIABILITY_KINDS,
    GOAL_SCOPES,
    GOAL_MEASURES
)

from app.utils.budget_store import (
    get_budget,
    save_budget,
    update_budget,
    month_key,
    month_settings,
    set_month_setting,
    set_month_plan,
    set_month_override,
    create_category,
    upsert_category,
    delete_category,
    count_category_expenses,
    add_expense,
    delete_expense,
    add_budget_income,
    delete_budget_income,
    set_default_income,
    DEFAULT_CATEGORIES
)

from app.utils.calc_store import (
    create_calculation,
    get_calculations,
    upsert_calculation,
    delete_calculation
)

__all__ = [
    # json_utils
    'get_data_dir',
    'read_json_file',
    'write_json_file',
    'ensure_json_file',
    'get_page_order_config',
    'save_page_order',
    # asset_utils
    'create_asset',
    'add_order_to_asset',
    'get_assets_filename',
    'get_assets',
    'save_assets',
    'add_asset_to_page',
    'remove_asset_from_page',
    'update_asset_in_page',
    'create_order',
    'create_dividend',
    'get_page_assets_file',
    'initialize_page_assets',
    'create_loan',
    'get_asset_by_id',
    'update_asset_by_id',
    'remove_asset_by_id',
    'add_order_by_id',
    'delete_order_by_id',
    'asset_kind',
    'ASSET_TYPES',
    'LOAN_KINDS',
    'INCOME_KINDS',
    'METAL_UNITS',
    'METAL_TICKERS',
    'BOND_FREQUENCIES',
    'metal_price_factor',
    'SCHEMA_VERSION',
    'add_income_by_id',
    'delete_income_by_id',
    'new_id',
    'today_iso',
    # finance_store
    'create_liability',
    'get_liabilities',
    'upsert_liability',
    'delete_liability',
    'create_goal',
    'get_goals',
    'upsert_goal',
    'delete_goal',
    'get_snapshots',
    'record_snapshot',
    'LIABILITY_KINDS',
    'GOAL_SCOPES',
    'GOAL_MEASURES',
    # budget_store
    'get_budget',
    'save_budget',
    'update_budget',
    'month_key',
    'month_settings',
    'set_month_setting',
    'set_month_plan',
    'set_month_override',
    'create_category',
    'upsert_category',
    'delete_category',
    'count_category_expenses',
    'add_expense',
    'delete_expense',
    'add_budget_income',
    'delete_budget_income',
    'set_default_income',
    'DEFAULT_CATEGORIES',
    # calc_store
    'create_calculation',
    'get_calculations',
    'upsert_calculation',
    'delete_calculation'
]
