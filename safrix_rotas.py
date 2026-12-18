"""Novas rotas de combustível: viabilidade financeira por país.

Responde, para uma usina brasileira: "vale a pena transformar parte do meu
etanol, bagaço, CO2 ou biometano em SAF, metanol ou crédito de remoção, e
para qual mercado?".

Para cada rota (ATJ 1G, ATJ 2G, E2G, BECCS, bio-metanol, e-metanol) e cada
mercado (Brasil, UE, EUA, Japão, Índia, navegação, remoção voluntária):

1. Elegibilidade: a rota vale naquele mercado? (ex.: a UE exclui SAF de
   etanol de cana 1G; o 45Z dos EUA exclui etanol brasileiro desde 2026).
2. Fluxo anual: receita menos custo variável, já descontado o custo de
   oportunidade (o etanol, o bagaço ou o biometano que deixam de ser vendidos).
3. VPL, TIR, payback e o preço de equilíbrio do produto.
4. Probabilidade de VPL positivo (Monte Carlo de preço, capex, insumo e câmbio).
5. Ganho por tonelada de cana: a medida que o diretor da usina entende.

Os dados ficam em rotas_combustiveis.json, com fonte e data; valores
marcados como hipótese precisam ser trocados por cotações e projetos reais.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ARQ = Path(__file__).parent / "rotas_combustiveis.json"
DENS_ETANOL = 0.789  # t/m3


def carregar(caminho: str | Path | None = None) -> dict:
    return json.loads(Path(caminho or ARQ).read_text(encoding="utf-8"))


def _v(x):
    return x["valor"] if isinstance(x, dict) and "valor" in x else x


@dataclass
class BaseUsina:
    """Escala da usina e quanto de cada insumo vai para a rota nova."""
    cana_t_safra: float = 4_000_000
    etanol_m3_ano: float = 250_000
    bagaco_excedente_t_ano: float = 100_000
    biometano_nm3_ano: float = 45_000 * 330
    fracao_etanol_atj: float = 0.30
    fracao_biometano_metanol: float = 1.0
    emetanol_t_ano: float = 20_000
    fracao_co2_remocao: float = 0.5   # parte do CO2 vendida como remoção; o resto vira CBIO


def premissas(dados: dict) -> dict[str, float]:
    return {k: float(_v(v)) for k, v in dados["premissas"].items()}


def _preco_produto(merc: dict, produto: str, P: dict) -> float | None:
    p = merc.get("produtos", {}).get(produto)
    if not p:
        return None
    if "preco_eur_t" in p:
        return p["preco_eur_t"] * P["eur_brl"]
    if "preco_usd_t" in p:
        return p["preco_usd_t"] * P["usd_brl"]
    if "preco_brl_m3" in p:
        return p["preco_brl_m3"]
    return None


def fluxos(rota: str, mercado: str, base: BaseUsina, dados: dict, P: dict | None = None,
           mult_preco: float = 1.0) -> dict:
    """Quantidades e valores anuais da rota num mercado (R$, por ano)."""
    P = P or premissas(dados)
    t = dados["tecnologias"][rota]
    m = dados["mercados"][mercado]
    usd = P["usd_brl"]
    r: dict = {"rota": rota, "mercado": mercado, "outros": 0.0}

    if rota in ("atj_1g", "atj_2g"):
        if rota == "atj_1g":
            m3 = base.etanol_m3_ano * base.fracao_etanol_atj
            custo_op = m3 * (P["etanol_hidratado_brl_m3"] + P["cbio_por_m3_etanol_1g"] * P["cbio_brl"])
            capex_extra, opex_extra = 0.0, 0.0
        else:
            m3 = base.bagaco_excedente_t_ano * _v(t["rendimento_m3_e2g_por_t_bagaco"])
            e2g = dados["tecnologias"]["e2g"]
            custo_op = base.bagaco_excedente_t_ano * _v(e2g["mwh_por_t_bagaco_cogeracao"]) * P["energia_brl_mwh"]
            capex_extra = m3 * _v(t["capex_e2g_brl_por_m3_ano"])
            opex_extra = m3 * _v(t["opex_e2g_brl_por_m3"])
        t_hc = m3 * DENS_ETANOL * t["rendimento_t_hidrocarboneto_por_t_etanol"]
        saf = t_hc * t["fracao_saf"]
        r.update(q=saf, unidade="t de SAF", preco=(_preco_produto(m, "saf_t", P) or 0.0) * mult_preco,
                 outros=(t_hc - saf) * P["diesel_renovavel_brl_t"],
                 custo_var=custo_op + opex_extra + t_hc * _v(t["opex_usd_por_t"]) * usd,
                 capex=capex_extra + t_hc * _v(t["capex_usd_por_t_ano"]) * usd)
    elif rota == "e2g":
        m3 = base.bagaco_excedente_t_ano * _v(t["rendimento_m3_e2g_por_t_bagaco"])
        preco = (_preco_produto(m, "etanol_2g_m3", P) or P["etanol_hidratado_brl_m3"]) * (1 + _v(t["premio_sobre_1g"]))
        r.update(q=m3, unidade="m³ de E2G", preco=preco * mult_preco,
                 outros=m3 * _v(t["cbio_por_m3"]) * P["cbio_brl"],
                 custo_var=base.bagaco_excedente_t_ano * _v(t["mwh_por_t_bagaco_cogeracao"]) * P["energia_brl_mwh"]
                 + m3 * _v(t["opex_brl_por_m3"]),
                 capex=m3 * _v(t["capex_brl_por_m3_ano"]))
    elif rota == "beccs":
        co2 = base.etanol_m3_ano * t["t_co2_por_m3_etanol"] * t["fracao_capturada"]
        preco_cbio = _v(t["cbio_por_t_co2_capturado"]) * P["cbio_brl"]
        if mercado == "REMOCAO_VOL":
            # cada tonelada vai para UM destino: crédito de remoção OU CBIO (vedação à dupla contagem)
            fr = base.fracao_co2_remocao
            preco = fr * _preco_produto(m, "co2_t", P) + (1 - fr) * preco_cbio
        else:
            preco = preco_cbio
        r.update(q=co2, unidade="t de CO2", preco=preco * mult_preco,
                 custo_var=co2 * _v(t["opex_brl_por_t"]), capex=co2 * _v(t["capex_brl_por_t_ano"]))
    elif rota == "biometanol":
        nm3 = base.biometano_nm3_ano * base.fracao_biometano_metanol
        q = nm3 / _v(t["nm3_por_t_metanol"])
        r.update(q=q, unidade="t de metanol", preco=(_preco_produto(m, "metanol_t", P) or 0.0) * mult_preco,
                 custo_var=nm3 * P["biometano_brl_nm3"] + q * _v(t["opex_usd_por_t"]) * usd,
                 capex=q * _v(t["capex_usd_por_t_ano"]) * usd)
    elif rota == "emetanol":
        q = base.emetanol_t_ano
        co2_disp = base.etanol_m3_ano * dados["tecnologias"]["beccs"]["t_co2_por_m3_etanol"]
        q = min(q, co2_disp / t["t_co2_por_t_metanol"])
        r.update(q=q, unidade="t de e-metanol", preco=(_preco_produto(m, "emetanol_t", P) or 0.0) * mult_preco,
                 custo_var=q * t["mwh_por_t_metanol"] * P["eletricidade_eletrolise_brl_mwh"]
                 + q * _v(t["opex_usd_por_t"]) * usd,
                 capex=q * _v(t["capex_usd_por_t_ano"]) * usd)
    else:
        raise KeyError(rota)
    r["receita"] = r["q"] * r["preco"] + r["outros"]
    r["opex_fixo"] = 0.03 * r["capex"]
    r["fluxo_anual"] = r["receita"] - r["custo_var"] - r["opex_fixo"]
    return r


def _anuidade(taxa: float, n: int) -> float:
    return (1 - (1 + taxa) ** -n) / taxa


def _tir(capex: float, fluxo: float, n: int) -> float | None:
    if fluxo <= 0:
        return None
    lo, hi = -0.99, 5.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if -capex + fluxo * _anuidade(mid, n) > 0 if mid != 0 else -capex + fluxo * n > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def elegivel(rota: str, mercado: str, dados: dict) -> tuple[bool, str]:
    t, m = dados["tecnologias"][rota], dados["mercados"][mercado]
    ok = m.get("elegivel", {}).get(t["insumo"], False)
    if not ok:
        return False, m["regra"]
    if _preco_produto(m, t["produto"], premissas(dados)) is None and rota not in ("e2g", "beccs"):
        return False, "mercado sem preço para este produto"
    return True, m.get("nota_elegibilidade", "")


def avaliar(rota: str, mercado: str, base: BaseUsina | None = None, dados: dict | None = None,
            n_mc: int = 1000, seed: int = 3) -> dict:
    dados = dados or carregar()
    base = base or BaseUsina()
    P = premissas(dados)
    n, taxa = int(P["vida_util_anos"]), P["taxa_desconto_real"]
    a = _anuidade(taxa, n)
    ok, motivo = elegivel(rota, mercado, dados)
    f = fluxos(rota, mercado, base, dados, P)
    vpl = -f["capex"] + f["fluxo_anual"] * a
    # preço de equilíbrio: VPL = 0
    eq = (f["capex"] / a + f["custo_var"] + f["opex_fixo"] - f["outros"]) / f["q"] if f["q"] else None
    # Monte Carlo
    rng = np.random.default_rng(seed)
    vpls = []
    for _ in range(n_mc if ok else 0):
        Pm = dict(P)
        fx = float(np.exp(0.12 * rng.standard_normal() - 0.0072))
        Pm["usd_brl"] *= fx; Pm["eur_brl"] *= fx
        for k in ("etanol_hidratado_brl_m3", "biometano_brl_nm3", "energia_brl_mwh", "cbio_brl"):
            Pm[k] *= float(np.exp(0.15 * rng.standard_normal() - 0.01125))
        fm = fluxos(rota, mercado, base, dados, Pm, mult_preco=float(np.exp(0.25 * rng.standard_normal() - 0.03125)))
        capex = fm["capex"] * float(np.clip(rng.normal(1.0, 0.15), 0.7, 1.5))
        vpls.append(-capex + (fm["receita"] - fm["custo_var"] - 0.03 * capex) * a)
    t = dados["tecnologias"][rota]
    return {
        "rota": rota, "tecnologia": t["nome"], "mercado": mercado, "mercado_nome": dados["mercados"][mercado]["nome"],
        "elegivel": ok, "motivo": motivo, "trl": t["trl"], "no_mundo": t["no_mundo"],
        "quantidade": f["q"], "unidade": f["unidade"], "capex": f["capex"], "fluxo_anual": f["fluxo_anual"],
        "vpl": vpl if ok else None, "tir": _tir(f["capex"], f["fluxo_anual"], n) if ok else None,
        "payback_anos": f["capex"] / f["fluxo_anual"] if ok and f["fluxo_anual"] > 0 else None,
        "preco_atual": f["preco"] if ok else None, "preco_equilibrio": eq,
        "prob_vpl_positivo": float(np.mean(np.array(vpls) > 0)) if vpls else None,
        "r_por_t_cana": (vpl / a) / base.cana_t_safra if ok else None,   # ganho anual equivalente, já pagando o capital
        "fonte_tecnologia": t["fonte"], "fonte_mercado": dados["mercados"][mercado]["fonte"],
    }


def comparar(base: BaseUsina | None = None, dados: dict | None = None, n_mc: int = 600) -> pd.DataFrame:
    """Todas as rotas em todos os mercados mapeados, das melhores para as piores."""
    dados = dados or carregar()
    linhas = [avaliar(r, m, base, dados, n_mc=n_mc)
              for r, mercados in dados["rotas_por_mercado"].items() for m in mercados]
    df = pd.DataFrame(linhas)
    df["_ordem"] = df["vpl"].fillna(-np.inf)
    return df.sort_values(["elegivel", "_ordem"], ascending=[False, False]).drop(columns="_ordem").reset_index(drop=True)


def radar(dados: dict | None = None, hoje: date | None = None, dias_validade: int = 120) -> pd.DataFrame:
    """Uma linha por mercado: regra, data da informação e se está vencida."""
    dados = dados or carregar()
    hoje = hoje or date.today()
    linhas = []
    for k, m in dados["mercados"].items():
        idade = (hoje - date.fromisoformat(m["atualizado"])).days
        rotas = [r for r, ms in dados["rotas_por_mercado"].items() if k in ms]
        linhas.append({"mercado": m["nome"], "regra": m["regra"], "rotas": ", ".join(rotas),
                       "atualizado": m["atualizado"], "dias": idade, "revisar": idade > dias_validade,
                       "fonte": m["fonte"]})
    return pd.DataFrame(linhas)


def sensibilidade(rota: str, mercado: str, base: BaseUsina | None = None, dados: dict | None = None,
                  variacao: float = 0.2) -> pd.DataFrame:
    """VPL com cada premissa principal 20% acima e abaixo."""
    dados = dados or carregar()
    base = base or BaseUsina()
    P0 = premissas(dados)
    a = _anuidade(P0["taxa_desconto_real"], int(P0["vida_util_anos"]))

    def vpl(P, mult=1.0, capex_mult=1.0):
        f = fluxos(rota, mercado, base, dados, P, mult_preco=mult)
        c = f["capex"] * capex_mult
        return -c + (f["receita"] - f["custo_var"] - 0.03 * c) * a
    v0 = vpl(P0)
    linhas = [{"premissa": "preço do produto", "baixo": vpl(P0, 1 - variacao), "alto": vpl(P0, 1 + variacao)},
              {"premissa": "capex", "baixo": vpl(P0, capex_mult=1 + variacao), "alto": vpl(P0, capex_mult=1 - variacao)}]
    for k in ("usd_brl", "eur_brl", "etanol_hidratado_brl_m3", "biometano_brl_nm3", "energia_brl_mwh", "cbio_brl",
              "eletricidade_eletrolise_brl_mwh"):
        lo, hi = dict(P0), dict(P0)
        lo[k] *= 1 - variacao; hi[k] *= 1 + variacao
        a1, a2 = vpl(lo), vpl(hi)
        if abs(a1 - v0) > 1 or abs(a2 - v0) > 1:
            linhas.append({"premissa": k, "baixo": min(a1, a2), "alto": max(a1, a2)})
    df = pd.DataFrame(linhas)
    df["amplitude"] = df["alto"] - df["baixo"]
    return df.sort_values("amplitude", ascending=False).reset_index(drop=True).assign(vpl_base=v0)
