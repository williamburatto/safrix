"""Perfis de países da América Latina e comparação para projetos de biometano.

Cada país traz moeda, câmbio de referência, regulação do biometano,
instrumentos de carbono e premissas de triagem (preço do gás industrial,
taxa de desconto, fator de custo de investimento). Com isso o Safrix:
- converte valores entre moedas (tudo é calculado em reais e mostrado
  também em dólares);
- estima a receita de créditos por Nm3 conforme o substrato e o país;
- compara o mesmo projeto em vários países;
- dá uma nota de prontidão regulatória a cada país.

Regra de integridade: o crédito de carbono por metano evitado e o
certificado do biometano (como o CGOB) não são somados por padrão; usa-se
o maior. Somar os dois exige confirmar que as regras dos dois mecanismos
permitem.
"""
from __future__ import annotations

import json
from pathlib import Path
from dataclasses import dataclass

import pandas as pd

KG_CH4_POR_NM3 = 0.716       # massa específica do metano nas condições normais
GWP_CH4 = 28.0               # potencial de aquecimento em 100 anos (IPCC AR5)
T_CO2_FOSSIL_POR_NM3 = 0.0019  # gás natural deslocado: ~1,9 kg CO2 por Nm3 queimado
MMBTU_POR_NM3 = 0.034        # ~35,8 MJ por Nm3 de metano


def carregar_paises() -> dict:
    texto = (Path(__file__).parent / "paises.json").read_text(encoding="utf-8")
    return json.loads(texto)


def brl_por_unidade(pais: str, dados: dict | None = None) -> float:
    """Quantos reais vale 1 unidade da moeda do país."""
    dados = dados or carregar_paises()
    p = dados["paises"]
    return p["BR"]["por_usd"] / p[pais]["por_usd"]


def brl_por_usd(dados: dict | None = None) -> float:
    dados = dados or carregar_paises()
    return dados["paises"]["BR"]["por_usd"]


def credito_t_por_nm3(substrato: str, dados: dict | None = None) -> float:
    """t CO2e evitadas por Nm3 de biometano: metano que deixa de ir para o ar + gás fóssil deslocado."""
    dados = dados or carregar_paises()
    frac = dados["fatores_metano"].get(substrato, 0.0)
    return frac * KG_CH4_POR_NM3 * GWP_CH4 / 1000.0 + T_CO2_FOSSIL_POR_NM3


def receita_atributos_brl_por_nm3(pais: str, substrato: str, dados: dict | None = None,
                                  empilhar: bool = False) -> dict:
    dados = dados or carregar_paises()
    p = dados["paises"][pais]
    carbono = credito_t_por_nm3(substrato, dados) * p["credito_carbono"]["preco_usd_t"] * brl_por_usd(dados) \
        if p["credito_carbono"].get("aceita_metano_evitado") else 0.0
    cert = p["credito_biometano"]["preco_local_por_nm3"] * brl_por_unidade(pais, dados)
    total = carbono + cert if empilhar else max(carbono, cert)
    return {"carbono": carbono, "certificado": cert, "total": total,
            "regra": "somados" if empilhar else "o maior dos dois (sem dupla contagem)"}


def preco_gas_brl_por_nm3(pais: str, dados: dict | None = None) -> float:
    dados = dados or carregar_paises()
    return dados["paises"][pais]["gas_industrial_usd_mmbtu"] * MMBTU_POR_NM3 * brl_por_usd(dados)


NOTA_BIOMETANO = {"regulado": 2.0, "regulado, em revisão": 1.5, "em consulta": 1.0, "a verificar": 0.0}


def prontidao(pais: str, dados: dict | None = None) -> float:
    """Nota de 0 a 5: regulação do biometano (até 2), carbono (até 2), SAF (até 1)."""
    dados = dados or carregar_paises()
    p = dados["paises"][pais]
    nota = NOTA_BIOMETANO.get(p["biometano"]["status"], 0.0)
    texto = " ".join((i["tipo"] + " " + i["status"]).lower() for i in p["instrumentos"])
    if "compensação" in texto:
        nota += 2.0
    elif "mercado regulado" in texto or "cumprimento" in texto:
        nota += 1.0
    elif p["credito_carbono"]["mecanismo"] != "—":
        nota += 0.5
    if "saf" in texto:
        nota += 1.0
    return min(nota, 5.0)


@dataclass
class ProjetoReferencia:
    nome: str = "Planta de referência"
    substrato: str = "dejeto suíno"
    nm3_dia: float = 20_000.0
    dias_ano: float = 330.0
    capex_brl: float = 80e6              # no Brasil; outros países aplicam o fator de custo
    custo_operacao_brl_nm3: float = 0.75  # biodigestão + purificação + rota
    opex_fixo_frac: float = 0.03
    anos: int = 15


def comparar_paises(ref: ProjetoReferencia | None = None, paises: list[str] | None = None,
                    dados: dict | None = None, empilhar: bool = False) -> pd.DataFrame:
    """O mesmo projeto em cada país: receita, VPL (em reais e dólares) e prontidão."""
    ref = ref or ProjetoReferencia()
    dados = dados or carregar_paises()
    paises = paises or list(dados["paises"])
    linhas = []
    for k in paises:
        p = dados["paises"][k]
        gas = preco_gas_brl_por_nm3(k, dados)
        atr = receita_atributos_brl_por_nm3(k, ref.substrato, dados, empilhar)
        capex = ref.capex_brl * p["fator_capex"]
        vol = ref.nm3_dia * ref.dias_ano
        fluxo = vol * (gas + atr["total"] - ref.custo_operacao_brl_nm3) - ref.opex_fixo_frac * capex
        r = p["taxa_desconto"]
        fator = (1 - (1 + r) ** -ref.anos) / r
        vpl = -capex + fluxo * fator
        # preço do gás que zera o VPL, em US$/MMBtu
        gas_equilibrio = (capex / fator + ref.opex_fixo_frac * capex) / vol + ref.custo_operacao_brl_nm3 - atr["total"]
        gas_eq_usd = gas_equilibrio / brl_por_usd(dados) / MMBTU_POR_NM3
        linhas.append({"pais": k, "nome": p["nome"], "moeda": p["moeda"],
                       "gas_brl_nm3": gas, "creditos_brl_nm3": atr["total"],
                       "credito_t_por_nm3": credito_t_por_nm3(ref.substrato, dados),
                       "fluxo_ano_brl": fluxo, "capex_brl": capex, "taxa": r,
                       "vpl_brl": vpl, "vpl_usd": vpl / brl_por_usd(dados),
                       "gas_hoje_usd_mmbtu": p["gas_industrial_usd_mmbtu"], "gas_equilibrio_usd_mmbtu": gas_eq_usd,
                       "prontidao": prontidao(k, dados), "prioridade": p["prioridade"],
                       "biometano": p["biometano"]["status"]})
    return pd.DataFrame(linhas).sort_values("vpl_brl", ascending=False).reset_index(drop=True)
