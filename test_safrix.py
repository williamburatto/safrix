import numpy as np
import pandas as pd
import pytest

from safrix_parametros import Usina, Precos, Custos, FATORES
from safrix_regulatorio import carregar_regras, regra_para, rotas_liberadas, Regra
from safrix_otimizador import (otimizar_mix, preco_das_barreiras, valor_da_flexibilidade,
                                cbio_por_m3, cbio_por_nm3_frota, valores_unitarios)
from safrix_expansao import planejar, candidatos_demo, resumo_nacional
from safrix_bancavel import Projeto, Divida, analisar, parcelas
from safrix_integridade import checar

REGRAS, _ = carregar_regras()


def test_regra_estadual_substitui_federal():
    assert regra_para(REGRAS, "PE", "rede_local").status == "condicionado"
    assert regra_para(REGRAS, "SC", "rede_local").status == "a_verificar"
    assert regra_para(REGRAS, "SC", "injecao_transporte").uf == "BR"


def test_mix_respeita_atr_e_capacidades():
    u, p = Usina(), Precos()
    r = otimizar_mix(u, p, regras=REGRAS)
    q = r.quantidades
    atr = q["acucar_t"] * FATORES["atr_por_kg_acucar"] + q["anidro_m3"] * FATORES["atr_por_litro_anidro"] \
        + q["hidratado_m3"] * FATORES["atr_por_litro_hidratado"]
    assert atr <= u.atr_total_t + 1e-6
    assert q["anidro_m3"] + q["hidratado_m3"] <= u.cap_destilaria_m3 + 1e-6
    assert q["acucar_t"] >= u.acucar_min_t - 1e-6
    gas = sum(q[k] for k in ["eletricidade", "injecao_transporte", "distribuidora", "gnc_caminhao", "rede_local", "frota_neea", "frota_cgob"])
    assert gas <= u.ch4_nm3_por_m3_etanol * (q["anidro_m3"] + q["hidratado_m3"]) + 1e-6


def test_rota_bloqueada_nao_e_usada():
    r = otimizar_mix(Usina(uf="SP"), Precos(), regras=REGRAS)
    assert not r.rotas_liberadas["gnc_caminhao"]
    assert r.quantidades["gnc_caminhao"] == 0


def test_frota_nao_conta_dupla():
    u = Usina()
    r = otimizar_mix(u, Precos(), regras=REGRAS)
    frota_max = u.diesel_frota_l * u.frota_convertivel
    assert r.quantidades["frota_neea"] + r.quantidades["frota_cgob"] <= frota_max + 1e-6
    sem_auto = [x for x in REGRAS if x.rota != "cgob_autoconsumo"]
    v = valores_unitarios(u, Precos(), Custos(), sem_auto)
    v_com = valores_unitarios(u, Precos(), Custos(), REGRAS)
    assert v["frota_cgob"] < v_com["frota_cgob"]


def test_cbio_formula():
    assert cbio_por_m3(21.2, 60, 0.85) == pytest.approx(1000 * 21.2 * 60 * 0.85 / 1e6)
    assert cbio_por_nm3_frota(Usina()) > 0


def test_barreiras_nao_negativas():
    for b in preco_das_barreiras(Usina(), Precos(), regras=REGRAS):
        assert b["ganho_semana"] >= -1e-6


def test_flexibilidade_nunca_perde():
    f = valor_da_flexibilidade(Usina(), Precos(), regras=REGRAS, n=40)
    assert np.all(f["receitas_adaptativas"] >= f["receitas_fixas"] - 1e-3)


def test_planejador_travado_por_regra():
    pl = planejar(candidatos_demo(), regras=REGRAS)
    assert len(pl) == 12
    tr = pl[pl["travado_por_regra"]]
    assert (tr["vpl_sem_barreira"] > 0).all()
    assert ((tr["vpl_hoje"] <= 0) | tr["vpl_hoje"].isna()).all()
    assert (pl["vpl_sem_barreira"] >= pl["vpl_hoje"].fillna(-1e18) - 1e-6).all()
    r = resumo_nacional(pl)
    assert r["viaveis_hoje"] + r["travados_por_regra"] <= r["candidatos"]


def test_parcelas_sac_quitam_divida():
    d = Divida(fracao=0.6, taxa=0.1, prazo=10, carencia=1)
    p = parcelas(100.0, d, 15)
    juros_total = p.sum() - 100.0
    assert juros_total > 0 and p[10:].sum() == 0


def test_cgob_aumenta_capacidade_de_divida():
    pj = Projeto()
    com = analisar(pj, n=800)["divida_maxima_p10"]
    sem = analisar(Projeto(**{**pj.__dict__, "vender_cgob": False}), n=800)["divida_maxima_p10"]
    assert com > sem


