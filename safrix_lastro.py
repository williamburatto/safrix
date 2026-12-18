"""Lastro em bioenergia para CPR: a metodologia em código.

Implementa o documento "Metodologia de lastro em bioenergia para CPR":

1. `simular_lastro`: centenas de safras simuladas (cana, ATR e preços),
   cada uma passada pelo otimizador de mix com as regras do estado.
   Resultado: quantidade e preço pessimistas (P10) e esperados (P50) por ativo.
2. `calcular_lastro`: L = soma de (Q_P10 - comprometido) x P_P10 x (1 - desconto).
3. `limite_credito`: L x fator de histórico x fator de nota.
4. `testes_de_estresse`: quatro choques; o limite precisa continuar coberto
   com folga de 10% no pior deles.
5. Registro único do lastro na plataforma: cada lote tem estado
   (previsto -> gerado -> comprometido -> entregue) e um lote comprometido
   não pode ser comprometido de novo (vedação à dupla contagem).
6. Calibração: previsão x realizado por safra, que alimenta o fator de
   histórico. Esse histórico só existe para quem mediu desde o início:
   é o ativo mais difícil de copiar.

Os descontos e fatores são pontos de partida, a calibrar com dados reais.
"""
from __future__ import annotations

import copy
from contextlib import closing
from dataclasses import dataclass

import numpy as np

from safrix_otimizador import ROTAS_UPGRADE, cbio_por_m3, otimizar_mix
from safrix_parametros import FATORES, Custos, Precos, Usina
from safrix_plataforma import Sessao, _agora
from safrix_regulatorio import carregar_regras

DESCONTOS = {  # desconto de segurança inicial por ativo
    "etanol_m3": 0.225, "acucar_t": 0.225, "cbio": 0.45,
    "biometano_nm3": 0.325, "cgob": 0.60, "energia_mwh": 0.25,
}
VOL_SAFRA = {"acucar_t": 0.15, "anidro_m3": 0.15, "hidratado_m3": 0.15, "energia_mwh": 0.30,
             "cbio": 0.35, "cgob": 0.45, "diesel_l": 0.08, "biometano_injecao": 0.15,
             "biometano_distribuidora": 0.15, "biometano_gnc": 0.15, "biometano_rede_local": 0.15}
ESTADOS = ["previsto", "gerado", "comprometido", "entregue"]


class DuplaContagem(ValueError):
    pass


# ---------------------------------------------------------------------------
# 1. Simulação
# ---------------------------------------------------------------------------
@dataclass
class Simulacao:
    semanas: int
    quantidades: dict[str, np.ndarray]     # por ativo, uma por cenário (safra inteira)
    precos: dict[str, np.ndarray]          # R$ por unidade do ativo, por cenário

    def q(self, ativo: str, pct: float) -> float:
        return float(np.percentile(self.quantidades[ativo], pct))

    def p(self, ativo: str, pct: float) -> float:
        return float(np.percentile(self.precos[ativo], pct))

    def resumo(self) -> dict:
        return {a: {"q_p10": self.q(a, 10), "q_p50": self.q(a, 50), "p_p10": self.p(a, 10), "p_p50": self.p(a, 50)}
                for a in self.quantidades}


def _precos_cenario(base: Precos, rng) -> Precos:
    d = base.dict()
    z_comum = rng.standard_normal()
    for k, s in VOL_SAFRA.items():
        z = rng.standard_normal()
        if k in ("anidro_m3", "hidratado_m3"):
            z = 0.8 * z_comum + 0.6 * z
        elif k == "acucar_t":
            z = 0.4 * z_comum + np.sqrt(0.84) * z
        d[k] = d[k] * float(np.exp(s * z - 0.5 * s * s))
    return Precos(**d)


