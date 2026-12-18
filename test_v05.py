"""Testes da versão 0.5: lastro, benchmark, parceiros e API v1."""
import io
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from safrix import benchmark as bm
from safrix_acesso import ProvedorOIDC, ValidadorOIDC
from safrix_api import criar_app
from safrix_lastro import (DuplaContagem, RegistroLastro, calcular_lastro, dossie_lastro, fator_historico,
                            limite_credito, nota_risco, simular_lastro)
from safrix_lastro import testes_de_estresse as estresse
from safrix_parametros import Precos, Usina
from safrix_parceiros import criar_parceiro, exportar_plano_erp, indicar_cliente, relatorio_repasse
from safrix_plataforma import AcessoNegado, Plataforma


@pytest.fixture(scope="module")
def sim():
    return simular_lastro(Usina(), Precos(), n=150)


@pytest.fixture
def plat(tmp_path):
    p = Plataforma(str(tmp_path / "v5.db"))
    p.criar_cliente("A", "Grupo A", "a.com.br")
    p.vincular("ana@a.com.br", "A", "admin")
    return p


def test_lastro_conservador_e_coerente(sim):
    L = calcular_lastro(sim)
    assert 0 < L.total < L.total_p50
    part = L.participacao()
    assert abs(sum(part.values()) - 1) < 1e-9
    assert part["cbio"] < 0.05                 # CBIO é complemento, não o lastro principal
    comp = calcular_lastro(sim, {"etanol_m3": 50_000})
    assert comp.total < L.total


def test_limite_historico_e_estresse(sim):
    L = calcular_lastro(sim)
    assert fator_historico([]) == 0.5
    assert fator_historico([{"erro": 0.05}, {"erro": 0.08}, {"erro": 0.02}]) == 0.8
    assert fator_historico([{"erro": 0.05}, {"abaixo_p10": True}]) == 0.5
    assert fator_historico([{"erro": 0.01}, {"inadimplencia": True}]) == 0.0
    nota = nota_risco(0.97, L, 60, True)
    assert 0 <= nota <= 100
    lim = limite_credito(L, 0.5, nota)
    assert lim["limite"] < L.total
    est = estresse(sim, lim["limite"])
    assert set(est["choques"]) == {"preco_cbio_minimo_24m", "demanda_cbio_menos_15", "safra_menos_15", "etanol_menos_20"}
    assert all(v["lastro"] <= L.total + 1e-6 for v in est["choques"].values())
    assert not estresse(sim, L.total)["aprovado"]   # limite igual ao lastro não passa na folga
    assert limite_credito(L, 0.8, 40)["limite"] == 0.0


def test_registro_veda_dupla_contagem(plat):
    s = plat.abrir_sessao("ana@a.com.br", "A")
    r = RegistroLastro(s)
    r.prever("U1", "etanol_m3", "2027/28", 100_000)
    r.comprometer("U1", "etanol_m3", "2027/28", 60_000, "B3-CPR-001")
    with pytest.raises(DuplaContagem):
        r.comprometer("U1", "etanol_m3", "2027/28", 50_000, "B3-CPR-002")   # passa do saldo
    with pytest.raises(DuplaContagem):
        r.comprometer("U1", "etanol_m3", "2027/28", 1_000, "B3-CPR-001")    # mesmo registro
    r.liquidar("B3-CPR-001", "etanol_m3")
    sd = r.saldo("U1", "etanol_m3", "2027/28")
    assert sd.entregue == 60_000 and sd.livre == pytest.approx(40_000)
    with pytest.raises(ValueError):
        r.registrar_realizado("U1", "2027/28", "etanol_m3", 1)               # sem previsão antes
    r.registrar_previsao("U1", "2027/28", "etanol_m3", 90_000, 100_000)
    r.registrar_realizado("U1", "2027/28", "etanol_m3", 104_000)
    h = r.historico("U1")
    assert h[0]["erro"] == pytest.approx(0.04) and not h[0]["abaixo_p10"]
    assert plat.verificar_trilha("A") == (True, None)


def test_dossie_lastro(plat):
    s = plat.abrir_sessao("ana@a.com.br", "A")
    d = dossie_lastro(s, "U1", "2027/28", Usina(), Precos(), 0.95, n=80)
    assert d["lastro"] > 0 and d["limite"]["limite"] > 0
    assert RegistroLastro(s).saldo("U1", "etanol_m3", "2027/28").previsto > 0


