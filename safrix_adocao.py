"""Indicadores de adoção: o Safrix entrou na rotina da usina?

Calculados a partir das execuções registradas (plano consultado e decisões
"seguir"/"ajustar" com motivo). Separam "o modelo errou" de "o plano não
foi usado", o que protege a medição de ganho do piloto.
"""
from __future__ import annotations

from collections import Counter


def indicadores(execucoes: list[dict]) -> dict:
    planos = [e for e in execucoes if e["tipo"] == "plano_semana"]
    decisoes = [e for e in execucoes if e["tipo"] == "decisao_plano"]
    semanas_planos = {e["resumo"].get("semana") for e in planos if e["resumo"].get("semana")}
    semanas_dec = {e["resumo"].get("semana") for e in decisoes if e["resumo"].get("semana")}
    seguidas = [d for d in decisoes if d["resumo"].get("seguiu")]
    com_motivo = [d for d in decisoes if (d["resumo"].get("motivo") or "").strip()]
    motivos = Counter((d["resumo"].get("categoria") or "outro") for d in decisoes if not d["resumo"].get("seguiu"))
    n = len(decisoes)
    return {
        "semanas_com_plano": len(semanas_planos | semanas_dec),
        "decisoes": n,
        "taxa_seguidas": len(seguidas) / n if n else None,
        "taxa_com_motivo": len(com_motivo) / n if n else None,
        "usuarios": len({e["usuario"] for e in execucoes}),
        "motivos_de_ajuste": dict(motivos.most_common()),
    }


CATEGORIAS_AJUSTE = ["contrato ou cliente", "limite operacional", "preço diferente do previsto",
                     "decisão da diretoria", "não confiei no número", "outro"]