def simular_lastro(usina: Usina, precos: Precos, custos: Custos | None = None, regras=None,
                   semanas: int = 34, n: int = 300, vol_cana: float = 0.10, vol_atr: float = 0.05,
                   seed: int = 21) -> Simulacao:
    """Safras simuladas: choque de cana, de ATR e de preços, otimizadas semana típica x semanas."""
    custos = custos or Custos()
    if regras is None:
        regras, _ = carregar_regras()
    rng = np.random.default_rng(seed)
    q = {a: [] for a in DESCONTOS}
    p = {a: [] for a in DESCONTOS}
    cb_an = cbio_por_m3(FATORES["mj_por_litro_anidro"], usina.neea_anidro, usina.fracao_elegivel)
    cb_hi = cbio_por_m3(FATORES["mj_por_litro_hidratado"], usina.neea_hidratado, usina.fracao_elegivel)
    for _ in range(n):
        u = copy.deepcopy(usina)
        u.cana_t = usina.cana_t * float(np.exp(vol_cana * rng.standard_normal() - 0.5 * vol_cana ** 2))
        u.atr_kg_t = usina.atr_kg_t * float(np.exp(vol_atr * rng.standard_normal() - 0.5 * vol_atr ** 2))
        pc = _precos_cenario(precos, rng)
        r = otimizar_mix(u, pc, custos, regras)
        if r.status != "otimo":
            continue
        x = r.quantidades
        etanol = x["anidro_m3"] + x["hidratado_m3"]
        bio = sum(x[k] for k in ROTAS_UPGRADE if k != "frota_neea")
        q["etanol_m3"].append(etanol * semanas)
        q["acucar_t"].append(x["acucar_t"] * semanas)
        q["cbio"].append((x["anidro_m3"] * cb_an + x["hidratado_m3"] * cb_hi) * semanas)
        q["biometano_nm3"].append(bio * semanas)
        q["cgob"].append(x["frota_cgob"] / FATORES["nm3_por_cgob"] * semanas
                         + sum(x[k] for k in ("injecao_transporte", "distribuidora", "gnc_caminhao", "rede_local"))
                         / FATORES["nm3_por_cgob"] * semanas)
        mwh = x["eletricidade"] * FATORES["kwh_por_nm3_ch4"] * u.eficiencia_motor / 1000.0
        q["energia_mwh"].append(mwh * semanas)
        p["etanol_m3"].append((x["anidro_m3"] * pc.anidro_m3 + x["hidratado_m3"] * pc.hidratado_m3) / etanol if etanol else pc.hidratado_m3)
        p["acucar_t"].append(pc.acucar_t)
        p["cbio"].append(pc.cbio)
        vend = {k: x[k] for k in ("injecao_transporte", "distribuidora", "gnc_caminhao", "rede_local")}
        precos_rota = {"injecao_transporte": pc.biometano_injecao, "distribuidora": pc.biometano_distribuidora,
                       "gnc_caminhao": pc.biometano_gnc, "rede_local": pc.biometano_rede_local}
        tot = sum(vend.values())
        p["biometano_nm3"].append(sum(vend[k] * precos_rota[k] for k in vend) / tot if tot else pc.biometano_injecao)
        p["cgob"].append(pc.cgob)
        p["energia_mwh"].append(pc.energia_mwh)
    return Simulacao(semanas, {a: np.array(v) for a, v in q.items()}, {a: np.array(v) for a, v in p.items()})


# ---------------------------------------------------------------------------
# 2-4. Lastro, limite e estresse
# ---------------------------------------------------------------------------
@dataclass
class Lastro:
    por_ativo: dict[str, dict]
    total: float          # P10 do valor de lastro da carteira de ativos
    total_p50: float      # mediana, só como referência
    cenario_p10: int

    def participacao(self) -> dict[str, float]:
        return {a: (d["lastro"] / self.total if self.total else 0.0) for a, d in self.por_ativo.items()}


def calcular_lastro(sim: Simulacao, comprometido: dict[str, float] | None = None,
                    descontos: dict[str, float] | None = None, incluir_cgob: bool = False,
                    choques: dict | None = None, percentil: float = 10) -> Lastro:
    """Lastro = P10, entre as safras simuladas, de soma de (Q - comprometido) x P x (1 - desconto).

    Tomar o P10 do total, e não de cada ativo, respeita a troca entre açúcar
    e etanol: na safra em que o etanol cai, a usina faz mais açúcar.
    choques: ativo -> {"fq": fator de quantidade, "fp": fator de preço, "p_max": teto de preço}.
    """
    comprometido = comprometido or {}
    descontos = {**DESCONTOS, **(descontos or {})}
    choques = choques or {}
    ativos = [a for a in DESCONTOS if incluir_cgob or a != "cgob"]
    n = len(sim.quantidades["etanol_m3"])
    vals = {}
    for a in ativos:
        ch = choques.get(a, {})
        q = sim.quantidades[a] * ch.get("fq", 1.0)
        pr = sim.precos[a] * ch.get("fp", 1.0)
        if "p_max" in ch:
            pr = np.minimum(pr, ch["p_max"])
        vals[a] = (np.maximum(q - comprometido.get(a, 0.0), 0.0), pr,
                   np.maximum(q - comprometido.get(a, 0.0), 0.0) * pr * (1 - descontos[a]))
    total = sum(v[2] for v in vals.values()) if vals else np.zeros(n)
    alvo = np.percentile(total, percentil)
    i = int(np.argmin(np.abs(total - alvo)))
    por = {a: {"q": float(vals[a][0][i]), "preco": float(vals[a][1][i]), "comprometido": comprometido.get(a, 0.0),
               "desconto": descontos[a], "lastro": float(vals[a][2][i])} for a in ativos}
    soma = sum(d["lastro"] for d in por.values())
    return Lastro(por, float(soma), float(np.percentile(total, 50)), i)


