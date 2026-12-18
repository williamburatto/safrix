"""Textos do app (tour, glossário, ajuda) lidos de textos_app.json.

Ficam fora do código para que a equipe de capacitação edite pelo GitHub
sem tocar em Python. `validar()` é rodado pelos testes.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ARQUIVO = Path(__file__).parent / "textos_app.json"
ABAS = ["telas", "dados", "plano", "previsao", "piloto", "biometano", "lastro", "saude", "estruturacao", "rotas", "regras", "adocao", "lgpd"]


@lru_cache(maxsize=1)
def carregar() -> dict:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


def ajuda(aba: str) -> str:
    return carregar()["ajuda"].get(aba, "")


def termo(nome: str) -> str:
    return carregar()["glossario"].get(nome, "")


def validar(d: dict | None = None) -> list[str]:
    d = d or carregar()
    erros = []
    for k in ("tour", "glossario", "ajuda"):
        if k not in d:
            erros.append(f"falta a seção '{k}'")
    for i, p in enumerate(d.get("tour", [])):
        if not p.get("titulo") or not p.get("texto"):
            erros.append(f"passo {i + 1} do tour sem título ou texto")
    for a in ABAS:
        if not d.get("ajuda", {}).get(a):
            erros.append(f"aba '{a}' sem texto de ajuda")
    for t, v in d.get("glossario", {}).items():
        if not v.strip():
            erros.append(f"termo '{t}' sem definição")
    return erros
