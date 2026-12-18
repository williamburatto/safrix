"""Testes da versão 0.4: conectores, nuvem, LGPD, login e piloto sombra."""
import json
import os
import sqlite3
import time

import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from safrix import lgpd
from safrix_acesso import ProvedorOIDC, ValidadorOIDC, sessao_por_email, sessao_por_token
from safrix_conectores import (ConectorArquivo, ConectorREST, carregar_mapeamento, juntar, numero_br,
                                semana_iso, MapeamentoInvalido)
from safrix_modelo import documentacao_markdown, json_schema, campos_pessoais
from safrix_piloto import avaliar_piloto, gerar_exportacoes_demo, montar_semanas
from safrix_plataforma import AcessoNegado, Plataforma


@pytest.fixture(scope="module")
def exportacoes(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("exp")
    gerar_exportacoes_demo(pasta, semanas=12)
    return pasta


@pytest.fixture(scope="module")
def extracao(exportacoes):
    return juntar(ConectorArquivo(carregar_mapeamento("gatec_exportacao"), exportacoes).extrair(),
                  ConectorArquivo(carregar_mapeamento("senior_erp_exportacao"), exportacoes).extrair())


def test_numeros_e_semanas_brasileiros():
    assert numero_br("16.332.880") == 16332880
    assert numero_br("1.234,56") == pytest.approx(1234.56)
    assert numero_br("1,234.56", "en") == pytest.approx(1234.56)
    assert numero_br("") is None
    assert semana_iso("05/04/2027", "%d/%m/%Y") == "2027-W14"
    assert semana_iso("2027-W14") == "2027-W14"


def test_modelo_documentado():
    md = documentacao_markdown()
    assert "moagem" in md and "**sim**" in md
    sch = json_schema()
    assert set(sch["$defs"]) >= {"unidade", "moagem", "producao", "preco", "contrato", "fornecedor"}
    assert sch["$defs"]["fornecedor"]["properties"]["cpf_cnpj"]["x-dado-pessoal"] is True
    assert "cpf_cnpj" in campos_pessoais("fornecedor")


def test_conectores_agregam_e_convertem(extracao):
    assert extracao.qualidade() == 1.0
    assert len(extracao.dados["moagem"]) == 12          # diário -> semanal
    m = extracao.dados["moagem"][0]
    assert 90_000 < m["cana_t"] < 150_000                # kg -> t
    assert {p["produto"] for p in extracao.dados["preco"]} >= {"acucar_t", "anidro_m3", "cbio"}


def test_mapeamento_invalido(tmp_path):
    ruim = {"nome": "x", "sistema": "x", "entidades": {"moagem": {"origem": "a.csv", "campos": {"inexistente": "A"}}}}
    p = tmp_path / "m.json"; p.write_text(json.dumps(ruim))
    with pytest.raises(MapeamentoInvalido):
        carregar_mapeamento(p)


def test_coluna_ausente_vira_problema(tmp_path, exportacoes):
    (tmp_path / "gatec_moagem_diaria.csv").write_text("COD_UNIDADE;DATA_MOAGEM\nU01;05/04/2027\n")
    ext = ConectorArquivo(carregar_mapeamento("gatec_exportacao"), tmp_path).extrair(["moagem"])
    assert ext.graves and "ausente" in ext.graves[0].mensagem


def test_conector_rest_pagina():
    class Resp:
        def __init__(self, itens): self.itens = itens
        def raise_for_status(self): pass
        def json(self): return {"items": self.itens}

    class Sessao:
        def __init__(self): self.chamadas = []
        def get(self, url, headers, params, timeout):
            self.chamadas.append(params["page"])
            assert headers["Authorization"] == "Bearer t"
            base = [{"COD_UNIDADE": "U01", "DATA_MOAGEM": f"0{params['page'] + 5}/04/2027",
                     "PESO_LIQUIDO_KG": "100.000", "ATR_KG_T": "140,0"}]
            return Resp(base * (2 if params["page"] == 0 else 1))

    s = Sessao()
    c = ConectorREST(carregar_mapeamento("gatec_exportacao"), {"url_base": "https://api.exemplo", "token": "t", "tamanho": 2}, s)
    ext = c.extrair(["moagem"])
    assert s.chamadas == [0, 1]
    assert ext.dados["moagem"][0]["cana_t"] == pytest.approx(300.0)


def test_lgpd_pseudonimiza_e_cruza(extracao):
    seg = b"s" * 32
    prot = lgpd.proteger(extracao, seg)
    assert lgpd.verificar_sem_dado_pessoal(prot.dados) == []
    f = prot.dados["fornecedor"][0]
    assert f["nome"] is None and f["cpf_cnpj"].startswith("pseud:")
    cpf = extracao.dados["fornecedor"][0]["cpf_cnpj"]
    # mesmo CPF com ou sem pontuação gera o mesmo código
    assert lgpd.pseudonimo(cpf, seg) == lgpd.pseudonimo("".join(ch for ch in cpf if ch.isdigit()), seg)
    assert lgpd.pseudonimo(cpf, seg) != lgpd.pseudonimo(cpf, b"o" * 32)


def test_plataforma_isolamento_papeis_trilha(tmp_path, extracao):
    p = Plataforma(str(tmp_path / "b.db"))
    p.criar_cliente("A", "Grupo A", "a.com.br"); p.criar_cliente("B", "Grupo B")
    p.vincular("ana@a.com.br", "A", "admin"); p.vincular("leo@a.com.br", "A", "leitor"); p.vincular("bia@b.com", "B", "analista")
    sa = sessao_por_email(p, "ana@a.com.br")
    cid = sa.salvar_conjunto("safra", extracao)
    with pytest.raises(AcessoNegado):
        sessao_por_email(p, "bia@b.com").carregar_conjunto(cid)
    with pytest.raises(AcessoNegado):
        sessao_por_email(p, "leo@a.com.br").salvar_conjunto("x", extracao)
    with pytest.raises(AcessoNegado):
        p.abrir_sessao("bia@b.com", "A")
    cpf = extracao.dados["fornecedor"][0]["cpf_cnpj"]
    assert sa.titular_localizar(cpf)
    assert sa.titular_eliminar(cpf) == 1
    assert not sa.titular_localizar(cpf)
    assert p.verificar_trilha("A") == (True, None)
    con = sqlite3.connect(str(tmp_path / "b.db"))
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM trilha WHERE id=1")
    con.rollback()
    con.execute("DROP TRIGGER trilha_sem_update")
    con.execute("UPDATE trilha SET usuario='x' WHERE id=(SELECT MIN(id) FROM trilha WHERE cliente_id='A')")
    con.commit(); con.close()
    ok, quebra = p.verificar_trilha("A")
    assert not ok and quebra is not None


def test_criptografia_em_repouso(tmp_path, extracao, monkeypatch):
    monkeypatch.setenv("SAFRIX_CHAVE_MESTRA", Fernet.generate_key().decode())
    p = Plataforma(str(tmp_path / "c.db"))
    p.criar_cliente("A", "A"); p.vincular("a@a.com", "A", "analista")
    s = p.abrir_sessao("a@a.com", "A")
    cid = s.salvar_conjunto("x", extracao)
    bruto = sqlite3.connect(str(tmp_path / "c.db")).execute("SELECT conteudo FROM conjuntos").fetchone()[0]
    assert b"moagem" not in bruto
    assert len(s.carregar_conjunto(cid).dados["moagem"]) == 12


def test_retencao(tmp_path, extracao):
    from datetime import datetime, timedelta, timezone
    p = Plataforma(str(tmp_path / "r.db"))
    p.criar_cliente("A", "A", retencao_dias=30); p.vincular("a@a.com", "A", "analista")
    p.abrir_sessao("a@a.com", "A").salvar_conjunto("x", extracao)
    assert p.aplicar_retencao(datetime.now(timezone.utc) + timedelta(days=31)) == {"A": 1}


def test_login_oidc(tmp_path):
    p = Plataforma(str(tmp_path / "o.db"))
    p.criar_cliente("A", "A", "a.com.br"); p.vincular("ana@a.com.br", "A", "admin")
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(RSAAlgorithm.to_jwk(k.public_key())); jwk["kid"] = "k1"
    prov = ProvedorOIDC("teste", "https://idp.exemplo", "safrix", jwks={"keys": [jwk]})
    v = ValidadorOIDC([prov]); agora = int(time.time())

    def tok(**extra):
        c = {"iss": "https://idp.exemplo", "aud": "safrix", "iat": agora, "exp": agora + 300, "email": "ana@a.com.br"}
        c.update(extra)
        return jwt.encode(c, k, algorithm="RS256", headers={"kid": "k1"})

    assert sessao_por_token(p, v, tok()).papel == "admin"
    for ruim in (tok(aud="outro"), tok(exp=agora - 100), tok(iss="https://falso"), tok(email_verified=False)):
        with pytest.raises(AcessoNegado):
            sessao_por_token(p, v, ruim)
    outra = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forjado = jwt.encode({"iss": "https://idp.exemplo", "aud": "safrix", "iat": agora, "exp": agora + 300,
                          "email": "ana@a.com.br"}, outra, algorithm="RS256", headers={"kid": "k1"})
    with pytest.raises(AcessoNegado):
        sessao_por_token(p, v, forjado)


def test_piloto_sombra(extracao):
    sem = montar_semanas(extracao, "U01")
    assert len(sem) == 12
    assert sem[0].usina.acucar_min_t == pytest.approx(3000.0)
    assert sem[0].usina.cap_upgrading_nm3 == 0.0          # escopo: só o mix
    res = avaliar_piloto(sem, n_boot=300)
    # Com preço perfeito, o Safrix nunca perde para a decisão real (mesmo ATR e capacidades)
    assert (res.tabela["teto"] >= -1e-3).all()
    assert res.teto_total >= res.ganho_total - 1e-6
    assert res.ganho_ic90[0] <= res.ganho_total <= res.ganho_ic90[1]
    assert set(res.resumo()) >= {"ganho_medido", "ic90", "teto_informacao_perfeita"}
