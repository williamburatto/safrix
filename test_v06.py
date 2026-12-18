"""Testes da versão 0.6: novas rotas de combustível e radar internacional."""
from datetime import date

import pytest

from safrix_rotas import BaseUsina, avaliar, carregar, comparar, elegivel, fluxos, premissas, radar, sensibilidade


@pytest.fixture(scope="module")
def dados():
    return carregar()


def test_elegibilidade_por_pais(dados):
    assert elegivel("atj_1g", "UE_ReFuelEU", dados)[0] is False      # UE exclui culturas alimentares
    assert elegivel("atj_2g", "UE_ReFuelEU", dados)[0] is True       # bagaço entra
    assert elegivel("atj_1g", "EUA_45Z", dados)[0] is False          # 45Z exclui etanol brasileiro desde 2026
    assert elegivel("atj_1g", "BR_ProBioQAV", dados)[0] is True
    r = avaliar("atj_1g", "UE_ReFuelEU", dados=dados, n_mc=10)
    assert r["vpl"] is None and r["prob_vpl_positivo"] is None


def test_preco_de_equilibrio_zera_o_vpl(dados):
    r = avaliar("biometanol", "MAR_UE", dados=dados, n_mc=50)
    base, P = BaseUsina(), premissas(dados)
    f = fluxos("biometanol", "MAR_UE", base, dados, P, mult_preco=r["preco_equilibrio"] / r["preco_atual"])
    from safrix_rotas import _anuidade
    a = _anuidade(P["taxa_desconto_real"], int(P["vida_util_anos"]))
    assert -f["capex"] + f["fluxo_anual"] * a == pytest.approx(0, abs=1e3)


def test_custo_de_oportunidade_do_etanol(dados):
    base = BaseUsina(fracao_etanol_atj=0.3)
    f = fluxos("atj_1g", "BR_ProBioQAV", base, dados)
    P = premissas(dados)
    m3 = base.etanol_m3_ano * 0.3
    assert f["custo_var"] > m3 * P["etanol_hidratado_brl_m3"]       # o etanol desviado é custo
    dobro = fluxos("atj_1g", "BR_ProBioQAV", BaseUsina(fracao_etanol_atj=0.6), dados)
    assert dobro["q"] == pytest.approx(2 * f["q"])


def test_beccs_sem_dupla_contagem(dados):
    so_cbio = fluxos("beccs", "BR_RENOVABIO", BaseUsina(), dados)
    so_remocao = fluxos("beccs", "REMOCAO_VOL", BaseUsina(fracao_co2_remocao=1.0), dados)
    meio = fluxos("beccs", "REMOCAO_VOL", BaseUsina(fracao_co2_remocao=0.5), dados)
    assert meio["preco"] == pytest.approx((so_cbio["preco"] + so_remocao["preco"]) / 2)
    assert meio["receita"] < so_remocao["receita"]                  # nunca soma CBIO e remoção na mesma tonelada


def test_emetanol_limitado_pelo_co2(dados):
    f = fluxos("emetanol", "MAR_UE", BaseUsina(etanol_m3_ano=1000, emetanol_t_ano=1e6), dados)
    assert f["q"] == pytest.approx(1000 * 0.75 / 1.375)


def test_comparar_ordena_e_radar_marca_vencidos(dados):
    df = comparar(dados=dados, n_mc=50)
    eleg = df[df["elegivel"]]
    assert list(eleg["vpl"]) == sorted(eleg["vpl"], reverse=True)
    assert not df[~df["elegivel"]].empty
    rv = radar(dados, hoje=date(2027, 6, 1), dias_validade=120)
    assert rv["revisar"].all()
    assert not radar(dados, hoje=date(2026, 12, 8), dias_validade=10_000)["revisar"].any()


def test_sensibilidade(dados):
    s = sensibilidade("atj_1g", "BR_ProBioQAV", dados=dados)
    assert s.iloc[0]["amplitude"] >= s.iloc[-1]["amplitude"]
    assert {"preço do produto", "capex"} <= set(s["premissa"])
