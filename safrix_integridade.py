"""Checagem de integridade dos atributos ambientais de cada lote.

Recebe as declarações feitas sobre um volume (quem declarou, qual
atributo, quanto) e aponta conflitos antes da emissão:
- o mesmo volume usado duas vezes no mesmo atributo;
- biometano da frota usado para melhorar a nota (NEEA) e também para
  gerar CGOB;
- volume declarado maior que o volume medido;
- biometano com CBIO e CGOB sobre o mesmo m3 (a ANP discute o tema; a
  ABREN cita o Art. 47 da Resolução ANP 996/2026): marcado para revisão.

É a semente do registro (Sistema 1): a mesma lógica roda depois sobre
todos os lotes de todos os clientes.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

ATRIBUTOS = {"cbio", "cgob", "neea_frota", "cs_saf", "credito_carbono", "gas_rec"}
CONFLITOS = [
    ({"neea_frota", "cgob"}, "erro", "Biometano da frota não pode melhorar a nota e gerar CGOB ao mesmo tempo."),
    ({"cbio", "cgob"}, "revisar", "CBIO e CGOB sobre o mesmo m3 de biometano: confirmar a regra de dupla contagem da ANP."),
    ({"cgob", "gas_rec"}, "erro", "CGOB e certificado voluntário sobre o mesmo m3: só vale se o voluntário for aposentado ou convertido."),
    ({"cgob", "credito_carbono"}, "revisar", "Crédito de carbono e CGOB do mesmo biometano: risco de dupla declaração de redução."),
]


def _n(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


@dataclass
class Achado:
    lote: str
    nivel: str
    mensagem: str


def checar(declaracoes: pd.DataFrame, medicoes: pd.DataFrame) -> list[Achado]:
    """declaracoes: lote, atributo, volume, titular. medicoes: lote, volume_medido."""
    achados: list[Achado] = []
    desconhecidos = set(declaracoes["atributo"]) - ATRIBUTOS
    if desconhecidos:
        raise ValueError(f"Atributos desconhecidos: {sorted(desconhecidos)}")
    med = medicoes.set_index("lote")["volume_medido"]
    for lote, g in declaracoes.groupby("lote"):
        medido = float(med.get(lote, 0.0))
        for atr, ga in g.groupby("atributo"):
            tot = ga["volume"].sum()
            if tot > medido + 1e-9:
                achados.append(Achado(lote, "erro", f"'{atr}' declarado para {_n(tot)} m3, acima do medido ({_n(medido)} m3)."))
            if ga["titular"].nunique() > 1 and tot > medido + 1e-9:
                achados.append(Achado(lote, "erro", f"'{atr}' do mesmo volume declarado por titulares diferentes."))
        presentes = set(g["atributo"])
        for par, nivel, msg in CONFLITOS:
            if par <= presentes:
                vols = [g.loc[g["atributo"] == a, "volume"].sum() for a in par]
                if sum(vols) > medido + 1e-9:
                    achados.append(Achado(lote, nivel, msg))
    return achados
