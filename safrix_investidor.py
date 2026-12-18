"""Modelo financeiro do negócio Safrix, para conversas com investidores.

Tudo de baixo para cima e com premissas explícitas, para que o investidor
possa trocar qualquer número e ver o efeito:

- `mercado`: TAM, SAM e SOM a partir de unidades, preço por usina e da
  camada financeira (lastro de CPR).
- `projetar`: usinas, ARR, receita, margem bruta, EBITDA e caixa, ano a ano,
  em três cenários.
- `unit_economics`: CAC, LTV, LTV/CAC, payback, NRR e Regra de 40.
- `rodada`: quanto captar para chegar ao ponto de equilíbrio com folga, e em
  que marcos.

Todas as premissas padrão são estimativas do autor para discussão, não
promessa de resultado.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd


@dataclass
class PremissasNegocio:
    anos: tuple[int, ...] = (2027, 2028, 2029, 2030, 2031, 2032)
    novas_usinas: tuple[int, ...] = (1, 4, 8, 11, 13, 15)
    churn_anual: float = 0.05
    acv_assinatura: float = 480_000.0          # R$ 40 mil/mês por usina
    fracao_primeiro_ano: float = 0.6           # piloto de 90 dias e entrada no meio do ano
    expansao_anual: float = 0.15               # módulos novos por usina (lastro, rotas, expansão)
    teto_expansao: float = 0.6
    dossies_por_usina_ativa: float = 0.3       # dossiês de projeto por usina por ano
    preco_dossie: float = 250_000.0
    lastro_por_usina: float = 60e6             # R$ de lastro monitorado por usina que adota o módulo
    adocao_lastro: tuple[float, ...] = (0.0, 0.3, 0.5, 0.6, 0.65, 0.7)
    tarifa_originacao: float = 0.01            # sobre lastro novo
    tarifa_monitoramento: float = 0.003        # ao ano, sobre o saldo
    fracao_via_parceiro: float = 0.5           # clientes trazidos pela Senior/GAtec
    repasse_parceiro: float = 0.20
    cogs_software: float = 0.18                # nuvem, suporte, implantação
    cogs_financeiro: float = 0.30              # verificação, dados de mercado, jurídico
    equipe: tuple[int, ...] = (8, 16, 26, 34, 40, 46)
    custo_pessoa_ano: float = 360_000.0          # custo carregado médio
    outros_opex_sobre_folha: float = 0.25
    marketing_por_nova_usina: float = 150_000.0
    custos_fixos_ano: float = 1_000_000.0      # nuvem base, segurança (ISO 27001), jurídico, certificação
    fracao_folha_vendas: float = 0.30          # parte da equipe em vendas e marketing


CENARIOS = {
    "pessimista": dict(mult_usinas=0.6, churn_anual=0.10, expansao_anual=0.08),
    "base": dict(mult_usinas=1.0),
    "otimista": dict(mult_usinas=1.4, expansao_anual=0.20),
}


def cenario(nome: str, base: PremissasNegocio | None = None) -> PremissasNegocio:
    base = base or PremissasNegocio()
    c = dict(CENARIOS[nome])
    m = c.pop("mult_usinas", 1.0)
    p = replace(base, **c)
    return replace(p, novas_usinas=tuple(int(round(n * m)) for n in base.novas_usinas))


# ---------------------------------------------------------------------------
# Mercado
# ---------------------------------------------------------------------------
@dataclass
class PremissasMercado:
    usinas_cana: int = 345                     # unidades produtoras (UNICA)
    usinas_milho: int = 35                     # etanol de milho hoje (UNICA); 61 previstas até 2030
    plantas_biometano: int = 41                # em autorização (ABiogás)
    acv_biometano: float = 240_000.0
    valor_etanol_ano: float = 110e9            # 41,88 bi L x ~R$ 2,68/L (estimativa)
    fracao_financiavel_cpr: float = 0.10       # parte do valor que vira CPR com lastro de bioenergia
    fracao_sam_usinas: float = 0.55            # Centro-Sul, usinas acima de 2 Mt de cana
    latam_usinas: int = 260                    # usinas de cana e etanol na América Latina fora do Brasil (estimativa)
    acv_latam: float = 300_000.0


def mercado(pm: PremissasMercado | None = None, pn: PremissasNegocio | None = None) -> dict:
    pm, pn = pm or PremissasMercado(), pn or PremissasNegocio()
    acv_cheio = pn.acv_assinatura * (1 + pn.teto_expansao / 2)
    software_br = (pm.usinas_cana + pm.usinas_milho) * acv_cheio + pm.plantas_biometano * pm.acv_biometano
    lastro_br = pm.valor_etanol_ano * pm.fracao_financiavel_cpr
    financeiro_br = lastro_br * pn.tarifa_originacao + lastro_br * pn.tarifa_monitoramento
    latam = pm.latam_usinas * pm.acv_latam
    tam = software_br + financeiro_br + latam
    sam = (software_br + financeiro_br) * pm.fracao_sam_usinas
    proj = projetar(pn)
    som = float(proj["receita"].iloc[4])
    return {"tam": tam, "sam": sam, "som_ano5": som,
            "partes": {"software Brasil": software_br, "camada financeira Brasil": financeiro_br,
                       "América Latina": latam},
            "lastro_financiavel_br": lastro_br}


# ---------------------------------------------------------------------------
# Projeção
# ---------------------------------------------------------------------------
def projetar(p: PremissasNegocio | None = None) -> pd.DataFrame:
    p = p or PremissasNegocio()
    linhas = []
    coortes: list[list[float]] = []            # [usinas, idade]
    saldo_lastro = 0.0
    caixa = 0.0
    receita_ant = 0.0
    for i, ano in enumerate(p.anos):
        for c in coortes:
            c[0] *= (1 - p.churn_anual)
            c[1] += 1
        novas = p.novas_usinas[i]
        coortes.append([float(novas), 0])
        ativas = sum(c[0] for c in coortes)
        assinatura = 0.0
        arr = 0.0
        for n, idade in coortes:
            mult = 1 + min(p.expansao_anual * idade, p.teto_expansao)
            fr = p.fracao_primeiro_ano if idade == 0 else 1.0
            assinatura += n * p.acv_assinatura * mult * fr
            arr += n * p.acv_assinatura * mult
        dossies = ativas * p.dossies_por_usina_ativa * p.preco_dossie
        lastro_alvo = ativas * p.adocao_lastro[i] * p.lastro_por_usina
        lastro_novo = max(lastro_alvo - saldo_lastro, 0.0) + saldo_lastro * 0.5   # metade do saldo é renovada a cada ano
        saldo_lastro = lastro_alvo
        financeiro = lastro_novo * p.tarifa_originacao + saldo_lastro * p.tarifa_monitoramento
        receita_bruta = assinatura + dossies + financeiro
        repasse = (assinatura + dossies) * p.fracao_via_parceiro * p.repasse_parceiro
        receita = receita_bruta - repasse
        cogs = (assinatura + dossies) * p.cogs_software + financeiro * p.cogs_financeiro
        lucro_bruto = receita - cogs
        folha = p.equipe[i] * p.custo_pessoa_ano
        opex = folha * (1 + p.outros_opex_sobre_folha) + novas * p.marketing_por_nova_usina + p.custos_fixos_ano
        ebitda = lucro_bruto - opex
        caixa += ebitda
        crescimento = (receita / receita_ant - 1) if receita_ant > 0 else None
        linhas.append({"ano": ano, "novas_usinas": novas, "usinas_ativas": ativas, "arr_assinatura": arr,
                       "assinatura": assinatura, "dossies": dossies, "lastro_monitorado": saldo_lastro,
                       "receita_financeira": financeiro, "repasse_parceiro": repasse, "receita": receita,
                       "margem_bruta": lucro_bruto / receita if receita else 0.0, "opex": opex, "ebitda": ebitda,
                       "margem_ebitda": ebitda / receita if receita else None, "caixa_acumulado": caixa,
                       "crescimento": crescimento, "vendas_marketing": folha * p.fracao_folha_vendas
                       + novas * p.marketing_por_nova_usina, "equipe": p.equipe[i]})
        receita_ant = receita
    return pd.DataFrame(linhas)


def unit_economics(p: PremissasNegocio | None = None, df: pd.DataFrame | None = None) -> dict:
    p = p or PremissasNegocio()
    df = df if df is not None else projetar(p)
    tot_novas = df["novas_usinas"].sum()
    cac = df["vendas_marketing"].sum() / tot_novas if tot_novas else float("nan")
    acv_liq = p.acv_assinatura * (1 - p.fracao_via_parceiro * p.repasse_parceiro)
    mb = float(df["margem_bruta"].iloc[-1])
    vida = min(1 / p.churn_anual, 10)
    # LTV com expansão média ao longo da vida
    exp_media = np.mean([1 + min(p.expansao_anual * k, p.teto_expansao) for k in range(int(vida))])
    ltv = acv_liq * exp_media * mb * vida
    payback_meses = cac / (acv_liq * mb / 12)
    nrr = (1 - p.churn_anual) * (1 + p.expansao_anual)
    ult = df.iloc[-1]
    regra40 = (ult["crescimento"] or 0) + (ult["margem_ebitda"] or 0)
    return {"cac": cac, "acv_liquido": acv_liq, "margem_bruta": mb, "ltv": ltv, "ltv_cac": ltv / cac,
            "payback_meses": payback_meses, "nrr": nrr, "regra_de_40": regra40,
            "ganho_cliente_por_real": None}


def rodada(p: PremissasNegocio | None = None, folga: float = 0.25, meses_runway_minimos: int = 18) -> dict:
    """Capital para chegar ao EBITDA positivo com folga, e os marcos de cada etapa."""
    df = projetar(p)
    pior = float(df["caixa_acumulado"].min())
    necessidade = -pior * (1 + folga) if pior < 0 else 0.0
    ano_equilibrio = next((int(r.ano) for r in df.itertuples() if r.ebitda > 0), None)
    # seed: chegar ao fim do 2º ano (marcos da Série A) com folga
    seed = max(-float(df["caixa_acumulado"].iloc[:2].min()) * (1 + folga), 0.0)
    marcos_seed = {"usinas pagantes": int(round(df["usinas_ativas"].iloc[1])),
                   "ARR (R$)": float(df["arr_assinatura"].iloc[1]),
                   "lastro monitorado (R$)": float(df["lastro_monitorado"].iloc[1])}
    return {"capital_total": necessidade, "ano_equilibrio": ano_equilibrio, "seed_sugerida": seed,
            "serie_a_sugerida": max(necessidade - seed, 0.0), "marcos_para_serie_a": marcos_seed,
            "uso_dos_recursos": {"produto e engenharia": 0.45, "pilotos e vendas": 0.30,
                                 "certificação, jurídico e dados": 0.15, "reserva": 0.10}}


def comparar_cenarios(base: PremissasNegocio | None = None) -> pd.DataFrame:
    linhas = []
    for nome in CENARIOS:
        p = cenario(nome, base)
        df = projetar(p)
        ue = unit_economics(p, df)
        rd = rodada(p)
        linhas.append({"cenario": nome, "usinas_ano5": df["usinas_ativas"].iloc[4],
                       "receita_ano5": df["receita"].iloc[4], "arr_ano5": df["arr_assinatura"].iloc[4],
                       "lastro_ano5": df["lastro_monitorado"].iloc[4], "ebitda_ano5": df["ebitda"].iloc[4],
                       "capital_necessario": rd["capital_total"], "ano_equilibrio": rd["ano_equilibrio"],
                       "ltv_cac": ue["ltv_cac"], "payback_meses": ue["payback_meses"], "nrr": ue["nrr"]})
    return pd.DataFrame(linhas)


def valor_de_referencia(receita_anual: float, multiplos: tuple[float, float] = (3.0, 8.0)) -> tuple[float, float]:
    """Faixa ilustrativa por múltiplo de receita. Não é avaliação nem recomendação."""
    return receita_anual * multiplos[0], receita_anual * multiplos[1]
