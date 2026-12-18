"""Testes da versão 0.7: previsão, biodigestor, medição assinada, monitor de regras, certificação, investidor."""
import copy

import numpy as np
import pytest

from safrix_biodigestor import ParametrosAM2, Planta, alerta_acidificacao, calibrar, medicoes_demo, prever, simular, volume_garantido
from safrix_certificacao import backtest_cobertura, backtest_simulado
from safrix_certificacao import teste_kupiec as kupiec
from safrix_medicao import Medidor, agregar_leituras, demo, intensidade_carbono, verificar
from safrix_monitor_regras import TEXTOS_DEMO, Extrator, triar
from safrix_parametros import Precos, Usina
from safrix_previsao import ModeloPreco, backtest, cenarios_previstos, gerar_historico, plano_robusto


def test_modelo_preco_quantis_ordenados_e_backtest():
    h = gerar_historico()
    p = ModeloPreco().ajustar(h["hidratado_m3"].to_numpy()).prever(4)
    assert (p["q10"] < p["q50"]).all() and (p["q50"] < p["q90"]).all()
    b = backtest(h["hidratado_m3"].to_numpy(), inicio=120)
    assert b["ganha_do_ingenuo"] and 0.6 <= b["cobertura_80"] <= 0.95


def test_plano_robusto_nunca_piora_a_cauda():
    b = Precos(); b.acucar_t = 1600
    c = cenarios_previstos(gerar_historico(base=b), base=b, n=120)
    r = plano_robusto(Usina(), c, aversao=1.0)
    assert r["ganho_cauda_vs_mediana"] >= 0
    r0 = plano_robusto(Usina(), c, aversao=0.0)
    assert r0["custo_na_media_vs_mediana"] <= 1e-6


def test_biodigestor_calibra_e_para_sem_alimentacao():
    med, _ = medicoes_demo(60)
    p, info = calibrar(med, Planta())
    assert info["erro_medio_pct"] < 6
    pv = prever(p, Planta(), med["vazao_m3"].to_numpy(), np.r_[np.full(10, 1000.0), np.zeros(20)],
                sigma_obs_rel=info["sigma_rel"], n=15)
    assert (pv["p10"] >= 0).all() and (pv["p10"] <= pv["p90"]).all()
    assert pv["p50"].iloc[-1] < 0.2 * pv["p50"].iloc[0]        # sem vinhaça, o metano cai
    vg = volume_garantido(pv)
    assert 0 < vg["fracao_garantida"] < 1


def test_biodigestor_sobrecarga_acidifica():
    normal = simular(ParametrosAM2(), Planta(), np.full(60, 1000.0))
    assert not alerta_acidificacao(normal)
    sobre = simular(ParametrosAM2(), Planta(), np.full(60, 20000.0), np.full(60, 40.0))   # 20x a vazão: carga excessiva
    assert alerta_acidificacao(sobre)


def test_medicao_detecta_alteracao_e_leitura_apagada():
    leit, chaves = demo(dias=14)
    assert verificar(leit, chaves, 24)["integra"]
    l2 = copy.deepcopy(leit)
    l2[3]["valor"] = 1.0
    del l2[20]
    tipos = {p["tipo"] for p in verificar(l2, chaves, 24)["problemas"]}
    assert "conteudo_alterado" in tipos and "leitura_faltando" in tipos


def test_medicao_chave_errada_e_reducao_plausivel():
    m = Medidor("X", "biometano_nm3")
    l = [m.ler("2026-08-01T00:00:00", 10.0)]
    outro = Medidor("X", "biometano_nm3")
    assert not verificar(l, {"X": outro.chave_publica_b64})["integra"]
    leit, chaves = demo()
    ic = intensidade_carbono(agregar_leituras(verificar(leit, chaves)["validas"]))
    assert ic["reducao_vs_diesel"].median() > 0.6
    assert ic["ic_gco2e_mj"].idxmax().strftime("%Y-%m-%d") == "2026-09-13"   # semana do vazamento


