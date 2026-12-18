"""Planejador nacional de novas plantas de biometano.

Para cada local candidato, calcula o custo e o retorno de cada rota de
venda, só considera as rotas liberadas no estado e mostra:
- a melhor rota hoje e o valor presente líquido (VPL);
- quanto o projeto ganharia se cada barreira regulatória caísse;
- o investimento que fica travado por falta de regra.

Custos de investimento são hipóteses de demonstração (curva de escala
com expoente 0,7) e devem ser calibrados com orçamentos reais.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from safrix_parametros import FATORES, Precos, Custos
from safrix_regulatorio import Regra, carregar_regras, regra_para, LIBERA



@dataclass
class PremissasExpansao:
    capex_ref_rs: float = 80e6         # planta de biogás + purificação para 20 mil Nm3/dia (~R$ 4 mil por Nm3/dia)
    capex_ref_nm3_dia: float = 20_000.0
    expoente_escala: float = 0.7
    capex_gasoduto_km: float = 3.0e6
    capex_estacao_injecao: float = 2.0e6
    capex_ramal_distribuicao_km: float = 1.5e6
    capex_gnc: float = 8.0e6           # compressão + carretas
    capex_rede_local_km: float = 2.5e6
    km_max_rede_local: float = 15.0
    capex_posto_frota: float = 1.5e6
    capex_frota_por_nm3_dia: float = 1_500.0  # conversão de caminhões e máquinas
    custo_biodigestao: float = 0.40     # R$/Nm3: operação do biodigestor e manejo do substrato
    opex_fixo_frac: float = 0.03        # do capex, por ano
    dias_ano: float = 330.0
    anos: int = 15
    taxa: float = 0.12


def _crf(taxa: float, anos: int) -> float:
    return taxa * (1 + taxa) ** anos / ((1 + taxa) ** anos - 1)


ROTAS_PRINCIPAIS = ["injecao_transporte", "distribuidora", "gnc_caminhao", "rede_local"]


def _rota_principal(c: pd.Series, rota: str, p: Precos, k: Custos, pr: PremissasExpansao):
    """(capex da rota, preço R$/Nm3, custo variável da rota R$/Nm3) ou None se inviável."""
    if rota == "injecao_transporte":
        return pr.capex_estacao_injecao + pr.capex_gasoduto_km * c["km_gasoduto"], p.biometano_injecao, k.injecao
    if rota == "distribuidora":
        return pr.capex_ramal_distribuicao_km * c["km_rede_distribuicao"], p.biometano_distribuidora, k.distribuidora
    if rota == "gnc_caminhao":
        return pr.capex_gnc, p.biometano_gnc, k.compressao_gnc + k.frete_nm3_km * c["km_cliente"]
    if rota == "rede_local":
        if c["km_cliente"] > pr.km_max_rede_local:
            return None
        return pr.capex_rede_local_km * c["km_cliente"], p.biometano_rede_local, k.rede_local
    if rota == "nenhuma":
        return 0.0, 0.0, 0.0
    raise ValueError(rota)


def avaliar_rota(c: pd.Series, rota: str, p: Precos, k: Custos, pr: PremissasExpansao,
                 cgob_ok: bool, usar_frota: bool = True) -> dict | None:
    """VPL, TIR e custo nivelado de uma configuração.

    A frota própria (quando liberada e quando o local tem frota) consome
    primeiro; o restante vai para a rota principal. Com rota "nenhuma", a
    planta é dimensionada só para a frota.
    """
    r = _rota_principal(c, rota, p, k, pr)
    if r is None:
        return None
    capex_r, preco_r, custo_r = r
    frota = float(c.get("frota_nm3_dia", 0.0)) if usar_frota else 0.0
    nm3 = c["nm3_dia"] if rota != "nenhuma" else min(c["nm3_dia"], frota)
    if nm3 <= 0:
        return None
    frota = min(frota, nm3)
    resto = nm3 - frota
    cg = p.cgob / FATORES["nm3_por_cgob"] if cgob_ok else 0.0
    capex_planta = pr.capex_ref_rs * (nm3 / pr.capex_ref_nm3_dia) ** pr.expoente_escala
    capex_frota = (pr.capex_posto_frota + pr.capex_frota_por_nm3_dia * frota) if frota > 0 else 0.0
    capex = capex_planta + (capex_r if resto > 0 else 0.0) + capex_frota
    base = k.upgrading + pr.custo_biodigestao
    m_frota = p.diesel_l * FATORES["litro_diesel_por_nm3_biometano"] - k.compressao_gnc - k.conversao_frota - base
    m_rota = preco_r - custo_r - base + cg
    vol_f, vol_r = frota * pr.dias_ano, resto * pr.dias_ano
    fluxo = vol_f * m_frota + vol_r * m_rota - pr.opex_fixo_frac * capex
    fator_vp = (1 - (1 + pr.taxa) ** -pr.anos) / pr.taxa
    vpl = -capex + fluxo * fator_vp
    vol = vol_f + vol_r
    custo_var = (vol_f * (k.compressao_gnc + k.conversao_frota) + vol_r * custo_r) / vol + base
    lcob = (capex * _crf(pr.taxa, pr.anos) + pr.opex_fixo_frac * capex) / vol + custo_var
    nome = rota if frota == 0 else (f"frota + {rota}" if rota != "nenhuma" else "só frota")
    return {"rota": nome, "rota_principal": rota, "capex": capex, "fluxo_ano": fluxo, "vpl": vpl,
            "tir": _tir(capex, fluxo, pr.anos), "custo_nivelado": lcob, "volume_ano": vol}


def _tir(capex: float, fluxo: float, anos: int) -> float:
    if fluxo <= 0:
        return float("nan")
    lo, hi = -0.99, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        vp = fluxo * (1 - (1 + mid) ** -anos) / mid if abs(mid) > 1e-9 else fluxo * anos
        if vp > capex:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def planejar(candidatos: pd.DataFrame, precos: Precos | None = None, custos: Custos | None = None,
             premissas: PremissasExpansao | None = None, regras: list[Regra] | None = None) -> pd.DataFrame:
    precos, custos = precos or Precos(), custos or Custos()
    premissas = premissas or PremissasExpansao()
    if regras is None:
        regras, _ = carregar_regras()
    linhas = []
    for _, c in candidatos.iterrows():
        uf = c["uf"]
        cgob_ok = regra_para(regras, uf, "cgob").status in LIBERA
        hoje, liberado = [], []
        frota_ok = regra_para(regras, uf, "frota_propria").status in LIBERA
        for rota in ROTAS_PRINCIPAIS + ["nenhuma"]:
            st = "permitido" if rota == "nenhuma" else regra_para(regras, uf, rota).status
            r = avaliar_rota(c, rota, precos, custos, premissas, cgob_ok, usar_frota=frota_ok)
            if r is None or (rota == "nenhuma" and not frota_ok):
                continue
            r["status"] = st
            (hoje if st in LIBERA else liberado).append(r)
        melhor_hoje = max(hoje, key=lambda d: d["vpl"]) if hoje else None
        melhor_total = max(hoje + liberado, key=lambda d: d["vpl"]) if (hoje + liberado) else None
        vpl_hoje = melhor_hoje["vpl"] if melhor_hoje else float("nan")
        ganho_barreira = (melhor_total["vpl"] - (vpl_hoje if melhor_hoje else 0.0)) if melhor_total else 0.0
        travado = (melhor_total is not None and melhor_total["vpl"] > 0
                   and (melhor_hoje is None or melhor_hoje["vpl"] <= 0))
        linhas.append({
            "nome": c["nome"], "uf": uf, "substrato": c["substrato"], "nm3_dia": c["nm3_dia"],
            "melhor_rota_hoje": melhor_hoje["rota"] if melhor_hoje else "nenhuma",
            "vpl_hoje": vpl_hoje,
            "tir_hoje": melhor_hoje["tir"] if melhor_hoje else float("nan"),
            "capex_hoje": melhor_hoje["capex"] if melhor_hoje else float("nan"),
            "custo_nivelado_hoje": melhor_hoje["custo_nivelado"] if melhor_hoje else float("nan"),
            "melhor_rota_sem_barreira": melhor_total["rota"] if melhor_total else "nenhuma",
            "vpl_sem_barreira": melhor_total["vpl"] if melhor_total else float("nan"),
            "valor_da_barreira": max(ganho_barreira, 0.0),
            "capex_sem_barreira": melhor_total["capex"] if melhor_total else float("nan"),
            "travado_por_regra": bool(travado),
            "viavel_hoje": bool(melhor_hoje is not None and melhor_hoje["vpl"] > 0),
        })
    df = pd.DataFrame(linhas).sort_values("vpl_sem_barreira", ascending=False).reset_index(drop=True)
    return df


def resumo_nacional(plano: pd.DataFrame) -> dict:
    viaveis = plano[plano["viavel_hoje"]]
    travados = plano[plano["travado_por_regra"]]
    return {
        "candidatos": int(len(plano)),
        "viaveis_hoje": int(len(viaveis)),
        "investimento_viavel_hoje": float(viaveis["capex_hoje"].sum()),
        "travados_por_regra": int(len(travados)),
        "investimento_travado": float(travados["capex_sem_barreira"].sum()),
        "valor_total_das_barreiras": float(plano["valor_da_barreira"].sum()),
        "biometano_viavel_nm3_dia": float(viaveis["nm3_dia"].sum()),
        "biometano_travado_nm3_dia": float(travados["nm3_dia"].sum()),
    }


def candidatos_demo() -> pd.DataFrame:
    """Locais FICTÍCIOS para demonstração (não são projetos reais)."""
    return pd.DataFrame([
        ["Usina A (vinhaça)", "SP", "vinhaça e torta", 45_000, 6, 4, 150, 25_000],
        ["Usina B (vinhaça)", "GO", "vinhaça e torta", 38_000, 60, 40, 180, 22_000],
        ["Usina C (milho)", "MT", "vinhaça de milho", 30_000, 220, 200, 250, 18_000],
        ["Usina D (vinhaça)", "MS", "vinhaça e torta", 28_000, 35, 30, 90, 15_000],
        ["Usina E (vinhaça)", "PE", "vinhaça e torta", 18_000, 25, 12, 10, 9_000],
        ["Usina F (vinhaça)", "MG", "vinhaça e torta", 25_000, 40, 18, 60, 12_000],
        ["Polo G (dejetos)", "SC", "dejeto suíno", 12_000, 70, 25, 12, 3_000],
        ["Polo H (dejetos)", "PR", "dejeto suíno e aves", 15_000, 50, 8, 30, 4_000],
        ["Aterro I", "BA", "resíduo urbano", 22_000, 15, 10, 20, 0],
        ["Usina J (vinhaça)", "AL", "vinhaça e torta", 16_000, 30, 20, 14, 8_000],
        ["Polo K (dejetos)", "RS", "dejeto suíno", 10_000, 90, 35, 8, 2_500],
        ["Aterro L", "CE", "resíduo urbano", 14_000, 20, 6, 25, 0],
    ], columns=["nome", "uf", "substrato", "nm3_dia", "km_gasoduto", "km_rede_distribuicao", "km_cliente", "frota_nm3_dia"])