def test_benchmark_consentimento_e_k_minimo(tmp_path):
    p = Plataforma(str(tmp_path / "b.db"))
    sessoes = []
    for i in range(6):
        p.criar_cliente(f"C{i}", f"Grupo {i}"); p.vincular(f"adm{i}@x.com", f"C{i}", "admin")
        sessoes.append(p.abrir_sessao(f"adm{i}@x.com", f"C{i}"))
    with pytest.raises(AcessoNegado):
        bm.contribuir(sessoes[0], "U", "2027/28", {"atr_kg_t": 140}, "SP", "grande")
    for i, s in enumerate(sessoes[:4]):
        bm.consentir(s, "U")
        bm.contribuir(s, "U", "2027/28", {"atr_kg_t": 130 + 5 * i, "ignorado": 1}, "SP", "grande")
    r = bm.comparar(sessoes[0], "U", "2027/28", {"atr_kg_t": 150})
    assert r["atr_kg_t"]["disponivel"] is False              # só 4 usinas
    bm.consentir(sessoes[4], "U"); bm.contribuir(sessoes[4], "U", "2027/28", {"atr_kg_t": 150}, "SP", "media")
    r = bm.comparar(sessoes[0], "U", "2027/28", {"atr_kg_t": 150})
    assert r["atr_kg_t"]["usinas"] == 5 and r["atr_kg_t"]["percentil"] == 80.0
    assert bm.comparar(sessoes[0], "U", "2027/28", {"atr_kg_t": 150}, porte_usina="grande")["atr_kg_t"]["disponivel"] is False
    with pytest.raises(AcessoNegado):
        bm.comparar(sessoes[5], "U", "2027/28", {"atr_kg_t": 150})   # quem não contribui não vê
    bm.consentir(sessoes[4], "U", ativo=False)                     # revogar apaga
    assert bm.comparar(sessoes[0], "U", "2027/28", {"atr_kg_t": 150})["atr_kg_t"]["disponivel"] is False


def test_parceiro_repasse_e_exportacao(plat, tmp_path):
    s = plat.abrir_sessao("ana@a.com.br", "A")
    dossie_lastro(s, "U1", "2027/28", Usina(), Precos(), 0.95, n=40)
    criar_parceiro(plat, "senior", "Senior Sistemas", 0.20)
    indicar_cliente(plat, "senior", "A", usinas=2, desde="2026-01-01")
    mes = time.strftime("%Y-%m")
    rel = relatorio_repasse(plat, "senior", mes)
    assert rel["faturamento"] == pytest.approx(2 * 40_000 + 15_000)
    assert rel["repasse"] == pytest.approx(0.2 * rel["faturamento"])
    with pytest.raises(ValueError):
        criar_parceiro(plat, "x", "X", 0.9)
    df = exportar_plano_erp({"acucar_t": 7000, "anidro_m3": 2000.5, "hidratado_m3": 2500}, "U01", "2027-W20",
                            "senior_erp_exportacao", tmp_path / "plano.csv")
    linha = df.iloc[0]
    assert linha["ACUCAR_KG"] == 7_000_000 and linha["ANIDRO_L"] == 2_000_500 and linha["CODFIL"] == "U01"
    assert (tmp_path / "plano.csv").exists()


def _token(k, email="ana@a.com.br"):
    agora = int(time.time())
    return jwt.encode({"iss": "https://idp", "aud": "safrix", "iat": agora, "exp": agora + 300, "email": email},
                      k, algorithm="RS256", headers={"kid": "k1"})


def test_api_v1(plat):
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(RSAAlgorithm.to_jwk(k.public_key())); jwk["kid"] = "k1"
    app = criar_app(plat, ValidadorOIDC([ProvedorOIDC("t", "https://idp", "safrix", jwks={"keys": [jwk]})]))

    def chamar(metodo, caminho, corpo=None, token=None):
        dados = json.dumps(corpo or {}).encode()
        env = {"REQUEST_METHOD": metodo, "PATH_INFO": caminho, "CONTENT_LENGTH": str(len(dados)),
               "wsgi.input": io.BytesIO(dados)}
        if token:
            env["HTTP_AUTHORIZATION"] = "Bearer " + token
        st = {}
        corpo_r = b"".join(app(env, lambda s, h: st.update(s=s)))
        return st["s"], json.loads(corpo_r)

    assert chamar("GET", "/v1/contrato")[0].startswith("401")
    tok = _token(k)
    st, c = chamar("GET", "/v1/contrato", token=tok)
    assert st.startswith("200") and c["versao"] == "1.0"
    st, c = chamar("POST", "/v1/plano-semana", {"precos": {"hidratado_m3": 3000}}, tok)
    assert st.startswith("200") and c["status"] == "otimo"
    st, c = chamar("POST", "/v1/plano-semana", {"precos": {"inventado": 1}}, tok)
    assert st.startswith("400")
    st, c = chamar("POST", "/v1/lastro", {"usina_nome": "U1", "safra": "2027/28", "qualidade_dados": 0.9, "cenarios": 40}, tok)
    assert st.startswith("200") and c["lastro"] > 0
    st, c = chamar("POST", "/v1/exportar-plano", {"plano": {"acucar_t": 1}, "unidade_id": "U01", "semana": "2027-W20",
                                                  "mapeamento": "senior_erp_exportacao"}, tok)
    assert st.startswith("200") and c["linhas"][0]["ACUCAR_KG"] == 1000
    assert chamar("POST", "/v1/nada", {}, tok)[0].startswith("404")
    assert chamar("POST", "/v1/plano-semana", {}, _token(k, "intruso@z.com"))[0].startswith("401")