def test_integridade():
    decl = pd.DataFrame([["L1", "cgob", 100, "A"], ["L1", "neea_frota", 40, "A"], ["L2", "cgob", 50, "A"]],
                        columns=["lote", "atributo", "volume", "titular"])
    med = pd.DataFrame([["L1", 120], ["L2", 100]], columns=["lote", "volume_medido"])
    ach = checar(decl, med)
    assert any(a.lote == "L1" and a.nivel == "erro" for a in ach)
    assert not any(a.lote == "L2" for a in ach)
    with pytest.raises(ValueError):
        checar(pd.DataFrame([["L1", "xyz", 1, "A"]], columns=["lote", "atributo", "volume", "titular"]), med)


# ---------------- versão 0.2 ----------------
import json
from safrix_horizonte import Tancagem, planejar_horizonte, valor_da_tancagem, precos_sazonais
from safrix_configuracao import carregar, ConfigInvalida
from safrix_sensibilidade import tornado
from safrix_auditoria import impressao_digital, regras_desatualizadas
from datetime import date


def test_horizonte_balanco_de_estoque():
    ps = precos_sazonais(Precos(), 10)
    tq = Tancagem()
    r = planejar_horizonte(Usina(), ps, regras=REGRAS, tanques=tq)
    pl = r["plano"]
    for prod, venda, est, ini in [("prod_anidro", "venda_anidro", "estoque_anidro", tq.estoque_inicial_anidro),
                                  ("prod_hidratado", "venda_hidratado", "estoque_hidratado", tq.estoque_inicial_hidratado)]:
        anterior = ini
        for _, row in pl.iterrows():
            assert row[est] == pytest.approx(anterior + row[prod] - row[venda], abs=1e-4)
            assert row[est] <= getattr(tq, "cap_" + est.split("_")[1] + "_m3") + 1e-6
            anterior = row[est]


def test_horizonte_cumpre_contratos():
    ps = precos_sazonais(Precos(), 6)
    r = planejar_horizonte(Usina(), ps, regras=REGRAS, contrato_anidro_min=[2500] * 6)
    assert (r["plano"]["venda_anidro"] >= 2500 - 1e-6).all()


def test_tancagem_nao_perde():
    ps = precos_sazonais(Precos(), 12)
    v = valor_da_tancagem(Usina(), ps, regras=REGRAS)
    assert v["receita_com_tanques"] >= v["receita_sem_tanques"] - 1e-3


def test_config_valida_e_invalida(tmp_path):
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"usina": {"uf": "pr", "cana_t": 50000}, "precos": {"cbio": 30}}), encoding="utf-8")
    u, p, c, t = carregar(ok)
    assert u.uf == "PR" and u.cana_t == 50000 and p.cbio == 30
    ruim = tmp_path / "ruim.json"
    ruim.write_text(json.dumps({"usina": {"uf": "XX", "fracao_elegivel": 2, "cor": 1}}), encoding="utf-8")
    with pytest.raises(ConfigInvalida) as e:
        carregar(ruim)
    msg = str(e.value)
    assert "UF inválida" in msg and "fracao_elegivel" in msg and "cor" in msg


def test_tornado_ordenado():
    c = candidatos_demo().iloc[0]
    t = tornado(c, regras=REGRAS)
    assert list(t["amplitude"]) == sorted(t["amplitude"], reverse=True)
    assert t.attrs["vpl_base"] != 0


def test_impressao_digital_muda_com_entrada():
    assert impressao_digital(Usina()) == impressao_digital(Usina())
    assert impressao_digital(Usina()) != impressao_digital(Usina(cana_t=1))


def test_regras_desatualizadas():
    assert regras_desatualizadas(REGRAS, hoje=date(2026, 12, 10)) == []
    assert len(regras_desatualizadas(REGRAS, hoje=date(2028, 1, 1))) == len(REGRAS)


# ---------------- versão 0.3 ----------------
from safrix_paises import (carregar_paises, comparar_paises, receita_atributos_brl_por_nm3, credito_t_por_nm3,
                            brl_por_unidade, prontidao, ProjetoReferencia)
from safrix_geo import haversine_km, preencher_distancias, geojson_pontos
from safrix_polos import otimizar_polos, produtores_demo, PremissasPolo
from safrix_carteira import otimizar_carteira, montar_projetos
from safrix_bancavel import comparar_moeda_divida, fator_cambio

DP = carregar_paises()


def test_cambio_consistente():
    assert brl_por_unidade("BR", DP) == pytest.approx(1.0)
    assert brl_por_unidade("CO", DP) == pytest.approx(DP["paises"]["BR"]["por_usd"] / DP["paises"]["CO"]["por_usd"])


