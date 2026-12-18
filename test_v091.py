"""Testes da 0.9.1: nome Safrix, arquivos num nível só e conferência da instalação."""
import shutil
from pathlib import Path

import pytest

import safrix
from safrix_conectores import PASTA_MAPEAMENTOS, carregar_mapeamento
from safrix_instalacao import necessarios, verificar

RAIZ = Path(__file__).parent


def test_versao_e_import_pelo_nome_curto():
    assert safrix.__version__ == "0.9.1"
    from safrix import milho
    assert milho.__name__ == "safrix_milho"
    with pytest.raises(AttributeError):
        safrix.nao_existe


def test_instalacao_completa_e_sem_pastas():
    r = verificar()
    assert r["ok"], r["faltam"]
    assert not [p for p in RAIZ.iterdir() if p.is_dir() and not p.name.startswith((".", "__"))]


def test_instalacao_aponta_o_que_falta(tmp_path):
    for a in necessarios():
        shutil.copy(RAIZ / a, tmp_path / a)
    (tmp_path / "paises.json").unlink()
    r = verificar(tmp_path)
    assert not r["ok"] and r["faltam"] == ["paises.json"]


def test_mapeamentos_achados_pelo_nome():
    nomes = sorted(p.stem.removeprefix("mapeamento_") for p in PASTA_MAPEAMENTOS.glob("mapeamento_*.json"))
    assert {"gatec_exportacao", "senior_erp_exportacao"} <= set(nomes)
    assert carregar_mapeamento("gatec_exportacao").sistema


def test_nenhum_nome_antigo_nos_arquivos():
    antigos = []
    for p in RAIZ.iterdir():
        if p.is_file() and p.suffix in {".py", ".md", ".json", ".toml", ".yml", ".txt"} and p.name not in (Path(__file__).name, "CHANGELOG.md"):
            t = p.read_text(encoding="utf-8")
            if "bioplan" in t.lower():
                antigos.append(p.name)
    assert not antigos, antigos
