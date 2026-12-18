"""Benchmark entre usinas: o efeito de rede do Safrix.

Cada usina que consente contribui com indicadores da safra (ATR, mix,
ganho medido no piloto, nota de eficiência, qualidade dos dados...). Em
troca, vê onde está em relação às outras, sem saber quem são.

Regras de proteção (vêm antes do valor comercial):
- Só entra quem deu consentimento, registrado e revogável a qualquer momento.
- O contribuinte é guardado por um código (HMAC), não pelo nome; ao revogar,
  as contribuições daquele código são apagadas.
- Nenhum número sai de um grupo com menos de K_MIN usinas distintas
  (padrão 5). Filtros (estado, porte) que deixem o grupo pequeno são recusados.
- Só saem medianas e quartis, nunca valores individuais.

Por que isso é difícil de copiar: o valor cresce com o número de usinas, de
clientes de QUALQUER ERP (Senior, TOTVS, SAP). Um fornecedor de ERP só vê os
próprios clientes, e uma parte neutra com consentimento explícito é o que
permite juntar todos.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from contextlib import closing

import numpy as np

from safrix_plataforma import AcessoNegado, Plataforma, Sessao, _agora

K_MIN = 5
INDICADORES = {
    "atr_kg_t": "ATR médio (kg/t)",
    "mix_acucar": "Fração do ATR em açúcar",
    "ganho_piloto_pct": "Ganho medido no piloto sombra (% da receita)",
    "neea": "Nota de eficiência no RenovaBio (g CO2e/MJ)",
    "qualidade_dados": "Qualidade dos dados (0 a 1)",
    "cbio_por_m3": "CBIOs por m³ de etanol",
    "biometano_nm3_por_t": "Biometano por tonelada de cana (Nm³/t)",
}

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS bench_segredo (id INTEGER PRIMARY KEY CHECK (id = 1), segredo TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bench_consentimento (
  cliente_id TEXT NOT NULL, usina TEXT NOT NULL, ativo INTEGER NOT NULL, por TEXT NOT NULL, em TEXT NOT NULL,
  PRIMARY KEY (cliente_id, usina));
CREATE TABLE IF NOT EXISTS bench_dados (
  contribuinte TEXT NOT NULL, safra TEXT NOT NULL, indicador TEXT NOT NULL, valor REAL NOT NULL,
  uf TEXT, porte TEXT, PRIMARY KEY (contribuinte, safra, indicador));
"""


def _preparar(plat: Plataforma) -> bytes:
    with closing(plat._con()) as con, con:
        con.executescript(_ESQUEMA)
        r = con.execute("SELECT segredo FROM bench_segredo WHERE id=1").fetchone()
        if not r:
            seg = secrets.token_hex(32)
            con.execute("INSERT INTO bench_segredo VALUES (1, ?)", (seg,))
            return bytes.fromhex(seg)
        return bytes.fromhex(r["segredo"])


def _codigo(seg: bytes, cliente_id: str, usina: str) -> str:
    return hmac.new(seg, f"{cliente_id}|{usina}".encode(), hashlib.sha256).hexdigest()[:24]


def porte(cana_t_safra: float) -> str:
    return "pequena" if cana_t_safra < 1.5e6 else ("media" if cana_t_safra < 4e6 else "grande")


def consentir(s: Sessao, usina: str, ativo: bool = True) -> None:
    """Liga ou revoga o consentimento. Revogar apaga as contribuições."""
    s._exigir("lgpd")  # decisão do administrador do cliente
    seg = _preparar(s.plataforma)
    with closing(s.plataforma._con()) as con, con:
        con.execute("INSERT OR REPLACE INTO bench_consentimento VALUES (?,?,?,?,?)",
                    (s.cliente_id, usina, int(ativo), s.email, _agora()))
        apagados = 0
        if not ativo:
            apagados = con.execute("DELETE FROM bench_dados WHERE contribuinte=?",
                                   (_codigo(seg, s.cliente_id, usina),)).rowcount
    s.plataforma._registrar(s.cliente_id, s.email, "benchmark_consentimento",
                            {"usina": usina, "ativo": ativo, "contribuicoes_apagadas": apagados})


def _consentiu(s: Sessao, usina: str) -> bool:
    _preparar(s.plataforma)
    with closing(s.plataforma._con()) as con:
        r = con.execute("SELECT ativo FROM bench_consentimento WHERE cliente_id=? AND usina=?",
                        (s.cliente_id, usina)).fetchone()
    return bool(r and r["ativo"])


def contribuir(s: Sessao, usina: str, safra: str, indicadores: dict[str, float], uf: str, porte_usina: str) -> int:
    s._exigir("executar")
    if not _consentiu(s, usina):
        raise AcessoNegado("usina sem consentimento ativo para o benchmark")
    seg = _preparar(s.plataforma)
    cod = _codigo(seg, s.cliente_id, usina)
    n = 0
    with closing(s.plataforma._con()) as con, con:
        for k, v in indicadores.items():
            if k not in INDICADORES or v is None:
                continue
            con.execute("INSERT OR REPLACE INTO bench_dados VALUES (?,?,?,?,?,?)",
                        (cod, safra, k, float(v), uf.upper(), porte_usina))
            n += 1
    s.plataforma._registrar(s.cliente_id, s.email, "benchmark_contribuicao",
                            {"usina": usina, "safra": safra, "indicadores": sorted(indicadores)})
    return n


def comparar(s: Sessao, usina: str, safra: str, meus: dict[str, float], uf: str | None = None,
             porte_usina: str | None = None, k_min: int = K_MIN) -> dict[str, dict]:
    """Posição da usina em cada indicador. Só quem contribui pode comparar."""
    s._exigir("ler")
    if not _consentiu(s, usina):
        raise AcessoNegado("só usinas que contribuem podem ver o benchmark")
    _preparar(s.plataforma)
    filtro, args = "safra=?", [safra]
    if uf:
        filtro += " AND uf=?"; args.append(uf.upper())
    if porte_usina:
        filtro += " AND porte=?"; args.append(porte_usina)
    saida = {}
    with closing(s.plataforma._con()) as con:
        for k, v in meus.items():
            if k not in INDICADORES:
                continue
            rows = con.execute(f"SELECT valor FROM bench_dados WHERE {filtro} AND indicador=?", (*args, k)).fetchall()
            vals = np.array([r["valor"] for r in rows])
            if len(vals) < k_min:
                saida[k] = {"disponivel": False, "motivo": f"grupo com menos de {k_min} usinas"}
                continue
            saida[k] = {"disponivel": True, "nome": INDICADORES[k], "usinas": int(len(vals)),
                        "p25": float(np.percentile(vals, 25)), "mediana": float(np.median(vals)),
                        "p75": float(np.percentile(vals, 75)),
                        "seu_valor": float(v), "percentil": float(100 * (vals < v).mean())}
    s.plataforma._registrar(s.cliente_id, s.email, "benchmark_consulta",
                            {"usina": usina, "safra": safra, "filtros": {"uf": uf, "porte": porte_usina}})
    return saida