def fator_historico(safras: list[dict]) -> float:
    """safras: [{"erro": 0.06, "abaixo_p10": False, "inadimplencia": False}, ...], mais recente por último."""
    if any(s.get("inadimplencia") for s in safras):
        return 0.0
    degraus = [0.50, 0.60, 0.70, 0.80]
    nivel = 0
    for s in safras:
        if s.get("abaixo_p10"):
            nivel = max(nivel - 1, 0)
        elif s.get("erro", 1.0) <= 0.10:
            nivel = min(nivel + 1, 3)
    return degraus[nivel]


def nota_risco(qualidade_dados: float, lastro: Lastro, neea: float, regras_em_dia: bool) -> float:
    """0 a 100: qualidade dos dados (40), distância entre P50 e P10 do lastro (30), eficiência (20), regras (10)."""
    disp = (lastro.total_p50 - lastro.total) / lastro.total_p50 if lastro.total_p50 else 1.0
    pts = 40 * min(max(qualidade_dados, 0), 1)
    pts += 30 * max(0.0, 1 - disp / 0.30)
    pts += 20 * min(max((neea - 40) / 40, 0), 1)
    pts += 10 if regras_em_dia else 0
    return round(pts, 1)


def limite_credito(lastro: Lastro, f_hist: float, nota: float) -> dict:
    f_nota = 0.8 + 0.2 * min(max(nota, 0), 100) / 100
    if nota < 50:
        return {"limite": 0.0, "f_hist": f_hist, "f_nota": f_nota, "motivo": "nota de risco abaixo de 50"}
    return {"limite": lastro.total * f_hist * f_nota, "f_hist": f_hist, "f_nota": f_nota, "motivo": ""}


PRECO_MINIMO_CBIO_24M = 19.60  # R$, mínima de 2026 (NovaCana); atualizar a cada operação


def choques_padrao(preco_minimo_cbio: float = PRECO_MINIMO_CBIO_24M) -> dict:
    """Os quatro choques da metodologia, aplicados a todas as safras simuladas."""
    return {
        "preco_cbio_minimo_24m": {"cbio": {"p_max": preco_minimo_cbio}},
        "demanda_cbio_menos_15": {"cbio": {"fp": 0.85}},
        "safra_menos_15": {a: {"fq": 0.85} for a in DESCONTOS},
        "etanol_menos_20": {"etanol_m3": {"fp": 0.80}},
    }


def testes_de_estresse(sim: Simulacao, limite: float, comprometido: dict | None = None,
                       folga: float = 0.10) -> dict:
    res = {}
    for nome, ch in choques_padrao().items():
        L = calcular_lastro(sim, comprometido, choques=ch).total
        res[nome] = {"lastro": L, "cobre": L >= limite * (1 + folga)}
    pior = min(res, key=lambda k: res[k]["lastro"])
    return {"choques": res, "pior": pior, "aprovado": all(v["cobre"] for v in res.values())}


# ---------------------------------------------------------------------------
# 5-6. Registro único e calibração (na plataforma)
# ---------------------------------------------------------------------------
_ESQUEMA = """
CREATE TABLE IF NOT EXISTS lastro_lotes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id TEXT NOT NULL, usina TEXT NOT NULL,
  ativo TEXT NOT NULL, safra TEXT NOT NULL, quantidade REAL NOT NULL, estado TEXT NOT NULL,
  registro_cpr TEXT, criado_em TEXT NOT NULL, atualizado_em TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS lastro_cpr_unica ON lastro_lotes(cliente_id, registro_cpr, ativo)
  WHERE registro_cpr IS NOT NULL;
CREATE TABLE IF NOT EXISTS calibracao (
  cliente_id TEXT NOT NULL, usina TEXT NOT NULL, safra TEXT NOT NULL, ativo TEXT NOT NULL,
  p10 REAL NOT NULL, p50 REAL NOT NULL, realizado REAL, registrado_em TEXT NOT NULL,
  PRIMARY KEY (cliente_id, usina, safra, ativo));
"""


