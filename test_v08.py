"""Testes da 0.8: saúde financeira de grupos e estruturação de usinas pequenas."""
from dataclasses import replace

from safrix_estruturacao import (ACOES, PerfilUsina, diagnosticar as diag_est, plano_12_meses, prontidao_credito,
                                  respostas_demo)
from safrix_saude import (capex_seguro, desinvestir, diagnosticar, efeito_safrix, estressar, grupo_demo, indicadores,
                           trajetoria)


def test_diagnostico_aponta_os_gargalos_do_grupo_endividado():
    g = grupo_demo()
    d = diagnosticar(g)
    temas = {x["tema"] for x in d["gargalos"]}
    assert {"Dívida", "Juros", "Investimento", "Caixa"} <= temas
    assert d["gargalos"][0]["gravidade"] == "alta"
    saudavel = replace(g, divida_liquida_mi=5_000, capex_expansao_mi=0, selic=0.10)
    assert not [x for x in diagnosticar(saudavel)["gargalos"] if x["gravidade"] == "alta"]


def test_termometro_reage_a_divida_e_juros():
    g = grupo_demo()
    p_alta = estressar(g)["prob_rompe_limite"]
    p_baixa = estressar(replace(g, divida_liquida_mi=8_000, capex_expansao_mi=0))["prob_rompe_limite"]
    assert p_alta > 0.5 > 0.1 > p_baixa
    assert estressar(replace(g, selic=0.10))["prob_rompe_limite"] < p_alta


def test_desinvestimento_cumpre_alvo_e_respeita_o_nucleo():
    g = grupo_demo()
    r = desinvestir(g)
    assert r["viavel"] and r["alavancagem_final"] <= g.limite_alavancagem + 1e-6
    assert r["ebitda_perdido_mi"] <= 0.40 * g.ebitda + 1e-6
    assert r["valor_destruido_mi"] <= r["comparacao"]["regra_maiores"]["valor_destruido_mi"] + 1e-6
    assert not desinvestir(replace(g, divida_liquida_mi=5_000))["necessario"]
    assert not desinvestir(g, alvo=1.0)["viavel"]                     # vender não basta


def test_capex_seguro_e_trajetoria():
    g = grupo_demo()
    assert capex_seguro(g)["capex_seguro_mi"] == 0.0                   # endividado: primeiro reduzir a dívida
    sadio = replace(g, divida_liquida_mi=9_000)
    cs = capex_seguro(sadio)
    assert cs["capex_seguro_mi"] > 0
    assert estressar(replace(sadio, capex_expansao_mi=cs["capex_seguro_mi"]), n=3000)["prob_rompe_limite"] <= 0.11
    t = trajetoria(g)
    assert (t.loc["1. Manter o plano", 3] > t.loc["3. + Safrix", 3] > t.loc["4. + venda ótima de usinas", 3])
    ef = efeito_safrix(g)
    assert ef["alavancagem_depois"] < ef["alavancagem_antes"] and indicadores(g)["juros_mi"] > 0


def test_estruturacao_plano_respeita_dependencias_e_capacidade():
    d = diag_est(respostas_demo())
    assert d.set_index("dimensao").loc["dados", "nivel"] == 1
    p = plano_12_meses(d, PerfilUsina())
    fim = dict(zip(p["id"], p["mes_fim"]))
    ini = dict(zip(p["id"], p["mes_inicio"]))
    req = {a.id: a.requer for a in ACOES}
    for i in p["id"]:
        for r in req[i]:
            if r in fim:
                assert ini[i] > fim[r]
    for m in range(1, 13):
        assert ((p["mes_inicio"] <= m) & (p["mes_fim"] >= m)).sum() <= 2
    assert p.iloc[0]["id"] == "exportacao"                              # destrava o resto, vem primeiro
    assert not prontidao_credito(d)["pronta"]
    tudo_sim = {k: [True, True, True] for k in respostas_demo()}
    assert prontidao_credito(diag_est(tudo_sim))["pronta"] and plano_12_meses(diag_est(tudo_sim)).empty


def test_mercado_reestruturacao_coerente():
    from safrix_saude import PremissasMercadoReestruturacao, mercado_reestruturacao
    r = mercado_reestruturacao()
    assert abs(r["tam_mi_ano"] - sum(r["segmentos_mi_ano"].values())) < 1e-9
    assert r["tam_mi_ano"] > r["sam_mi_ano"] > r["som_mi_ano"] > 0
    assert 100 < r["divida_setor_bi"] < 120
    r2 = mercado_reestruturacao(PremissasMercadoReestruturacao(grupos_grandes=120))
    assert r2["tam_mi_ano"] > r["tam_mi_ano"]
