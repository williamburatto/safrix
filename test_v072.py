"""Testes da 0.7.2: textos editáveis, decisões e indicadores de adoção."""
import copy

from safrix_adocao import indicadores
from safrix_plataforma import Plataforma
from safrix_textos import ABAS, carregar, validar


def test_textos_validos_e_cobrem_todas_as_abas():
    assert validar() == []
    d = copy.deepcopy(carregar())
    d["ajuda"].pop("plano")
    d["tour"][0]["texto"] = ""
    erros = validar(d)
    assert any("plano" in e for e in erros) and any("tour" in e for e in erros)
    assert set(ABAS) <= set(carregar()["ajuda"])


def test_indicadores_de_adocao():
    ex = [{"tipo": "plano_semana", "usuario": "a", "resumo": {"semana": "2026-W30"}},
          {"tipo": "decisao_plano", "usuario": "a", "resumo": {"semana": "2026-W30", "seguiu": True, "motivo": "ok"}},
          {"tipo": "decisao_plano", "usuario": "b", "resumo": {"semana": "2026-W31", "seguiu": False,
                                                              "categoria": "contrato ou cliente", "motivo": ""}}]
    i = indicadores(ex)
    assert i["semanas_com_plano"] == 2 and i["decisoes"] == 2 and i["usuarios"] == 2
    assert i["taxa_seguidas"] == 0.5 and i["taxa_com_motivo"] == 0.5
    assert i["motivos_de_ajuste"] == {"contrato ou cliente": 1}
    assert indicadores([])["taxa_seguidas"] is None


def test_listar_execucoes_por_cliente(tmp_path):
    p = Plataforma(str(tmp_path / "a.db"))
    for c in ("u1", "u2"):
        p.criar_cliente(c, c, f"{c}.com")
        p.vincular(f"x@{c}.com", c, "analista")
    s1 = p.abrir_sessao("x@u1.com", "u1")
    s1.registrar_execucao("decisao_plano", None, {"semana": "W1", "seguiu": True, "motivo": "m"})
    s1.registrar_execucao("outro", None, {})
    assert [e["tipo"] for e in s1.listar_execucoes(("decisao_plano",))] == ["decisao_plano"]
    assert p.abrir_sessao("x@u2.com", "u2").listar_execucoes() == []      # isolamento entre clientes