def _tabelas(s: Sessao):
    with closing(s.plataforma._con()) as con:
        con.executescript(_ESQUEMA)


@dataclass
class Saldo:
    previsto: float = 0.0
    gerado: float = 0.0
    comprometido: float = 0.0
    entregue: float = 0.0

    @property
    def livre(self) -> float:
        base = max(self.previsto, self.gerado)
        return base - self.comprometido - self.entregue


class RegistroLastro:
    """Registro único dos lotes de lastro de um cliente."""

    def __init__(self, sessao: Sessao):
        self.s = sessao
        _tabelas(sessao)

    def _exec(self, sql, args=()):
        with closing(self.s.plataforma._con()) as con, con:
            return con.execute(sql, args)

    def saldo(self, usina: str, ativo: str, safra: str) -> Saldo:
        self.s._exigir("ler")
        with closing(self.s.plataforma._con()) as con:
            rows = con.execute("SELECT estado, SUM(quantidade) q FROM lastro_lotes WHERE cliente_id=? AND usina=? "
                               "AND ativo=? AND safra=? GROUP BY estado",
                               (self.s.cliente_id, usina, ativo, safra)).fetchall()
        sd = Saldo()
        for r in rows:
            setattr(sd, r["estado"], float(r["q"]))
        return sd

    def prever(self, usina: str, ativo: str, safra: str, quantidade_p10: float) -> int:
        """Grava (ou substitui) a previsão P10 da safra."""
        self.s._exigir("executar")
        self._exec("DELETE FROM lastro_lotes WHERE cliente_id=? AND usina=? AND ativo=? AND safra=? AND estado='previsto'",
                   (self.s.cliente_id, usina, ativo, safra))
        cur = self._exec("INSERT INTO lastro_lotes (cliente_id, usina, ativo, safra, quantidade, estado, criado_em, atualizado_em) "
                         "VALUES (?,?,?,?,?,'previsto',?,?)",
                         (self.s.cliente_id, usina, ativo, safra, quantidade_p10, _agora(), _agora()))
        self.s.plataforma._registrar(self.s.cliente_id, self.s.email, "lastro_previsto",
                                     {"usina": usina, "ativo": ativo, "safra": safra, "q_p10": quantidade_p10})
        return cur.lastrowid

    def gerar(self, usina: str, ativo: str, safra: str, quantidade: float, origem: str) -> int:
        """Produção medida (ERP) ou crédito emitido (B3)."""
        self.s._exigir("executar")
        cur = self._exec("INSERT INTO lastro_lotes (cliente_id, usina, ativo, safra, quantidade, estado, registro_cpr, criado_em, atualizado_em) "
                         "VALUES (?,?,?,?,?,'gerado',NULL,?,?)",
                         (self.s.cliente_id, usina, ativo, safra, quantidade, _agora(), _agora()))
        self.s.plataforma._registrar(self.s.cliente_id, self.s.email, "lastro_gerado",
                                     {"usina": usina, "ativo": ativo, "safra": safra, "q": quantidade, "origem": origem})
        return cur.lastrowid

    def comprometer(self, usina: str, ativo: str, safra: str, quantidade: float, registro_cpr: str) -> int:
        """Vincula lastro a uma CPR registrada. Recusa se faltar saldo livre ou se o registro já foi usado."""
        self.s._exigir("executar")
        sd = self.saldo(usina, ativo, safra)
        if quantidade > sd.livre + 1e-9:
            self.s.plataforma._registrar(self.s.cliente_id, self.s.email, "lastro_recusado",
                                         {"motivo": "saldo insuficiente", "pedido": quantidade, "livre": sd.livre,
                                          "cpr": registro_cpr})
            raise DuplaContagem(f"saldo livre {sd.livre:,.0f} menor que o pedido {quantidade:,.0f}")
        try:
            cur = self._exec("INSERT INTO lastro_lotes (cliente_id, usina, ativo, safra, quantidade, estado, registro_cpr, criado_em, atualizado_em) "
                             "VALUES (?,?,?,?,?,'comprometido',?,?,?)",
                             (self.s.cliente_id, usina, ativo, safra, quantidade, registro_cpr, _agora(), _agora()))
        except Exception as e:  # índice único: o mesmo registro de CPR duas vezes
            raise DuplaContagem(f"registro de CPR {registro_cpr} já usado para {ativo}") from e
        self.s.plataforma._registrar(self.s.cliente_id, self.s.email, "lastro_comprometido",
                                     {"usina": usina, "ativo": ativo, "safra": safra, "q": quantidade, "cpr": registro_cpr})
        return cur.lastrowid

    def liquidar(self, registro_cpr: str, ativo: str) -> None:
        """CPR liquidada: o lote passa de comprometido a entregue (só para a frente)."""
        self.s._exigir("executar")
        cur = self._exec("UPDATE lastro_lotes SET estado='entregue', atualizado_em=? WHERE cliente_id=? AND "
                         "registro_cpr=? AND ativo=? AND estado='comprometido'",
                         (_agora(), self.s.cliente_id, registro_cpr, ativo))
        if cur.rowcount == 0:
            raise ValueError("nenhum lote comprometido com esse registro")
        self.s.plataforma._registrar(self.s.cliente_id, self.s.email, "lastro_entregue", {"cpr": registro_cpr, "ativo": ativo})

    # ---------------- calibração ----------------
    def registrar_previsao(self, usina: str, safra: str, ativo: str, p10: float, p50: float) -> None:
        self.s._exigir("executar")
        self._exec("INSERT OR REPLACE INTO calibracao (cliente_id, usina, safra, ativo, p10, p50, realizado, registrado_em) "
                   "VALUES (?,?,?,?,?,?,(SELECT realizado FROM calibracao WHERE cliente_id=? AND usina=? AND safra=? AND ativo=?),?)",
                   (self.s.cliente_id, usina, safra, ativo, p10, p50, self.s.cliente_id, usina, safra, ativo, _agora()))
        self.s.plataforma._registrar(self.s.cliente_id, self.s.email, "previsao_registrada",
                                     {"usina": usina, "safra": safra, "ativo": ativo, "p10": p10, "p50": p50})

    def registrar_realizado(self, usina: str, safra: str, ativo: str, realizado: float) -> None:
        self.s._exigir("executar")
        cur = self._exec("UPDATE calibracao SET realizado=? WHERE cliente_id=? AND usina=? AND safra=? AND ativo=?",
                         (realizado, self.s.cliente_id, usina, safra, ativo))
        if cur.rowcount == 0:
            raise ValueError("não há previsão registrada antes da safra: o realizado não conta para o histórico")
        self.s.plataforma._registrar(self.s.cliente_id, self.s.email, "realizado_registrado",
                                     {"usina": usina, "safra": safra, "ativo": ativo, "realizado": realizado})

    def historico(self, usina: str, ativo: str = "etanol_m3") -> list[dict]:
        self.s._exigir("ler")
        with closing(self.s.plataforma._con()) as con:
            rows = con.execute("SELECT safra, p10, p50, realizado FROM calibracao WHERE cliente_id=? AND usina=? AND ativo=? "
                               "AND realizado IS NOT NULL ORDER BY safra", (self.s.cliente_id, usina, ativo)).fetchall()
        return [{"safra": r["safra"], "p10": r["p10"], "p50": r["p50"], "realizado": r["realizado"],
                 "erro": abs(r["realizado"] / r["p50"] - 1) if r["p50"] else 1.0,
                 "abaixo_p10": r["realizado"] < 0.9 * r["p10"]} for r in rows]


