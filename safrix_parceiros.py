"""Camada de parceria: o que torna o Safrix fácil de vender junto com um ERP.

- Parceiros (ex.: Senior) indicam clientes; cada uso faturável do cliente é
  medido a partir da trilha de execuções e gera o repasse combinado.
- O plano do Safrix volta para o ERP no formato que ele lê: o mesmo
  mapeamento que traz os dados (conectores) é usado ao contrário.
- Tabela de preços por uso em um só lugar, para a nota fiscal e o repasse
  baterem com a trilha de auditoria.

Valores da tabela de preços são hipóteses de demonstração.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path

import pandas as pd

from safrix_conectores import Mapeamento, carregar_mapeamento
from safrix_plataforma import Plataforma, _agora

PRECO_POR_USO = {  # R$ por execução registrada (hipótese)
    "plano_semana": 0.0,          # incluso na assinatura
    "piloto_sombra": 0.0,
    "dossie_lastro": 15_000.0,
    "dossie_bancavel": 25_000.0,
    "benchmark": 0.0,
}
ASSINATURA_MENSAL = 40_000.0    # R$ por usina ativa (hipótese)

INVERSAS = {"kg_para_t": "t_para_kg", "l_para_m3": "m3_para_l", "kwh_para_mwh": "mwh_para_kwh"}
CONV_INV = {"t_para_kg": lambda v: v * 1000.0, "m3_para_l": lambda v: v * 1000.0,
            "mwh_para_kwh": lambda v: v * 1000.0}

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS parceiros (
  id TEXT PRIMARY KEY, nome TEXT NOT NULL, repasse REAL NOT NULL, criado_em TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS parceiro_clientes (
  parceiro_id TEXT NOT NULL, cliente_id TEXT NOT NULL, desde TEXT NOT NULL, usinas INTEGER NOT NULL,
  PRIMARY KEY (parceiro_id, cliente_id));
"""


def _preparar(plat: Plataforma):
    with closing(plat._con()) as con:
        con.executescript(_ESQUEMA)


def criar_parceiro(plat: Plataforma, parceiro_id: str, nome: str, repasse: float) -> None:
    if not 0 <= repasse <= 0.5:
        raise ValueError("repasse deve ficar entre 0 e 50%")
    _preparar(plat)
    with closing(plat._con()) as con, con:
        con.execute("INSERT INTO parceiros VALUES (?,?,?,?)", (parceiro_id, nome, repasse, _agora()))


def indicar_cliente(plat: Plataforma, parceiro_id: str, cliente_id: str, usinas: int, desde: str | None = None) -> None:
    _preparar(plat)
    with closing(plat._con()) as con, con:
        con.execute("INSERT OR REPLACE INTO parceiro_clientes VALUES (?,?,?,?)",
                    (parceiro_id, cliente_id, desde or _agora()[:10], usinas))
    plat._registrar(cliente_id, "sistema", "indicado_por_parceiro", {"parceiro": parceiro_id, "usinas": usinas})


def medir_uso(plat: Plataforma, mes: str) -> pd.DataFrame:
    """Uso faturável por cliente no mês (AAAA-MM), a partir das execuções registradas."""
    with closing(plat._con()) as con:
        rows = con.execute("SELECT cliente_id, tipo, COUNT(*) n FROM execucoes WHERE substr(criado_em,1,7)=? "
                           "GROUP BY cliente_id, tipo", (mes,)).fetchall()
    df = pd.DataFrame([dict(r) for r in rows], columns=["cliente_id", "tipo", "n"])
    df["valor"] = df.apply(lambda r: r["n"] * PRECO_POR_USO.get(r["tipo"], 0.0), axis=1) if len(df) else []
    return df


def relatorio_repasse(plat: Plataforma, parceiro_id: str, mes: str) -> dict:
    """Faturamento dos clientes indicados e o repasse devido ao parceiro no mês."""
    _preparar(plat)
    with closing(plat._con()) as con:
        p = con.execute("SELECT * FROM parceiros WHERE id=?", (parceiro_id,)).fetchone()
        cls = con.execute("SELECT cliente_id, usinas, desde FROM parceiro_clientes WHERE parceiro_id=?",
                          (parceiro_id,)).fetchall()
    if not p:
        raise ValueError("parceiro desconhecido")
    uso = medir_uso(plat, mes)
    linhas = []
    for c in cls:
        if c["desde"][:7] > mes:
            continue
        u = uso[uso["cliente_id"] == c["cliente_id"]]
        fat = c["usinas"] * ASSINATURA_MENSAL + float(u["valor"].sum())
        linhas.append({"cliente_id": c["cliente_id"], "usinas": c["usinas"], "assinatura": c["usinas"] * ASSINATURA_MENSAL,
                       "uso": float(u["valor"].sum()), "faturamento": fat, "repasse": fat * p["repasse"]})
    tab = pd.DataFrame(linhas, columns=["cliente_id", "usinas", "assinatura", "uso", "faturamento", "repasse"])
    return {"parceiro": p["nome"], "mes": mes, "percentual": p["repasse"], "tabela": tab,
            "faturamento": float(tab["faturamento"].sum()), "repasse": float(tab["repasse"].sum())}


def exportar_plano_erp(plano: dict[str, float], unidade_id: str, semana: str, mapeamento: Mapeamento | str,
                       caminho: str | Path | None = None) -> pd.DataFrame:
    """Escreve o plano no formato de colunas do ERP (o mapeamento de 'producao' ao contrário).

    plano: {"acucar_t":…, "anidro_m3":…, "hidratado_m3":…} (o resultado do otimizador).
    """
    mp = carregar_mapeamento(mapeamento) if isinstance(mapeamento, str) else mapeamento
    regra = mp.regras.get("producao")
    if regra is None:
        raise ValueError(f"o mapeamento {mp.nome} não tem a entidade 'producao'")
    linha = {}
    for campo, coluna in regra.campos.items():
        if campo == "unidade_id":
            linha[coluna] = unidade_id
        elif campo == "semana":
            linha[coluna] = semana
        elif campo in plano:
            v = float(plano[campo])
            conv = regra.conversoes.get(campo)
            if conv in INVERSAS:
                v = CONV_INV[INVERSAS[conv]](v)
            linha[coluna] = round(v, 3)
    linha["ORIGEM"] = "Safrix"
    df = pd.DataFrame([linha])
    if caminho:
        df.to_csv(caminho, sep=";", index=False, decimal=",")
    return df
