"""Trilha de auditoria: quem rodou o quê, com quais dados e quais regras.

Cada resultado leva a versão do Safrix, a data, a versão da base de
regras e uma impressão digital (SHA-256) das entradas. Com isso, um plano
ou um dossiê pode ser refeito e conferido depois, por um auditor ou banco.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, is_dataclass
from datetime import date, datetime

from safrix import __version__
from safrix_regulatorio import Regra


def _normalizar(obj):
    if is_dataclass(obj):
        return asdict(obj)
    if isinstance(obj, (list, tuple)):
        return [_normalizar(o) for o in obj]
    if isinstance(obj, dict):
        return {k: _normalizar(v) for k, v in obj.items()}
    return obj


def impressao_digital(*entradas) -> str:
    texto = json.dumps([_normalizar(e) for e in entradas], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def metadados(versao_regras: str, *entradas) -> dict:
    return {"safrix": __version__, "gerado_em": datetime.now().isoformat(timespec="seconds"),
            "versao_regras": versao_regras, "sha256_entradas": impressao_digital(*entradas)}


def regras_desatualizadas(regras: list[Regra], hoje: date | None = None, dias: int = 180) -> list[Regra]:
    """Regras verificadas há mais de `dias` dias (ou sem data) precisam ser reconferidas."""
    hoje = hoje or date.today()
    out = []
    for r in regras:
        try:
            d = date.fromisoformat(r.verificado_em)
        except ValueError:
            out.append(r); continue
        if (hoje - d).days > dias:
            out.append(r)
    return out
