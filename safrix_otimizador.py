"""Otimizador de mix multiproduto e multiatributo.

Decide, para uma semana, quanto ATR vai para açúcar, etanol anidro e
hidratado, e para onde vai o metano da vinhaça: eletricidade ou
biometano (gasoduto, distribuidora, GNC, rede local, frota própria).

Diferenciais em relação a um otimizador de mix comum:
1. O valor do CBIO entra no preço de cada litro de etanol.
2. O CGOB entra no preço de cada rota de biometano, só se a rota e o
   certificado estiverem liberados no estado (motor regulatório).
3. Integridade de atributos: o biometano usado na frota pode melhorar a
   nota de eficiência (mais CBIO na recertificação) OU gerar CGOB, nunca
   os dois. O modelo separa as duas variáveis para impedir a dupla
   contagem.
4. Sinais de investimento: o valor-sombra de cada restrição diz quanto a
   usina ganharia com mais uma unidade de capacidade.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linprog

from safrix_parametros import FATORES, Usina, Precos, Custos
from safrix_regulatorio import Regra, rotas_liberadas, cgob_permitido, carregar_regras

VARS = ["acucar_t", "anidro_m3", "hidratado_m3",
        "eletricidade", "injecao_transporte", "distribuidora", "gnc_caminhao",
        "rede_local", "frota_neea", "frota_cgob"]
ROTAS_UPGRADE = ["injecao_transporte", "distribuidora", "gnc_caminhao",
                 "rede_local", "frota_neea", "frota_cgob"]


def cbio_por_m3(mj_por_litro: float, neea: float, elegivel: float) -> float:
    """CBIOs por m3: litros x MJ/L x NEEA (g/MJ) x fração elegível / 1e6."""
    return 1000.0 * mj_por_litro * neea * elegivel / 1e6


def cbio_por_nm3_frota(usina: Usina) -> float:
    """CBIOs extras (na recertificação) por Nm3 de biometano que troca diesel.

    A emissão evitada reduz a pegada da fase agrícola. Como CBIO =
    energia x NEEA x elegível, o ganho por Nm3 é
    elegível x (emissão do diesel evitado - emissão do biometano) / 1e6,
    independente do volume de etanol.
    """
    ev = FATORES["g_co2e_por_litro_diesel"] * FATORES["litro_diesel_por_nm3_biometano"]
    return usina.fracao_elegivel * max(ev - FATORES["g_co2e_por_nm3_biometano"], 0.0) / 1e6


def valores_unitarios(usina: Usina, p: Precos, c: Custos, uf_regras: list[Regra],
                      contar_neea_frota: bool = True) -> dict[str, float]:
    cgob_ok = cgob_permitido(uf_regras, usina.uf)
    cgob_auto = cgob_permitido(uf_regras, usina.uf, autoconsumo=True)
    cg = p.cgob / FATORES["nm3_por_cgob"]
    kwh = FATORES["kwh_por_nm3_ch4"] * usina.eficiencia_motor
    diesel = p.diesel_l * FATORES["litro_diesel_por_nm3_biometano"]
    v = {
        "acucar_t": p.acucar_t,
        "anidro_m3": p.anidro_m3 + cbio_por_m3(FATORES["mj_por_litro_anidro"], usina.neea_anidro, usina.fracao_elegivel) * p.cbio,
        "hidratado_m3": p.hidratado_m3 + cbio_por_m3(FATORES["mj_por_litro_hidratado"], usina.neea_hidratado, usina.fracao_elegivel) * p.cbio,
        "eletricidade": kwh / 1000.0 * (p.energia_mwh - c.motor_mwh),
        "injecao_transporte": p.biometano_injecao - c.upgrading - c.injecao + (cg if cgob_ok else 0.0),
        "distribuidora": p.biometano_distribuidora - c.upgrading - c.distribuidora + (cg if cgob_ok else 0.0),
        "gnc_caminhao": p.biometano_gnc - c.upgrading - c.compressao_gnc - c.frete_nm3_km * usina.km_cliente_gnc + (cg if cgob_ok else 0.0),
        "rede_local": p.biometano_rede_local - c.upgrading - c.rede_local + (cg if cgob_ok else 0.0),
        "frota_neea": diesel - c.upgrading - c.compressao_gnc - c.conversao_frota
                      + (cbio_por_nm3_frota(usina) * p.cbio if contar_neea_frota else 0.0),
        "frota_cgob": diesel - c.upgrading - c.compressao_gnc - c.conversao_frota + (cg if cgob_auto else 0.0),
    }
    return v


@dataclass
class ResultadoMix:
    status: str
    receita: float
    quantidades: dict[str, float]
    receita_por_item: dict[str, float]
    valores_unitarios: dict[str, float]
    sinais: dict[str, float]            # valor-sombra das restrições (R$ por unidade)
    rotas_liberadas: dict[str, bool]
    alertas: list[str] = field(default_factory=list)

    @property
    def mix_acucar(self) -> float:
        """Fração do ATR que foi para açúcar."""
        q = self.quantidades
        atr_a = q["acucar_t"] * FATORES["atr_por_kg_acucar"]
        atr_e = (q["anidro_m3"] * FATORES["atr_por_litro_anidro"] + q["hidratado_m3"] * FATORES["atr_por_litro_hidratado"])
        tot = atr_a + atr_e
        return atr_a / tot if tot > 0 else 0.0


def otimizar_mix(usina: Usina, precos: Precos, custos: Custos | None = None,
                 regras: list[Regra] | None = None, incluir_a_verificar: bool = False,
                 rotas_forcadas: dict[str, bool] | None = None,
                 contar_neea_frota: bool = True) -> ResultadoMix:
    custos = custos or Custos()
    if regras is None:
        regras, _ = carregar_regras()
    lib = rotas_liberadas(regras, usina.uf, incluir_a_verificar)
    if rotas_forcadas:
        lib.update(rotas_forcadas)
    v = valores_unitarios(usina, precos, custos, regras, contar_neea_frota)
    n = len(VARS)
    idx = {k: i for i, k in enumerate(VARS)}
    cobj = -np.array([v[k] for k in VARS])

    A, b, nomes = [], [], []

    def linha(coefs: dict[str, float], rhs: float, nome: str):
        row = np.zeros(n)
        for k, val in coefs.items():
            row[idx[k]] = val
        A.append(row); b.append(rhs); nomes.append(nome)

    linha({"acucar_t": FATORES["atr_por_kg_acucar"],
           "anidro_m3": FATORES["atr_por_litro_anidro"],
           "hidratado_m3": FATORES["atr_por_litro_hidratado"]}, usina.atr_total_t, "atr_t")
    linha({"acucar_t": 1}, usina.cap_acucar_t, "fabrica_acucar_t")
    linha({"anidro_m3": 1}, usina.cap_anidro_m3, "desidratacao_m3")
    linha({"anidro_m3": 1, "hidratado_m3": 1}, usina.cap_destilaria_m3, "destilaria_m3")
    linha({"acucar_t": -1}, -usina.acucar_min_t, "acucar_contratado_t")
    gas = {k: 1 for k in VARS[3:]}
    gas.update({"anidro_m3": -usina.ch4_nm3_por_m3_etanol, "hidratado_m3": -usina.ch4_nm3_por_m3_etanol})
    linha(gas, 0.0, "metano_disponivel_nm3")
    linha({k: 1 for k in ROTAS_UPGRADE}, usina.cap_upgrading_nm3, "upgrading_nm3")
    linha({"eletricidade": 1}, usina.cap_motores_nm3, "motores_nm3")
    frota_max = usina.diesel_frota_l * usina.frota_convertivel / FATORES["litro_diesel_por_nm3_biometano"]
    linha({"frota_neea": 1, "frota_cgob": 1}, frota_max, "frota_nm3")

    bounds = [(0, None)] * n
    alertas = []
    for rota in ["injecao_transporte", "distribuidora", "gnc_caminhao", "rede_local"]:
        if lib.get(rota, False):
            bounds[idx[rota]] = (0, usina.cap_rota_nm3.get(rota, 0.0))
        else:
            bounds[idx[rota]] = (0, 0)
    if not lib.get("frota_propria", True):
        bounds[idx["frota_neea"]] = (0, 0); bounds[idx["frota_cgob"]] = (0, 0)
    if not cgob_permitido(regras, usina.uf, autoconsumo=True):
        alertas.append("CGOB de autoconsumo não liberado nesta base: frota só pela melhora da nota.")

    res = linprog(cobj, A_ub=np.array(A), b_ub=np.array(b), bounds=bounds, method="highs")
    if res.status != 0:
        return ResultadoMix("inviavel", 0.0, {}, {}, v, {}, lib, [res.message])
    q = {k: float(res.x[i]) for k, i in idx.items()}
    rec = {k: q[k] * v[k] for k in VARS}
    marg = res.ineqlin.marginals
    sinais = {nm: float(-m) for nm, m in zip(nomes, marg)}
    for rota in ["injecao_transporte", "distribuidora", "gnc_caminhao", "rede_local"]:
        if lib.get(rota) and q[rota] > 0:
            st = regra_status(regras, usina.uf, rota)
            if st == "condicionado":
                alertas.append(f"Rota '{rota}' usada, mas é condicionada: ver requisito na base de regras.")
    return ResultadoMix("otimo", float(-res.fun), q, rec, v, sinais, lib, alertas)


def regra_status(regras, uf, rota):
    from safrix_regulatorio import regra_para
    return regra_para(regras, uf, rota).status


def preco_das_barreiras(usina: Usina, precos: Precos, custos: Custos | None = None,
                        regras: list[Regra] | None = None, semanas: int = 34) -> list[dict]:
    """Quanto a usina deixa de ganhar por safra por cada rota 'a verificar'.

    Resolve o plano básico e, para cada rota bloqueada só por falta de
    regra levantada, resolve de novo com a rota liberada.
    """
    if regras is None:
        regras, _ = carregar_regras()
    base = otimizar_mix(usina, precos, custos, regras)
    lib = base.rotas_liberadas
    out = []
    for rota, ok in lib.items():
        if ok or rota == "frota_propria":
            continue
        alt = otimizar_mix(usina, precos, custos, regras, rotas_forcadas={rota: True})
        out.append({"rota": rota, "ganho_semana": alt.receita - base.receita,
                    "ganho_safra": (alt.receita - base.receita) * semanas,
                    "volume_nm3_semana": alt.quantidades.get(rota, 0.0)})
    return sorted(out, key=lambda d: -d["ganho_safra"])


def cenarios_precos(precos: Precos, n: int = 300, vol: dict | None = None, seed: int = 7) -> list[Precos]:
    """Cenários semanais de preço (lognormais, com correlação entre açúcar e etanol)."""
    vol = vol or {"acucar_t": 0.10, "anidro_m3": 0.08, "hidratado_m3": 0.09, "energia_mwh": 0.35,
                  "cbio": 0.25, "cgob": 0.40, "diesel_l": 0.05}
    rng = np.random.default_rng(seed)
    base = precos.dict()
    out = []
    for _ in range(n):
        z_comum = rng.standard_normal()
        d = dict(base)
        for k, s in vol.items():
            z = rng.standard_normal()
            if k in ("anidro_m3", "hidratado_m3"):
                z = 0.8 * z_comum + 0.6 * z
            if k == "acucar_t":
                z = 0.4 * z_comum + np.sqrt(1 - 0.16) * z
            d[k] = base[k] * float(np.exp(s * z - 0.5 * s * s))
        out.append(Precos(**d))
    return out


def valor_da_flexibilidade(usina: Usina, precos: Precos, custos: Custos | None = None,
                           regras: list[Regra] | None = None, n: int = 300, semanas: int = 34,
                           seed: int = 7) -> dict:
    """Compara plano fixo (decidido no preço médio) com replanejamento semanal."""
    custos = custos or Custos()
    if regras is None:
        regras, _ = carregar_regras()
    fixo = otimizar_mix(usina, precos, custos, regras)
    cen = cenarios_precos(precos, n=n, seed=seed)
    r_fixo, r_adapt = [], []
    for pc in cen:
        v = valores_unitarios(usina, pc, custos, regras)
        r_fixo.append(sum(fixo.quantidades[k] * v[k] for k in VARS))
        r_adapt.append(otimizar_mix(usina, pc, custos, regras).receita)
    r_fixo, r_adapt = np.array(r_fixo), np.array(r_adapt)
    ganho = r_adapt - r_fixo
    return {"receita_fixa_media": float(r_fixo.mean()), "receita_adaptativa_media": float(r_adapt.mean()),
            "ganho_semana_medio": float(ganho.mean()), "ganho_safra_medio": float(ganho.mean() * semanas),
            "ganho_semana_p10": float(np.percentile(ganho, 10)), "ganho_semana_p90": float(np.percentile(ganho, 90)),
            "receitas_fixas": r_fixo, "receitas_adaptativas": r_adapt}
