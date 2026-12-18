"""Testes da 0.9: usina de milho, consórcio de biometano, polo de granjas e pacote do credor."""
import copy
from dataclasses import replace

import pandas as pd
import pytest

from safrix import consorcio, medicao, milho, pacote_credor, polo_granjas


# --- usina de milho -------------------------------------------------------------
def test_plano_do_milho_fecha_balanco_e_respeita_limites():
    u, p = milho.UsinaMilho(), milho.PrecosMilho()
    r = milho.plano_semana(u, p)
    assert r["status"] == "otimo"
    etanol = r["milho_t"] * u.etanol_l_por_t / 1000
    assert r["anidro_m3"] + r["hidratado_m3"] == pytest.approx(etanol, rel=1e-6)
    assert r["anidro_m3"] <= u.desidratacao_m3_dia * u.dias_semana + 1e-6
    assert r["anidro_m3"] >= u.contrato_anidro_min_m3 - 1e-6
    assert r["margem"] == pytest.approx(sum(r["receitas"].values()) - sum(r["custos"].values()))


def test_milho_caro_demais_para_a_moagem():
    u = milho.UsinaMilho(contrato_anidro_min_m3=0)
    r = milho.plano_semana(u, milho.PrecosMilho(milho_saca=400))
    assert r["milho_t"] == pytest.approx(0, abs=1e-6)


def test_anidro_mais_barato_vai_so_o_contrato():
    u = milho.UsinaMilho()
    r = milho.plano_semana(u, milho.PrecosMilho(anidro_m3=2500))
    assert r["anidro_m3"] == pytest.approx(u.contrato_anidro_min_m3)


def test_faixa_de_margem_ordenada_e_lastro_positivo():
    f = milho.faixa_margem(milho.UsinaMilho(), milho.PrecosMilho(), n=120)
    assert f["p10"] < f["p50"] < f["p90"]
    assert milho.lastro_cpr(f) > 0


def test_alerta_de_cavaco_e_compra():
    u = milho.UsinaMilho(estoque_cavaco_t=1_000, estoque_milho_t=0)
    alertas = milho.alertas(milho.plano_semana(u, milho.PrecosMilho()))
    assert alertas[0]["nivel"] == "urgente" and "Cavaco" in alertas[0]["titulo"]
    assert any("milho" in a["titulo"] for a in alertas)
    folgado = replace(u, estoque_cavaco_t=50_000, estoque_milho_t=50_000)
    assert milho.alertas(milho.plano_semana(folgado, milho.PrecosMilho())) == []


def test_compra_aproveita_preco_abaixo_do_normal():
    h = milho.historico_milho_demo()
    barato, caro = h.copy(), h.copy()
    barato[-1] *= 0.85
    caro[-1] *= 1.15
    rb, rc = milho.recomendar_compra(barato), milho.recomendar_compra(caro)
    assert rb["comprar_agora"] and rb["variacao_prevista"] > 0
    assert not rc["comprar_agora"] and rc["variacao_prevista"] < 0


# --- consórcio de biometano -----------------------------------------------------------
def _tabela():
    return pd.DataFrame({"planta": ["A", "B", "C", "D"], "fonte": ["vinhaça"] * 4,
                         "p10": [20_000, 15_000, 12_000, 9_000], "p50": [22_000, 16_500, 13_000, 10_000],
                         "p90": [24_000, 18_000, 14_000, 11_000]})


def test_consorcio_escolhe_o_menor_grupo_que_atinge_a_meta():
    c = consorcio.montar_consorcio(_tabela(), 45_000)
    assert c["atinge"] and len(c["selecionadas"]) == 3 and c["garantido"] >= 45_000
    assert set(c["selecionadas"]) == {"A", "B", "C"}
    assert c["sozinhas"] == []


def test_consorcio_diz_quanto_falta():
    c = consorcio.montar_consorcio(_tabela(), 100_000)
    assert not c["atinge"] and c["falta"] == pytest.approx(44_000)


def test_proposta_compromete_no_p10():
    t = _tabela()
    c = consorcio.montar_consorcio(t, 45_000)
    prop = consorcio.proposta_distribuidora(c, t)
    assert prop["compromisso_total_nm3_dia"] == 47_000
    assert "Compromisso" in consorcio.proposta_markdown(prop)


def test_previsao_das_plantas_demo_tem_faixa_e_nenhuma_atinge_sozinha():
    t = consorcio.prever_plantas(consorcio.plantas_demo()[:2], dias_historico=40, dias_futuro=10, n=12)
    assert (t["p10"] <= t["p50"]).all() and (t["p50"] <= t["p90"]).all()
    assert (t["p10"] < consorcio.META_ARSESP_NM3_DIA).all()


# --- polo de granjas -----------------------------------------------------------------------
def test_polo_mostra_ganho_por_granja_e_proximo_passo():
    d = polo_granjas.demo(n_granjas=24)
    p = d["polo"]
    assert p["polo"] and p["n_granjas"] >= 2 and p["ganho_medio_mes"] > 0
    assert len(p["mapa"]) == p["n_granjas"]
    plano = polo_granjas.plano_ate_credito(polo_granjas.SituacaoPolo())
    assert plano.loc[plano["situacao"] == "próximo", "passo"].iloc[0].startswith("Medidor")
    pronto = polo_granjas.SituacaoPolo(True, True, True, True)
    assert polo_granjas.prontidao_polo(pronto)["pronto"]


# --- pacote do credor -------------------------------------------------------------------------
@pytest.fixture(scope="module")
def pacote():
    leituras, chaves = medicao.demo(dias=14)
    teste = {"n": 200, "furos": 26, "p_valor": 0.17, "aprovado": True}
    pac = pacote_credor.montar_pacote("Usina X", leituras, chaves, 18e6, teste, 6.0, 8.55, 4, True,
                                      pacote_credor.chave_empresa_demo(), "Banco Y")
    return pac, leituras


def test_pacote_integro_confere_com_as_leituras(pacote):
    pac, leituras = pacote
    assert pac["corpo"]["prontidao"]["nota"] == 100
    assert pacote_credor.verificar_pacote(pac, leituras)["ok"]


def test_pacote_alterado_e_detectado(pacote):
    pac, leituras = pacote
    p2 = copy.deepcopy(pac)
    p2["corpo"]["lastro"]["valor_rs"] = 99e6
    assert not pacote_credor.verificar_pacote(p2)["ok"]
    l2 = copy.deepcopy(leituras)
    l2[3]["valor"] *= 2
    r = pacote_credor.verificar_pacote(pac, l2)
    assert not r["ok"]


def test_chave_errada_e_detectada(pacote):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    import base64
    pac, _ = pacote
    outra = base64.b64encode(Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    assert not pacote_credor.verificar_pacote(pac, chave_publica_esperada=outra)["ok"]


def test_nota_cai_com_o_que_falta():
    n = pacote_credor.nota_prontidao({"medicao_integra": True, "cobertura_dados": True, "lastro_testado": False,
                                      "historico_safras": False, "carbono_ok": True, "regras_em_dia": True})
    assert n["nota"] == 65 and len(n["faltam"]) == 2