def test_monitor_prioriza_e_ignora_irrelevante():
    al = triar(TEXTOS_DEMO, hoje="2026-12-08")
    assert al[0].prioridade == "alta" and len([a for a in al if "poda" in a.titulo.lower()]) == 0
    e = Extrator().extrair(TEXTOS_DEMO[0])
    assert e.uf == "SP" and e.orgao == "ARSESP" and e.data == "2026-11-20"
    vencidas = triar([], hoje="2027-12-01")
    assert vencidas and all("sem verificação" in a.titulo for a in vencidas)


def test_certificacao_cobertura():
    assert backtest_cobertura([1] * 100, [0.5] * 10 + [2] * 90)["aprovado"]
    assert not backtest_cobertura([1] * 100, [0.5] * 30 + [2] * 70)["aprovado"]
    assert kupiec(10, 100)["p_valor"] > 0.9
    r, _, _ = backtest_simulado(safras=120)
    assert r["aprovado"]


def test_investidor_coerente():
    from safrix_investidor import mercado, projetar, rodada, unit_economics
    df = projetar()
    assert (df["receita"].diff().dropna() > 0).all()
    ue = unit_economics()
    assert ue["ltv_cac"] > 3
    m = mercado()
    assert m["tam"] > m["sam"] > m["som_ano5"]
    assert rodada()["seed_sugerida"] > 0


def test_premissas_inventario_e_avisos():
    from safrix_premissas import PREMISSAS, markdown, tabela, verificar
    assert len(PREMISSAS) >= 20 and {p.situacao for p in PREMISSAS} <= {"oficial", "referencia", "hipotese", "demonstracao"}
    assert set(tabela(1)["prioridade"]) == {1}
    assert "## 1. Antes do piloto" in markdown()
    av = verificar(hoje="2027-12-01")
    assert any("regra" in a for a in av) and any("mapeamento" in a for a in av)


def test_acv_compara_com_referencias_oficiais():
    from safrix_medicao import FATORES_ACV
    assert FATORES_ACV["biometano_ref_gco2e_por_mj"] == 8.55 and FATORES_ACV["gnv_gco2e_por_mj"] == 76.85
    leit, chaves = demo(dias=14)
    ic = intensidade_carbono(agregar_leituras(verificar(leit, chaves)["validas"]))
    assert {"reducao_vs_gnv", "acima_da_referencia"} <= set(ic.columns)


def test_config_seguro_por_padrao_e_segredos():
    import os
    from safrix_config import aplicar_segredos, carregar
    c = carregar({})
    assert not c.modo_demo and c.problemas()                     # sem chave: não sobe com dados reais
    d = carregar({"SAFRIX_MODO_DEMO": "1"})
    assert d.modo_demo and not d.problemas() and d.banco.startswith("/tmp")
    assert carregar({"SAFRIX_AMBIENTE": "producao", "SAFRIX_MODO_DEMO": "1", "SAFRIX_CHAVE_MESTRA": "x"}).problemas()
    os.environ.pop("SAFRIX_TESTE_X", None)
    aplicar_segredos({"SAFRIX_TESTE_X": "1", "auth": {"a": 1}, "OUTRA": "y"})
    assert os.environ.pop("SAFRIX_TESTE_X") == "1" and "OUTRA" not in os.environ


def test_api_saude_sem_token(tmp_path):
    import io, json
    from safrix_acesso import ValidadorOIDC
    from safrix_api import criar_app
    from safrix_plataforma import Plataforma
    app = criar_app(Plataforma(str(tmp_path / "t.db")), ValidadorOIDC([]))
    status = {}
    corpo = app({"REQUEST_METHOD": "GET", "PATH_INFO": "/saude", "wsgi.input": io.BytesIO()},
                lambda s, h: status.setdefault("s", s))
    assert status["s"].startswith("200") and json.loads(b"".join(corpo))["status"] == "ok"
