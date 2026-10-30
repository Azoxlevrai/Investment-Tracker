#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module Ui - Interface utilisateur
"""

from app.Ui.theme import theme
from app.Ui.base_page import BasePage
from app.Ui.home import HomePage
from app.Ui.templates import TemplatePage
from app.Ui.options import OptionsPage
from app.Ui.accueil import run_app, AppNavigation
from app.Ui.uiutils import PageManager, create_page_manager

__all__ = [
    'theme',
    'BasePage',
    'HomePage',
    'TemplatePage',
    'OptionsPage',
    'run_app',
    'AppNavigation',
    'PageManager',
    'create_page_manager'
]
