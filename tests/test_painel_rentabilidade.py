"""Painel: rentabilidade por produto (spec 002) e resumo de ontem."""

import unittest
from datetime import date

import src.db as db
import src.repo as repo
from src.painel import blocos
from src.painel.pagina import renderizar_pagina
from tests.base import BancoTemporario

HOJE = date(2026, 10, 31)
OUTUBRO = {"desde": ["2026-10-01"], "ate": ["2026-10-31"]}