def dossie_lastro(sessao: Sessao, usina_nome: str, safra: str, usina: Usina, precos: Precos,
                  qualidade_dados: float, regras_em_dia: bool = True, n: int = 300) -> dict:
    """Tudo junto, para o financiador: simulação, lastro, limite, estresse e histórico."""
    reg = RegistroLastro(sessao)
    sim = simular_lastro(usina, precos, n=n)
    compr = {a: reg.saldo(usina_nome, a, safra).comprometido for a in DESCONTOS}
    L = calcular_lastro(sim, compr)
    hist = reg.historico(usina_nome)
    nota = nota_risco(qualidade_dados, L, usina.neea_hidratado, regras_em_dia)
    lim = limite_credito(L, fator_historico(hist), nota)
    est = testes_de_estresse(sim, lim["limite"], compr)
    for a in ("etanol_m3", "acucar_t", "cbio"):
        reg.registrar_previsao(usina_nome, safra, a, sim.q(a, 10), sim.q(a, 50))
        reg.prever(usina_nome, a, safra, sim.q(a, 10))
    resumo = {"usina": usina_nome, "safra": safra, "lastro": L.total, "lastro_por_ativo": L.por_ativo,
              "participacao": L.participacao(), "nota_risco": nota, "limite": lim, "estresse": est,
              "historico": hist}
    sessao.registrar_execucao("dossie_lastro", None, {"usina": usina_nome, "safra": safra, "lastro": L.total,
                                                      "limite": lim["limite"], "nota": nota, "aprovado": est["aprovado"]})
    return resumo
