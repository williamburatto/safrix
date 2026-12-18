"""Confere se todos os arquivos do Safrix chegaram ao repositório.

Como os arquivos ficam todos na raiz (sem pastas), um envio pelo navegador
pode deixar algum para trás. O app e o comando `python safrix_cli.py verificar`
usam esta lista para dizer exatamente o que falta.
"""
from __future__ import annotations

from pathlib import Path

RAIZ = Path(__file__).parent

DADOS = ["textos_app.json", "regras_regulatorias.json", "rotas_combustiveis.json", "paises.json",
         "mapeamento_gatec_exportacao.json", "mapeamento_senior_erp_exportacao.json", "mapeamento_planilha_padrao.json"]
ENTRADA = ["streamlit_app.py", "safrix_app.py", "safrix_telas.py", "safrix.py", "requirements.txt"]
MODULOS = ["acesso", "adocao", "api", "auditoria", "bancavel", "benchmark", "biodigestor", "carteira", "certificacao", "cli",
           "conectores", "config", "configuracao", "consorcio", "estruturacao", "expansao", "geo", "horizonte", "integridade",
           "investidor", "lastro", "lgpd", "medicao", "milho", "modelo", "monitor_regras", "otimizador", "pacote_credor",
           "paises", "parametros", "parceiros", "piloto", "plataforma", "polo_granjas", "polos", "premissas", "previsao",
           "regulatorio", "relatorio", "rotas", "saude", "sensibilidade", "textos", "wsgi"]
RECOMENDADOS = [".gitignore", "README.md", "secrets.toml.exemplo"]


def necessarios() -> list[str]:
    return ENTRADA + [f"safrix_{m}.py" for m in MODULOS] + DADOS


def verificar(raiz: Path | None = None) -> dict:
    r = Path(raiz or RAIZ)
    faltam = [a for a in necessarios() if not (r / a).is_file()]
    avisos = [a for a in RECOMENDADOS if not (r / a).is_file()]
    if (r / "secrets.toml").exists() or (r / ".streamlit" / "secrets.toml").exists():
        avisos.append("há um secrets.toml no repositório: apague e use os Secrets do Streamlit")
    return {"ok": not faltam, "faltam": faltam, "avisos": avisos, "total": len(necessarios())}
