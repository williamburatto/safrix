"""Planejamento de várias semanas, com estoque de etanol e contratos.

O plano semanal (otimizador.py) decide cada semana isoladamente. Aqui as
semanas se ligam: o etanol pode ser produzido numa semana e vendido em
outra, dentro da capacidade dos tanques, e os contratos de entrega mínima
precisam ser cumpridos. O CBIO é contado na venda (a emissão do CBIO
depende da nota fiscal de venda).

Variáveis por semana t:
  açúcar (t), produção de anidro e hidratado (m3), venda de anidro e
  hidratado (m3), estoque final de anidro e hidratado (m3) e as sete
  rotas do metano (Nm3).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.sparse import lil_matrix

from safrix_parametros import FATORES, Usina, Precos, Custos
from safrix_regulatorio import Regra, carregar_regras, rotas_liberadas, cgob_permitido
from safrix_otimizador import valores_unitarios, cbio_por_m3, ROTAS_UPGRADE

GAS = ["eletricidade", "injecao_transporte", "distribuidora", "gnc_caminhao",
       "rede_local", "frota_neea", "frota_cgob"]
POR_SEMANA = ["acucar_t", "prod_anidro", "prod_hidratado", "venda_anidro", "venda_hidratado",
              "estoque_anidro", "estoque_hidratado"] + GAS


@dataclass
class Tancagem:
    cap_anidro_m3: float = 15_000.0
    cap_hidratado_m3: float = 20_000.0
    estoque_inicial_anidro: float = 2_000.0
    estoque_inicial_hidratado: float = 3_000.0
    estoque_final_min_anidro: float = 0.0
    estoque_final_min_hidratado: float = 0.0
    custo_armazenagem_m3_semana: float = 4.0     # R$/m3 por semana (hipótese)
    venda_max_m3_semana: float = 7_000.0          # logística de expedição (anidro + hidratado)


def planejar_horizonte(usina: Usina, precos_semana: list[Precos], custos: Custos | None = None,
                       regras: list[Regra] | None = None, tanques: Tancagem | None = None,
                       moagem_semana: list[float] | None = None,
                       contrato_anidro_min: list[float] | None = None,
                       incluir_a_verificar: bool = False) -> dict:
    """Resolve o plano de T semanas. Devolve o plano por semana e a receita total."""
    custos = custos or Custos()
    tanques = tanques or Tancagem()
    if regras is None:
        regras, _ = carregar_regras()
    T = len(precos_semana)
    if T == 0:
        raise ValueError("Informe pelo menos uma semana de preços.")
    moagem = moagem_semana or [usina.cana_t] * T
    if len(moagem) != T:
        raise ValueError("moagem_semana deve ter o mesmo número de semanas que os preços.")
    contrato = contrato_anidro_min or [0.0] * T
    lib = rotas_liberadas(regras, usina.uf, incluir_a_verificar)

    nv = len(POR_SEMANA)
    idx = lambda t, k: t * nv + POR_SEMANA.index(k)
    N = T * nv
    c = np.zeros(N)
    bounds = [(0, None)] * N
    eleg = usina.fracao_elegivel
    cb_a = cbio_por_m3(FATORES["mj_por_litro_anidro"], usina.neea_anidro, eleg)
    cb_h = cbio_por_m3(FATORES["mj_por_litro_hidratado"], usina.neea_hidratado, eleg)
    frota_max = usina.diesel_frota_l * usina.frota_convertivel / FATORES["litro_diesel_por_nm3_biometano"]

    for t, p in enumerate(precos_semana):
        v = valores_unitarios(usina, p, custos, regras)
        c[idx(t, "acucar_t")] = -v["acucar_t"]
        c[idx(t, "venda_anidro")] = -(p.anidro_m3 + cb_a * p.cbio)
        c[idx(t, "venda_hidratado")] = -(p.hidratado_m3 + cb_h * p.cbio)
        c[idx(t, "estoque_anidro")] = tanques.custo_armazenagem_m3_semana
        c[idx(t, "estoque_hidratado")] = tanques.custo_armazenagem_m3_semana
        for g in GAS:
            c[idx(t, g)] = -v[g]
        bounds[idx(t, "acucar_t")] = (usina.acucar_min_t, usina.cap_acucar_t)
        bounds[idx(t, "prod_anidro")] = (0, usina.cap_anidro_m3)
        bounds[idx(t, "estoque_anidro")] = (0, tanques.cap_anidro_m3)
        bounds[idx(t, "estoque_hidratado")] = (0, tanques.cap_hidratado_m3)
        bounds[idx(t, "venda_anidro")] = (contrato[t], None)
        for rota in ["injecao_transporte", "distribuidora", "gnc_caminhao", "rede_local"]:
            bounds[idx(t, rota)] = (0, usina.cap_rota_nm3.get(rota, 0.0) if lib.get(rota) else 0.0)
        if not lib.get("frota_propria", True):
            bounds[idx(t, "frota_neea")] = (0, 0); bounds[idx(t, "frota_cgob")] = (0, 0)
    ult = T - 1
    bounds[idx(ult, "estoque_anidro")] = (tanques.estoque_final_min_anidro, tanques.cap_anidro_m3)
    bounds[idx(ult, "estoque_hidratado")] = (tanques.estoque_final_min_hidratado, tanques.cap_hidratado_m3)

    # Desigualdades
    linhas_ub, b_ub = [], []
    def ub(coefs, rhs):
        linhas_ub.append(coefs); b_ub.append(rhs)
    for t in range(T):
        atr = moagem[t] * usina.atr_kg_t / 1000.0
        ub({idx(t, "acucar_t"): FATORES["atr_por_kg_acucar"], idx(t, "prod_anidro"): FATORES["atr_por_litro_anidro"],
            idx(t, "prod_hidratado"): FATORES["atr_por_litro_hidratado"]}, atr)
        ub({idx(t, "prod_anidro"): 1, idx(t, "prod_hidratado"): 1}, usina.cap_destilaria_m3)
        gas = {idx(t, g): 1 for g in GAS}
        gas[idx(t, "prod_anidro")] = -usina.ch4_nm3_por_m3_etanol
        gas[idx(t, "prod_hidratado")] = -usina.ch4_nm3_por_m3_etanol
        ub(gas, 0.0)
        ub({idx(t, r): 1 for r in ROTAS_UPGRADE}, usina.cap_upgrading_nm3)
        ub({idx(t, "eletricidade"): 1}, usina.cap_motores_nm3)
        ub({idx(t, "frota_neea"): 1, idx(t, "frota_cgob"): 1}, frota_max)
        ub({idx(t, "venda_anidro"): 1, idx(t, "venda_hidratado"): 1}, tanques.venda_max_m3_semana)
    # Balanço de estoque (igualdades): estoque_t - estoque_{t-1} - produção_t + venda_t = 0
    linhas_eq, b_eq = [], []
    for t in range(T):
        for prod, venda, est, ini in [("prod_anidro", "venda_anidro", "estoque_anidro", tanques.estoque_inicial_anidro),
                                      ("prod_hidratado", "venda_hidratado", "estoque_hidratado", tanques.estoque_inicial_hidratado)]:
            coefs = {idx(t, est): 1, idx(t, prod): -1, idx(t, venda): 1}
            if t > 0:
                coefs[idx(t - 1, est)] = -1
                linhas_eq.append(coefs); b_eq.append(0.0)
            else:
                linhas_eq.append(coefs); b_eq.append(ini)

    def matriz(linhas):
        M = lil_matrix((len(linhas), N))
        for i, coefs in enumerate(linhas):
            for j, val in coefs.items():
                M[i, j] = val
        return M.tocsr()

    res = linprog(c, A_ub=matriz(linhas_ub), b_ub=np.array(b_ub), A_eq=matriz(linhas_eq), b_eq=np.array(b_eq),
                  bounds=bounds, method="highs")
    if res.status != 0:
        return {"status": "inviavel", "mensagem": res.message}
    x = res.x.reshape(T, nv)
    plano = pd.DataFrame(x, columns=POR_SEMANA)
    plano.insert(0, "semana", range(1, T + 1))
    plano["cbio_gerados"] = plano["venda_anidro"] * cb_a + plano["venda_hidratado"] * cb_h
    plano["cgob_gerados"] = plano[["injecao_transporte", "distribuidora", "gnc_caminhao", "rede_local"]].sum(axis=1) \
        / FATORES["nm3_por_cgob"] * (1 if cgob_permitido(regras, usina.uf) else 0) \
        + plano["frota_cgob"] / FATORES["nm3_por_cgob"] * (1 if cgob_permitido(regras, usina.uf, True) else 0)
    return {"status": "otimo", "receita": float(-res.fun), "plano": plano}


def valor_da_tancagem(usina: Usina, precos_semana: list[Precos], **kw) -> dict:
    """Quanto vale poder estocar: plano com tanques contra plano sem estoque."""
    tq = kw.pop("tanques", None) or Tancagem()
    com = planejar_horizonte(usina, precos_semana, tanques=tq, **kw)
    sem_tq = Tancagem(**{**tq.__dict__, "cap_anidro_m3": 0.0, "cap_hidratado_m3": 0.0,
                         "estoque_inicial_anidro": 0.0, "estoque_inicial_hidratado": 0.0,
                         "estoque_final_min_anidro": 0.0, "estoque_final_min_hidratado": 0.0})
    sem = planejar_horizonte(usina, precos_semana, tanques=sem_tq, **kw)
    # O estoque inicial tem valor próprio; desconta-o ao preço médio para comparar só a flexibilidade.
    p_med_a = np.mean([p.anidro_m3 for p in precos_semana]); p_med_h = np.mean([p.hidratado_m3 for p in precos_semana])
    valor_ini = tq.estoque_inicial_anidro * p_med_a + tq.estoque_inicial_hidratado * p_med_h
    return {"receita_com_tanques": com["receita"], "receita_sem_tanques": sem["receita"],
            "valor_estoque_inicial": valor_ini,
            "ganho_da_tancagem": com["receita"] - sem["receita"] - valor_ini, "plano": com["plano"]}


def precos_sazonais(base: Precos, semanas: int = 34, amplitude: float = 0.08, seed: int = 3) -> list[Precos]:
    """Trajetória de demonstração: etanol mais barato no pico da safra e mais caro no fim."""
    rng = np.random.default_rng(seed)
    out = []
    for t in range(semanas):
        fase = np.cos(2 * np.pi * t / max(semanas, 1))  # 1 no início, -1 no meio da safra
        ruido = rng.normal(0, 0.015)
        f_et = 1 + amplitude * fase + ruido
        f_ac = 1 + 0.3 * amplitude * np.sin(2 * np.pi * t / max(semanas, 1)) + rng.normal(0, 0.01)
        d = base.dict()
        d["anidro_m3"] *= f_et; d["hidratado_m3"] *= f_et; d["acucar_t"] *= f_ac
        out.append(Precos(**d))
    return out
