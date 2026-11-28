"""Cliente da Anthropic, criado só quando a IA é usada.

Sync e métricas não precisam de ANTHROPIC_API_KEY; por isso nada aqui roda na importação
além de ler o .env, e o SDK só é importado dentro de cliente().
"""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

MODELO_PADRAO = "claude-opus-5-5"


def modelo() -> str:
    """Modelo lido de ML_AI_MODEL no momento da chamada; vazio cai no padrão."""
    return os.getenv("ML_AI_MODEL") or MODELO_PADRAO


@lru_cache(maxsize=1)
def cliente():
    import anthropic  # import tardio: o SDK só é exigido quando a IA roda

    return anthropic.Anthropic()
