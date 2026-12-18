"""Motor de rotas regulatórias.

Para cada estado e cada rota de venda do biometano, diz se a rota está
liberada, com que condição, e de onde vem a informação. As regras
federais (UF = "BR") valem para todos os estados; uma regra estadual
complementa ou substitui a federal na mesma rota.

Status:
- permitido / praticado: rota usada pelo otimizador.
- condicionado: usada, mas com alerta e o requisito na saída.
- a_verificar: regra não levantada; a rota fica fora do plano básico e
  entra no cálculo do "preço da barreira".
- nao_permitido: rota fora.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROTAS_BIOMETANO = ["injecao_transporte", "distribuidora", "gnc_caminhao",
                   "rede_local", "frota_propria"]
LIBERA = {"permitido", "praticado", "condicionado"}

NOMES_ROTAS = {
    "eletricidade": "Eletricidade (biogás)",
    "injecao_transporte": "Injeção no gasoduto de transporte",
    "distribuidora": "Venda à distribuidora estadual",
    "gnc_caminhao": "GNC por caminhão a cliente industrial",
    "rede_local": "Rede local de distribuição",
    "frota_propria": "Frota própria no lugar do diesel",
}


@dataclass
class Regra:
    uf: str
    rota: str
    status: str
    requisito: str
    norma: str
    fonte: str
    verificado_em: str


def carregar_regras(caminho: str | Path | None = None) -> tuple[list[Regra], str]:
    if caminho is None:
        texto = (Path(__file__).parent / "regras_regulatorias.json").read_text(encoding="utf-8")
    else:
        texto = Path(caminho).read_text(encoding="utf-8")
    dados = json.loads(texto)
    validos = set(dados.get("status_validos", []))
    regras = []
    for r in dados["regras"]:
        if validos and r["status"] not in validos:
            raise ValueError(f"Status inválido na regra {r}")
        regras.append(Regra(**r))
    return regras, dados.get("versao", "")


def regra_para(regras: list[Regra], uf: str, rota: str) -> Regra:
    """Regra estadual se existir; senão a federal; senão 'a_verificar'."""
    uf = uf.upper()
    for r in regras:
        if r.uf == uf and r.rota == rota:
            return r
    for r in regras:
        if r.uf == "BR" and r.rota == rota:
            return r
    return Regra(uf=uf, rota=rota, status="a_verificar",
                 requisito="Regra estadual ainda não levantada.",
                 norma="—", fonte="—", verificado_em="—")


def situacao_rotas(regras: list[Regra], uf: str) -> dict[str, Regra]:
    return {rota: regra_para(regras, uf, rota) for rota in ROTAS_BIOMETANO}


def rotas_liberadas(regras: list[Regra], uf: str, incluir_a_verificar: bool = False) -> dict[str, bool]:
    sit = situacao_rotas(regras, uf)
    out = {}
    for rota, r in sit.items():
        out[rota] = (r.status in LIBERA) or (incluir_a_verificar and r.status == "a_verificar")
    return out


def cgob_permitido(regras: list[Regra], uf: str, autoconsumo: bool = False) -> bool:
    r = regra_para(regras, uf, "cgob_autoconsumo" if autoconsumo else "cgob")
    return r.status in LIBERA
