"""Saúde financeira de grupos sucroenergéticos: onde está o gargalo e como sair dele.

A lição das grandes reestruturações do setor em 2025–2026: a operação pode
ser boa e a empresa quebrar mesmo assim. Expansão financiada com dívida,
projetos de maturação longa e juros altos deixam a empresa sem folga; aí
uma quebra de safra (seca, incêndio) ou uma queda de preço vira crise.

Este módulo responde, para um grupo com várias usinas:

1. `diagnosticar`: alavancagem, cobertura de juros, geração de caixa,
   meses de caixa e, por usina, se ela cria ou destrói valor (retorno sobre
   o capital contra o custo de capital). Lista os gargalos em português.
2. `estressar`: termômetro de crise. Simula juros, quebra de safra e preço
   juntos e dá a chance de a alavancagem passar do limite e o choque que
   leva até lá ("distância até a crise").
3. `desinvestir`: quais usinas vender para voltar à alavancagem-alvo
   perdendo o mínimo de geração de caixa (otimização inteira), comparado
   com vender as maiores.
4. `capex_seguro`: quanto investimento novo o balanço aguenta com 90% de
   chance de não estourar o limite. É o freio que faltou nos projetos de
   maturação longa.
5. `efeito_safrix`: quanto o plano otimizado, o biometano e o crédito com
   lastro reduzem a alavancagem.

Os números do grupo de demonstração são fictícios.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp


@dataclass
class Unidade:
    nome: str
    uf: str
    moagem_mt: float          # milhões de t de cana por safra
    receita_mi: float
    ebitda_mi: float
    capital_mi: float         # capital empregado (ativo fixo + canavial + giro)
    capex_manut_mi: float     # manutenção e renovação de canavial
    tch: float                # t de cana por hectare
    valor_venda_mi: float | None = None   # oferta conhecida; se None, múltiplo × EBITDA


@dataclass
class Grupo:
    nome: str
    unidades: list[Unidade]
    divida_liquida_mi: float
    caixa_mi: float
    selic: float = 0.15
    spread: float = 0.025
    amortizacoes_mi: list[float] = field(default_factory=lambda: [0.0] * 5)
    capex_expansao_mi: float = 0.0        # projetos em andamento (ex.: plantas novas, E2G)
    anos_ate_retorno: int = 4             # quando o projeto começa a gerar caixa
    ebitda_outros_mi: float = 0.0         # negócios fora das usinas
    imposto: float = 0.25
    custo_capital: float = 0.14           # retorno mínimo exigido sobre o capital
    limite_alavancagem: float = 3.5
    multiplo_venda: float = 5.0           # valor de venda = múltiplo × EBITDA da usina
    tch_referencia: float = 80.0

    @property
    def ebitda(self) -> float:
        return sum(u.ebitda_mi for u in self.unidades) + self.ebitda_outros_mi

    @property
    def juros(self) -> float:
        return self.divida_liquida_mi * (self.selic + self.spread)


def _valor_venda(g: Grupo, u: Unidade) -> float:
    return u.valor_venda_mi if u.valor_venda_mi is not None else g.multiplo_venda * max(u.ebitda_mi, 0.0)


def por_unidade(g: Grupo) -> pd.DataFrame:
    linhas = []
    for u in g.unidades:
        nopat = (u.ebitda_mi - u.capex_manut_mi) * (1 - g.imposto)
        roic = nopat / u.capital_mi if u.capital_mi else 0.0
        linhas.append({"usina": u.nome, "uf": u.uf, "moagem_mt": u.moagem_mt, "ebitda_mi": u.ebitda_mi,
                       "margem_ebitda": u.ebitda_mi / u.receita_mi if u.receita_mi else 0.0,
                       "retorno_capital": roic, "valor_criado_mi": nopat - g.custo_capital * u.capital_mi,
                       "tch": u.tch, "valor_venda_mi": _valor_venda(g, u)})
    return pd.DataFrame(linhas).sort_values("valor_criado_mi").reset_index(drop=True)


def indicadores(g: Grupo) -> dict:
    e = g.ebitda
    capex_manut = sum(u.capex_manut_mi for u in g.unidades)
    impostos = max(e - g.juros - capex_manut, 0.0) * g.imposto
    fcl = e - g.juros - capex_manut - g.capex_expansao_mi - impostos
    servico = g.juros + (g.amortizacoes_mi[0] if g.amortizacoes_mi else 0.0)
    return {
        "ebitda_mi": e, "divida_liquida_mi": g.divida_liquida_mi, "juros_mi": g.juros,
        "alavancagem": g.divida_liquida_mi / e if e > 0 else float("inf"),
        "cobertura_juros": e / g.juros if g.juros else float("inf"),
        "juros_sobre_ebitda": g.juros / e if e > 0 else float("inf"),
        "capex_expansao_sobre_ebitda": g.capex_expansao_mi / e if e > 0 else float("inf"),
        "fluxo_livre_mi": fcl,
        "cobertura_servico_divida": (e - capex_manut - impostos) / servico if servico else float("inf"),
        "meses_de_caixa": (g.caixa_mi / (-fcl / 12)) if fcl < 0 else float("inf"),
    }


def _n(x: float, casas: int = 1) -> str:
    return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(x: float, casas: int = 0) -> str:
    return _n(100 * x, casas) + "%"


def diagnosticar(g: Grupo) -> dict:
    ind = indicadores(g)
    pu = por_unidade(g)
    gargalos = []

    def add(gravidade, tema, texto, acao):
        gargalos.append({"gravidade": gravidade, "tema": tema, "texto": texto, "acao": acao})

    if ind["alavancagem"] > g.limite_alavancagem:
        add("alta", "Dívida", f"Dívida líquida de {_n(ind['alavancagem'])}× o EBITDA, acima do limite de {_n(g.limite_alavancagem)}×.",
            "Ver o caminho de volta ao limite: investir em etapas, ganhos do Safrix e, se preciso, venda de usinas.")
    if ind["juros_sobre_ebitda"] > 0.40:
        add("alta", "Juros", f"Os juros consomem {_pct(ind['juros_sobre_ebitda'])} do EBITDA (Selic {_pct(g.selic, 2)} + {_pct(g.spread, 1)}).",
            "Trocar dívida cara por crédito com garantia (CPR com lastro medido) e alongar prazos.")
    if ind["capex_expansao_sobre_ebitda"] > 0.25 and g.anos_ate_retorno >= 3:
        add("alta", "Investimento", f"Projetos de expansão levam {_pct(ind['capex_expansao_sobre_ebitda'])} do EBITDA e só geram caixa em "
            f"{g.anos_ate_retorno} anos.", "Liberar o investimento em etapas, até o valor que o balanço aguenta.")
    if ind["fluxo_livre_mi"] < 0:
        add("alta", "Caixa", f"Fluxo de caixa livre negativo (R$ {_n(ind['fluxo_livre_mi'], 0)} mi); o caixa dura "
            f"{_n(ind['meses_de_caixa'], 0)} meses.", "Priorizar geração de caixa: plano da semana, estoque, capital de giro.")
    if ind["cobertura_servico_divida"] < 1.2:
        add("media", "Vencimentos", f"A geração cobre só {_n(ind['cobertura_servico_divida'], 2)}× juros e amortizações do ano.",
            "Renegociar o cronograma antes do vencimento, não depois.")
    destroem = pu[pu["valor_criado_mi"] < 0]
    if len(destroem):
        add("media", "Carteira", f"{len(destroem)} de {len(pu)} usinas rendem menos que o custo de capital: "
            + ", ".join(destroem["usina"].head(4)) + ".", "Melhorar, vender ou fechar: ver a venda que destrói menos valor.")
    baixa = pu[pu["tch"] < 0.9 * g.tch_referencia]
    if len(baixa):
        add("media", "Canavial", f"{len(baixa)} usinas com produtividade abaixo de 90% da referência ({_n(g.tch_referencia, 0)} t/ha).",
            "Renovação de canavial e irrigação de salvamento entram no plano antes de expansão.")
    ordem = {"alta": 0, "media": 1, "baixa": 2}
    gargalos.sort(key=lambda x: ordem[x["gravidade"]])
    return {"indicadores": ind, "por_unidade": pu, "gargalos": gargalos}


# ---------------------------------------------------------------------------
# Termômetro de crise
# ---------------------------------------------------------------------------
@dataclass
class Choques:
    selic_dp: float = 0.015           # desvio da Selic em 12 meses (pontos)
    prob_quebra_safra: float = 0.20   # chance de um ano de seca/incêndio
    quebra_min: float = 0.08
    quebra_max: float = 0.20
    preco_dp: float = 0.12            # desvio do preço médio (açúcar e etanol juntos)
    fracao_hedge: float = 0.5         # parte da receita com preço travado (hedge, contratos)
    alavancagem_operacional: float = 2.2   # EBITDA varia 2,2× a receita (custos fixos)


def estressar(g: Grupo, ch: Choques | None = None, n: int = 5000, seed: int = 7) -> dict:
    ch = ch or Choques()
    rng = np.random.default_rng(seed)
    selic = np.clip(g.selic + rng.normal(0, ch.selic_dp, n), 0.02, 0.30)
    quebra = np.where(rng.random(n) < ch.prob_quebra_safra, rng.uniform(ch.quebra_min, ch.quebra_max, n), 0.0)
    preco = rng.normal(0, ch.preco_dp, n) * (1 - ch.fracao_hedge)
    receita_rel = (1 - quebra) * (1 + preco)
    fator = np.maximum(1 + ch.alavancagem_operacional * (receita_rel - 1), -1.0)
    e_usinas = sum(u.ebitda_mi for u in g.unidades)
    ebitda = e_usinas * fator + g.ebitda_outros_mi
    juros = g.divida_liquida_mi * (selic + g.spread)
    capex_manut = sum(u.capex_manut_mi for u in g.unidades)
    fcl = ebitda - juros - capex_manut - g.capex_expansao_mi - np.maximum(ebitda - juros - capex_manut, 0) * g.imposto
    divida_fim = g.divida_liquida_mi - fcl
    alav = np.where(ebitda > 0, divida_fim / np.maximum(ebitda, 1e-9), np.inf)
    rompe = alav > g.limite_alavancagem
    # distância até a crise: queda de EBITDA das usinas que leva ao limite no fim do ano, sem outros choques
    fcl0 = indicadores(g)["fluxo_livre_mi"]
    lo, hi = -0.5, 1.0
    for _ in range(60):
        m = (lo + hi) / 2
        e = e_usinas * (1 - m) + g.ebitda_outros_mi
        f = e - g.juros - capex_manut - g.capex_expansao_mi - max(e - g.juros - capex_manut, 0) * g.imposto
        a = (g.divida_liquida_mi - f) / e if e > 0 else np.inf
        lo, hi = (m, hi) if a <= g.limite_alavancagem else (lo, m)
    e0 = e_usinas + g.ebitda_outros_mi
    f0 = e0 - g.juros - capex_manut - g.capex_expansao_mi - max(e0 - g.juros - capex_manut, 0) * g.imposto
    alav_fim_base = (g.divida_liquida_mi - f0) / e0 if e0 > 0 else float("inf")
    return {"prob_rompe_limite": float(rompe.mean()), "prob_fluxo_negativo": float((fcl < 0).mean()),
            "alavancagem_fim_ano_base": float(alav_fim_base), "rompe_sem_choque": bool(alav_fim_base > g.limite_alavancagem),
            "alavancagem_p50": float(np.median(alav[np.isfinite(alav)])),
            "alavancagem_p90": float(np.quantile(alav[np.isfinite(alav)], 0.9)),
            "queda_ebitda_ate_limite": float(max(lo, 0.0)), "fluxo_livre_base_mi": fcl0,
            "contribuicao": _contribuicao(rompe, selic - g.selic, quebra, preco)}


def _contribuicao(rompe, dselic, quebra, preco) -> dict:
    """Quanto cada choque está presente nos cenários de crise (médias nos cenários que rompem o limite)."""
    if not rompe.any():
        return {}
    return {"selic_media_a_mais_pp": float(dselic[rompe].mean() * 100), "quebra_safra_media": float(quebra[rompe].mean()),
            "preco_medio": float(preco[rompe].mean()), "anos_com_quebra": float((quebra[rompe] > 0).mean())}


# ---------------------------------------------------------------------------
# Desinvestimento ótimo
# ---------------------------------------------------------------------------
def desinvestir(g: Grupo, alvo: float | None = None, desconto_venda: float = 0.10,
               max_fracao_ebitda: float = 0.40) -> dict:
    """Escolhe usinas a vender para a alavancagem (dívida/EBITDA) cair até o alvo destruindo o mínimo de valor.

    Valor de manter a usina i: o caixa que ela gera depois de impostos, perpetuado ao custo de capital,
    w_i = (e_i − m_i)(1 − imposto) / custo_capital. Vender por v_i destrói w_i − v_i (cria, se negativo).
    Restrições: Σ (v_i − alvo·e_i) x_i ≥ DL − alvo·E (alavancagem no alvo) e Σ e_i x_i ≤ máx × E
    (preservar o núcleo). Compara com a regra "vender as maiores primeiro".
    """
    alvo = alvo or g.limite_alavancagem
    us = g.unidades
    v = np.array([_valor_venda(g, u) * (1 - desconto_venda) for u in us])
    e = np.array([u.ebitda_mi for u in us])
    m = np.array([u.capex_manut_mi for u in us])
    manter = (e - m) * (1 - g.imposto) / g.custo_capital
    destroi = manter - v
    precisa = g.divida_liquida_mi - alvo * g.ebitda
    if precisa <= 0:
        return {"necessario": False, "viavel": True, "vender": [], "ebitda_perdido_mi": 0.0, "divida_paga_mi": 0.0,
                "valor_destruido_mi": 0.0, "alavancagem_final": g.divida_liquida_mi / g.ebitda, "comparacao": None}
    cons = [LinearConstraint((v - alvo * e)[None, :], lb=precisa, ub=np.inf),
            LinearConstraint(e[None, :], lb=0, ub=max_fracao_ebitda * g.ebitda)]
    r = milp(c=destroi, constraints=cons, integrality=np.ones(len(us)), bounds=Bounds(0, 1))
    if not r.success:
        return {"necessario": True, "viavel": False, "vender": [],
                "mensagem": f"Vendendo até {max_fracao_ebitda:.0%} do EBITDA não se chega a {alvo:.1f}×: "
                            "é preciso capital novo, conversão de dívida em ações ou um alvo intermediário."}
    x = np.round(r.x).astype(bool)

    def resumo(mask):
        dl = g.divida_liquida_mi - v[mask].sum()
        eb = g.ebitda - e[mask].sum()
        return {"vender": [us[i].nome for i in np.where(mask)[0]], "ebitda_perdido_mi": float(e[mask].sum()),
                "divida_paga_mi": float(v[mask].sum()), "valor_destruido_mi": float(destroi[mask].sum()),
                "alavancagem_final": float(dl / eb) if eb > 0 else float("inf")}
    otimo = resumo(x)
    ordem = np.argsort(-v)
    mask = np.zeros(len(us), bool)
    for i in ordem:
        if (g.divida_liquida_mi - v[mask].sum()) <= alvo * (g.ebitda - e[mask].sum()):
            break
        mask[i] = True
    return {"necessario": True, "viavel": True, **otimo, "comparacao": {"regra_maiores": resumo(mask)}}


def capex_seguro(g: Grupo, prob_max: float = 0.10, ch: Choques | None = None) -> dict:
    """Maior investimento de expansão no ano com chance de romper o limite ≤ prob_max."""
    lo, hi = 0.0, max(g.ebitda, 1.0)
    base = estressar(replace(g, capex_expansao_mi=0.0), ch, n=3000)["prob_rompe_limite"]
    if base > prob_max:
        return {"capex_seguro_mi": 0.0, "prob_sem_capex": base,
                "mensagem": "Mesmo sem expandir, o risco de romper o limite passa do aceitável: primeiro reduzir a dívida."}
    for _ in range(30):
        m = (lo + hi) / 2
        p = estressar(replace(g, capex_expansao_mi=m), ch, n=3000)["prob_rompe_limite"]
        lo, hi = (m, hi) if p <= prob_max else (lo, m)
    return {"capex_seguro_mi": lo, "prob_sem_capex": base, "capex_planejado_mi": g.capex_expansao_mi}


# ---------------------------------------------------------------------------
# Efeito do Safrix
# ---------------------------------------------------------------------------
@dataclass
class AlavancasSafrix:
    ganho_mix: float = 0.008              # receita a mais com o plano otimizado (piloto de demonstração)
    margem_biometano_mi_por_mt: float = 4.0   # EBITDA de biometano por Mt de cana moída
    adesao_biometano: float = 0.5         # fração das usinas que instala biodigestor
    reducao_spread: float = 0.004         # crédito com lastro medido (CPR) no lugar de dívida sem garantia
    fracao_divida_com_lastro: float = 0.3


def efeito_safrix(g: Grupo, a: AlavancasSafrix | None = None) -> dict:
    a = a or AlavancasSafrix()
    antes = indicadores(g)
    d_mix = a.ganho_mix * sum(u.receita_mi for u in g.unidades)
    d_bio = a.margem_biometano_mi_por_mt * a.adesao_biometano * sum(u.moagem_mt for u in g.unidades)
    d_juros = g.divida_liquida_mi * a.fracao_divida_com_lastro * a.reducao_spread
    novo = replace(g, ebitda_outros_mi=g.ebitda_outros_mi + d_mix + d_bio)
    novo = replace(novo, spread=g.spread - a.reducao_spread * a.fracao_divida_com_lastro)
    depois = indicadores(novo)
    return {"ebitda_mix_mi": d_mix, "ebitda_biometano_mi": d_bio, "juros_economizados_mi": d_juros,
            "alavancagem_antes": antes["alavancagem"], "alavancagem_depois": depois["alavancagem"],
            "fluxo_livre_antes_mi": antes["fluxo_livre_mi"], "fluxo_livre_depois_mi": depois["fluxo_livre_mi"]}


def trajetoria(g: Grupo, anos: int = 3, retorno_projeto: float = 0.15) -> pd.DataFrame:
    """Alavancagem no fim de cada ano, no cenário base, para quatro estratégias que se somam."""
    venda = desinvestir(g)
    seguro = capex_seguro(g)["capex_seguro_mi"]
    ef = efeito_safrix(g)

    def rodar(gr: Grupo, capex: float, extra_ebitda: float, spread: float) -> list[float]:
        dl, out, acumulado = gr.divida_liquida_mi, [], 0.0
        manut = sum(u.capex_manut_mi for u in gr.unidades)
        for t in range(anos):
            acumulado += capex
            ret = retorno_projeto * acumulado if t + 1 >= gr.anos_ate_retorno else 0.0
            e = gr.ebitda + extra_ebitda + ret
            juros = dl * (gr.selic + spread)
            fcl = e - juros - manut - capex - max(e - juros - manut, 0) * gr.imposto
            dl -= fcl
            out.append(dl / e if e > 0 else float("inf"))
        return out

    extra = ef["ebitda_mix_mi"] + ef["ebitda_biometano_mi"]
    sp_bio = g.spread - AlavancasSafrix().reducao_spread * AlavancasSafrix().fracao_divida_com_lastro
    vendidas = set(venda.get("vender", []))
    g_v = replace(g, unidades=[u for u in g.unidades if u.nome not in vendidas],
                  divida_liquida_mi=g.divida_liquida_mi - venda.get("divida_paga_mi", 0.0))
    ef_v = efeito_safrix(g_v)
    linhas = {
        "1. Manter o plano": rodar(g, g.capex_expansao_mi, 0.0, g.spread),
        "2. Investir em etapas": rodar(g, seguro, 0.0, g.spread),
        "3. + Safrix": rodar(g, seguro, extra, sp_bio),
        "4. + venda ótima de usinas": rodar(g_v, seguro, ef_v["ebitda_mix_mi"] + ef_v["ebitda_biometano_mi"], sp_bio),
    }
    df = pd.DataFrame(linhas, index=pd.Index(range(1, anos + 1), name="ano")).T
    df["limite"] = g.limite_alavancagem
    return df


def grupo_demo() -> Grupo:
    """Grupo fictício de 12 usinas, muito endividado, com um projeto de maturação longa."""
    rng = np.random.default_rng(11)
    ufs = ["SP", "SP", "SP", "SP", "GO", "GO", "MS", "MS", "MG", "MG", "SP", "PR"]
    us = []
    for i, uf in enumerate(ufs):
        moagem = float(rng.uniform(2.5, 6.5))
        receita = moagem * float(rng.uniform(330, 400))
        tch = float(rng.uniform(62, 92))
        margem = 0.20 + 0.12 * (tch - 62) / 30 + float(rng.normal(0, 0.02))
        us.append(Unidade(f"Usina {chr(65 + i)}", uf, round(moagem, 2), round(receita), round(receita * margem),
                          round(moagem * float(rng.uniform(450, 750))), round(moagem * float(rng.uniform(35, 55))), round(tch, 1)))
    return Grupo("Grupo de demonstração", us, divida_liquida_mi=19_000.0, caixa_mi=3_000.0, selic=0.15, spread=0.025,
                 amortizacoes_mi=[2_500, 3_000, 3_200, 2_800, 2_000], capex_expansao_mi=1_400.0, anos_ate_retorno=4,
                 ebitda_outros_mi=400.0)


# ---------------------------------------------------------------------------
# Mercado da linha "reestruturação e estruturação"
# ---------------------------------------------------------------------------
@dataclass
class PremissasMercadoReestruturacao:
    """Bases públicas (2025–2026) e hipóteses de preço do Safrix. Ver premissas.md."""
    cana_mt: float = 690.0                  # estimativa de safra Brasil 2026/27 (MAPA): ~689 Mt
    divida_r_por_t: float = 161.0           # endividamento bancário por t de cana, safra 2025/26 (Itaú BBA, carteira)
    grupos_grandes: int = 60                # grupos econômicos com crédito privado (NovaCana, out./2026)
    usinas_em_operacao: int = 350           # mais de 350 em operação (ANP/Conab)
    usinas_em_crise: int = 79               # em recuperação judicial (RPA, 2024)
    fracao_independentes: float = 0.50      # hipótese: usinas pequenas e médias fora de grandes grupos
    preco_grupo_ano_mi: float = 0.60        # hipótese: módulo Saúde do grupo, R$ 50 mil/mês
    taxa_monitoramento: float = 0.0005      # hipótese: 5 centésimos de ponto ao ano sobre a dívida monitorada
    fracao_divida_monitoravel: float = 0.50 # hipótese: parte da dívida com credor que pagaria monitoramento
    projeto_reestruturacao_mi: float = 0.40 # hipótese: projeto de diagnóstico e plano, por usina em crise
    anos_projeto: float = 2.0
    programa_pequena_ano_mi: float = 0.18   # hipótese: R$ 15 mil/mês de assinatura de estruturação
    fracao_centro_sul: float = 0.90         # SAM: Centro-Sul
    participacao_5_anos: float = 0.10       # SOM: 10% do SAM em 5 anos


def mercado_reestruturacao(p: PremissasMercadoReestruturacao | None = None) -> dict:
    p = p or PremissasMercadoReestruturacao()
    divida = p.cana_mt * p.divida_r_por_t / 1000                     # R$ bi
    seg = {
        "Grandes grupos (saúde financeira)": p.grupos_grandes * p.preco_grupo_ano_mi,
        "Credores (monitoramento da dívida)": divida * 1000 * p.fracao_divida_monitoravel * p.taxa_monitoramento,
        "Usinas em crise (plano de reestruturação)": p.usinas_em_crise * p.projeto_reestruturacao_mi / p.anos_projeto,
        "Pequenas e médias (estruturação)": p.usinas_em_operacao * p.fracao_independentes * p.programa_pequena_ano_mi,
    }
    tam = sum(seg.values())
    sam = tam * p.fracao_centro_sul
    return {"divida_setor_bi": divida, "juros_por_ponto_bi": divida / 100, "segmentos_mi_ano": seg,
            "tam_mi_ano": tam, "sam_mi_ano": sam, "som_mi_ano": sam * p.participacao_5_anos}