def test_credito_maior_para_dejeto_que_vinhaca():
    assert credito_t_por_nm3("dejeto suíno", DP) > credito_t_por_nm3("vinhaça e torta", DP)


def test_sem_dupla_contagem_por_padrao():
    r = receita_atributos_brl_por_nm3("BR", "dejeto suíno", DP)
    assert r["total"] == pytest.approx(max(r["carbono"], r["certificado"]))
    r2 = receita_atributos_brl_por_nm3("BR", "dejeto suíno", DP, empilhar=True)
    assert r2["total"] == pytest.approx(r2["carbono"] + r2["certificado"])


def test_gas_de_equilibrio_zera_vpl():
    ref = ProjetoReferencia()
    comp = comparar_paises(ref, dados=DP)
    for _, r in comp.iterrows():
        assert (r["vpl_brl"] > 0) == (r["gas_hoje_usd_mmbtu"] > r["gas_equilibrio_usd_mmbtu"])


def test_prontidao_entre_0_e_5():
    for k in DP["paises"]:
        assert 0 <= prontidao(k, DP) <= 5


def test_haversine():
    assert haversine_km(0, 0, 0, 1) == pytest.approx(111.19, rel=1e-3)
    assert haversine_km(-27.1, -52.6, -27.1, -52.6) == 0


def test_preencher_distancias_e_geojson():
    cand = pd.DataFrame([{"nome": "A", "lat": -27.0, "lon": -52.0}])
    infra = pd.DataFrame([{"nome": "G1", "tipo": "gasoduto", "lat": -27.0, "lon": -52.1},
                          {"nome": "D1", "tipo": "distribuicao", "lat": -27.0, "lon": -52.5}])
    out = preencher_distancias(cand, infra)
    assert out.loc[0, "km_gasoduto"] < out.loc[0, "km_rede_distribuicao"]
    gj = geojson_pontos(out, ["nome"])
    assert gj["features"][0]["geometry"]["coordinates"] == [-52.0, -27.0]


def test_polos_respeitam_capacidade_e_distancia():
    prod, locs = produtores_demo(20, seed=2)
    pr = PremissasPolo(km_max=50)
    r = otimizar_polos(prod, locs, "BR", pr)
    assert r["status"] == "otimo"
    assert (r["ligacoes"]["km"] <= 50 + 1e-6).all()
    assert r["ligacoes"]["produtor"].is_unique
    for _, h in r["polos"].iterrows():
        assert h["uso_nm3_dia"] <= h["porte_nm3_dia"] + 1e-6


def test_polos_pagamento_alto_atende_menos():
    prod, locs = produtores_demo(20, seed=2)
    barato = otimizar_polos(prod, locs, "BR", PremissasPolo(pagamento_produtor_nm3=0.5))
    caro = otimizar_polos(prod, locs, "BR", PremissasPolo(pagamento_produtor_nm3=2.0))
    assert caro["produtores_atendidos"] <= barato["produtores_atendidos"]


def test_carteira_respeita_orcamento_e_ano_min():
    proj = pd.DataFrame([{"id": "a", "pais": "BR", "capex": 100.0, "vpl": 50.0, "ano_min": 0},
                         {"id": "b", "pais": "BR", "capex": 100.0, "vpl": 40.0, "ano_min": 0},
                         {"id": "c", "pais": "CO", "capex": 50.0, "vpl": 30.0, "ano_min": 2},
                         {"id": "d", "pais": "MX", "capex": 10.0, "vpl": -5.0, "ano_min": 0}])
    r = otimizar_carteira(proj, [80.0, 80.0, 80.0], fracao_ano1=0.6)
    for _, u in r["uso_orcamento"].iterrows():
        assert u["investido"] <= u["orcamento"] + 1e-6
    plano = r["plano"].set_index("id")
    assert "d" not in plano.index
    if "c" in plano.index:
        assert plano.loc["c", "ano_inicio"] >= 3


def test_carteira_teto_pais():
    proj = pd.DataFrame([{"id": f"br{i}", "pais": "BR", "capex": 100.0, "vpl": 50.0, "ano_min": 0} for i in range(5)])
    r = otimizar_carteira(proj, [500.0], fracao_ano1=1.0, teto_pais=0.4)
    assert r["plano"]["capex"].sum() <= 0.4 * 500 + 1e-6


def test_divida_em_dolar_aumenta_risco_de_cauda():
    assert np.allclose(fator_cambio(Divida(), 10, 5), 1.0)
    md = comparar_moeda_divida(Projeto()).set_index("divida")
    assert md.loc["Dólar", "prob_abaixo_1"] >= md.loc["Moeda local", "prob_abaixo_1"]
