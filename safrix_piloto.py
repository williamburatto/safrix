"""Piloto sombra: o Safrix decide ao lado da usina, sem mexer na operação,
e mede quanto a usina teria ganho seguindo o plano.

Método (resumo; o protocolo completo está em protocolo_piloto.md)
-------------------------------------------------------------------
1. Os dados vêm do ERP e da GAtec pelo Modelo de Dados da Usina (MDU):
   moagem, produção real, preços realizados e contratos.
2. Em cada semana, o Safrix decide com os preços que a usina conhecia
   no momento da decisão (por padrão, os da semana anterior). Não usa o
   preço que ainda não tinha acontecido.
3. As duas decisões, a real e a do Safrix, são avaliadas com os mesmos
   preços realizados da semana, com o valor do CBIO incluído.
4. Para comparar o comparável, o Safrix recebe o mesmo ATR que a usina
   de fato transformou (ATR implícito na produção real), as mesmas
   capacidades e o açúcar já contratado como piso.
5. O ganho medido é a diferença semana a semana, com intervalo de
   confiança por reamostragem (bootstrap). O "teto" com preços
   perfeitos é mostrado à parte, só como referência.

Escopo da versão 1: mix açúcar / anidro / hidratado (o ganho que o ERP
já mede bem). Biogás e biometano entram quando houver medição semanal
por rota.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from safrix_conectores import ResultadoExtracao
from safrix_otimizador import otimizar_mix, valores_unitarios
from safrix_parametros import FATORES, Custos, Precos, Usina
from safrix_regulatorio import carregar_regras

PRODUTOS_MIX = ["acucar_t", "anidro_m3", "hidratado_m3"]


@dataclass
class SemanaPiloto:
    semana: str
    usina: Usina
    precos_realizados: Precos
    producao_real: dict[str, float]
    atr_moagem_t: float
    avisos: list[str] = field(default_factory=list)


def _precos_da_semana(base: Precos, linhas: list[dict]) -> Precos:
    d = base.dict()
    for r in linhas:
        if r["produto"] in d and r.get("preco") is not None:
            d[r["produto"]] = float(r["preco"])
    return Precos(**d)


def _atr_da_producao(q: dict[str, float]) -> float:
    """t de ATR que a produção real consumiu (fatores Consecana)."""
    return (q.get("acucar_t", 0.0) * FATORES["atr_por_kg_acucar"]
            + q.get("anidro_m3", 0.0) * FATORES["atr_por_litro_anidro"]
            + q.get("hidratado_m3", 0.0) * FATORES["atr_por_litro_hidratado"])


def _acucar_contratado(contratos: list[dict], semana: str) -> float:
    """Piso semanal de açúcar: volume do contrato dividido pelas semanas de vigência."""
    total = 0.0
    for c in contratos:
        if c.get("produto") != "acucar_t":
            continue
        ini, fim = c["inicio"], c["fim"]
        if ini <= semana <= fim:
            n = max(1, len(pd.period_range(_inicio_semana(ini), _inicio_semana(fim), freq="W-MON")))
            total += float(c["volume"]) / n
    return total


def _inicio_semana(s: str) -> pd.Timestamp:
    a, w = s.split("-W")
    return pd.Timestamp.fromisocalendar(int(a), int(w), 1)


def montar_semanas(ext: ResultadoExtracao, unidade_id: str, usina_base: Usina | None = None,
                   precos_base: Precos | None = None) -> list[SemanaPiloto]:
    """Junta moagem, produção, preços e contratos do MDU semana a semana."""
    usina_base = copy.deepcopy(usina_base or Usina())
    precos_base = precos_base or Precos()
    un = [u for u in ext.dados.get("unidade", []) if u["unidade_id"] == unidade_id]
    if un:
        u = un[0]
        usina_base.nome, usina_base.uf = u["nome"], u["uf"]
        for k in ("cap_acucar_t", "cap_destilaria_m3", "cap_anidro_m3"):
            if u.get(k) is not None:
                setattr(usina_base, k, float(u[k]))
    # Escopo "mix": sem gás dos dois lados da comparação
    usina_base.cap_upgrading_nm3 = 0.0
    usina_base.cap_motores_mw = 0.0
    usina_base.frota_convertivel = 0.0

    moag = {r["semana"]: r for r in ext.dados.get("moagem", []) if r["unidade_id"] == unidade_id}
    prod = {r["semana"]: r for r in ext.dados.get("producao", []) if r["unidade_id"] == unidade_id}
    precos: dict[str, list[dict]] = {}
    for r in ext.dados.get("preco", []):
        precos.setdefault(r["semana"], []).append(r)
    contratos = ext.dados.get("contrato", [])

    semanas = []
    ultimo = precos_base
    for s in sorted(set(moag) & set(prod)):
        avisos = []
        if s not in precos:
            avisos.append("sem preço realizado na semana: usado o da semana anterior")
        p = _precos_da_semana(ultimo, precos.get(s, []))
        ultimo = p
        q = {k: float(prod[s].get(k) or 0.0) for k in PRODUTOS_MIX}
        atr_moagem = float(moag[s]["cana_t"]) * float(moag[s]["atr_kg_t"]) / 1000.0
        atr_prod = _atr_da_producao(q)
        if atr_moagem > 0 and abs(atr_prod / atr_moagem - 1) > 0.15:
            avisos.append(f"ATR da produção ({atr_prod:,.0f} t) difere {100 * (atr_prod / atr_moagem - 1):+.0f}% "
                          "do ATR da moagem: conferir apontamentos")
        us = copy.deepcopy(usina_base)
        # Mesmo ATR que a usina de fato transformou
        us.cana_t = float(moag[s]["cana_t"])
        us.atr_kg_t = 1000.0 * atr_prod / us.cana_t if us.cana_t > 0 else 0.0
        us.acucar_min_t = min(_acucar_contratado(contratos, s), us.cap_acucar_t)
        for k, cap in (("acucar_t", us.cap_acucar_t), ("anidro_m3", us.cap_anidro_m3)):
            if q[k] > cap * 1.001:
                avisos.append(f"{k} real acima da capacidade cadastrada: capacidade ajustada ao realizado")
                setattr(us, "cap_acucar_t" if k == "acucar_t" else "cap_anidro_m3", q[k])
        if q["anidro_m3"] + q["hidratado_m3"] > us.cap_destilaria_m3 * 1.001:
            avisos.append("etanol real acima da capacidade da destilaria: capacidade ajustada")
            us.cap_destilaria_m3 = q["anidro_m3"] + q["hidratado_m3"]
        if q["acucar_t"] < us.acucar_min_t:
            us.acucar_min_t = q["acucar_t"]
            avisos.append("açúcar real abaixo do contratado no período: piso ajustado ao realizado")
        semanas.append(SemanaPiloto(s, us, p, q, atr_moagem, avisos))
    return semanas


def _valor(q: dict[str, float], usina: Usina, precos: Precos, custos: Custos, regras) -> float:
    v = valores_unitarios(usina, precos, custos, regras)
    return sum(q.get(k, 0.0) * v[k] for k in PRODUTOS_MIX)


@dataclass
class ResultadoPiloto:
    tabela: pd.DataFrame
    ganho_total: float
    ganho_ic90: tuple[float, float]
    teto_total: float
    receita_real_total: float
    semanas_com_ganho: int
    avisos: list[str]

    @property
    def ganho_pct(self) -> float:
        return 100.0 * self.ganho_total / self.receita_real_total if self.receita_real_total else 0.0

    def resumo(self) -> dict:
        return {"semanas": len(self.tabela), "receita_real": self.receita_real_total,
                "ganho_medido": self.ganho_total, "ganho_pct": self.ganho_pct,
                "ic90": self.ganho_ic90, "teto_informacao_perfeita": self.teto_total,
                "semanas_com_ganho": self.semanas_com_ganho, "avisos": len(self.avisos)}


def avaliar_piloto(semanas: list[SemanaPiloto], custos: Custos | None = None, regras=None,
                   previsao: str = "semana_anterior", n_boot: int = 2000, seed: int = 11) -> ResultadoPiloto:
    """Compara, semana a semana, a decisão real com a do Safrix.

    previsao: "semana_anterior" (padrão honesto: decide com o último preço
    conhecido) ou "perfeita" (só para referência de teto).
    """
    custos = custos or Custos()
    if regras is None:
        regras, _ = carregar_regras()
    linhas, avisos = [], []
    for i, s in enumerate(semanas):
        p_dec = semanas[i - 1].precos_realizados if (previsao == "semana_anterior" and i > 0) else s.precos_realizados
        plano = otimizar_mix(s.usina, p_dec, custos, regras)
        plano_teto = otimizar_mix(s.usina, s.precos_realizados, custos, regras)
        if plano.status != "otimo" or plano_teto.status != "otimo":
            avisos.append(f"{s.semana}: otimização sem solução; semana fora da conta")
            continue
        r_real = _valor(s.producao_real, s.usina, s.precos_realizados, custos, regras)
        r_bp = _valor(plano.quantidades, s.usina, s.precos_realizados, custos, regras)
        r_teto = _valor(plano_teto.quantidades, s.usina, s.precos_realizados, custos, regras)
        mix_real = (s.producao_real["acucar_t"] * FATORES["atr_por_kg_acucar"]) / max(_atr_da_producao(s.producao_real), 1e-9)
        linhas.append({"semana": s.semana, "receita_real": r_real, "receita_safrix": r_bp,
                       "ganho": r_bp - r_real, "teto": r_teto - r_real,
                       "mix_acucar_real": mix_real, "mix_acucar_safrix": plano.mix_acucar,
                       **{f"{k}_real": s.producao_real[k] for k in PRODUTOS_MIX},
                       **{f"{k}_safrix": plano.quantidades[k] for k in PRODUTOS_MIX},
                       "avisos": "; ".join(s.avisos)})
        avisos += [f"{s.semana}: {a}" for a in s.avisos]
    df = pd.DataFrame(linhas)
    if df.empty:
        return ResultadoPiloto(df, 0.0, (0.0, 0.0), 0.0, 0.0, 0, avisos)
    g = df["ganho"].to_numpy()
    rng = np.random.default_rng(seed)
    somas = np.array([rng.choice(g, size=len(g), replace=True).sum() for _ in range(n_boot)])
    ic = (float(np.percentile(somas, 5)), float(np.percentile(somas, 95)))
    return ResultadoPiloto(df, float(g.sum()), ic, float(df["teto"].sum()),
                           float(df["receita_real"].sum()), int((g > 0).sum()), avisos)


# ---------------------------------------------------------------------------
# Dados de demonstração no formato das exportações (fictícios)
# ---------------------------------------------------------------------------
def gerar_exportacoes_demo(pasta, semanas: int = 30, seed: int = 5) -> None:
    """Escreve exportações fictícias no formato dos mapeamentos de exemplo
    (GAtec e ERP Senior), com números e datas no padrão brasileiro.

    A "usina" decide com uma regra de bolso comum: revê o mix a cada 4
    semanas olhando a relação de preços de 4 semanas antes.
    """
    from pathlib import Path
    from safrix_horizonte import precos_sazonais
    pasta = Path(pasta); pasta.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    base = Precos()
    precos = precos_sazonais(base, semanas=semanas, amplitude=0.10, seed=seed)
    us = Usina()
    inicio = pd.Timestamp("2027-04-05")  # segunda-feira, semana 2027-W14

    def br(x, casas=2):
        return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")

    pd.DataFrame([{"CODFIL": "U01", "NOMFIL": "Usina Piloto Demo", "SIGUFS": "SP",
                   "CAP_ACUCAR_T_SEM": br(us.cap_acucar_t, 0), "CAP_ETANOL_M3_SEM": br(us.cap_destilaria_m3, 0),
                   "CAP_ANIDRO_M3_SEM": br(us.cap_anidro_m3, 0), "CAP_BIOMETANO_NM3_SEM": "0", "CAP_MOTORES_MW": "0"}]
                 ).to_csv(pasta / "erp_unidades.csv", sep=";", index=False)

    moag, prod, fat = [], [], []
    mix_acucar = 0.48
    for w in range(semanas):
        if w % 4 == 0 and w >= 4:  # regra de bolso com atraso
            p = precos[w - 4]
            v_ac = p.acucar_t / FATORES["atr_por_kg_acucar"]
            v_et = p.hidratado_m3 / FATORES["atr_por_litro_hidratado"]
            mix_acucar = float(np.clip(0.48 + 0.9 * (v_ac / v_et - 1.0), 0.35, 0.62))
        cana_sem = us.cana_t * (1 + rng.normal(0, 0.05))
        atr = us.atr_kg_t * (1 + 0.08 * np.sin(np.pi * w / semanas)) + rng.normal(0, 2)
        atr_t = cana_sem * atr / 1000.0 * 0.995
        acucar = min(atr_t * mix_acucar / FATORES["atr_por_kg_acucar"], us.cap_acucar_t)
        atr_et = atr_t - acucar * FATORES["atr_por_kg_acucar"]
        anidro = min(0.45 * atr_et / FATORES["atr_por_litro_anidro"], us.cap_anidro_m3)
        hidr = min((atr_et - anidro * FATORES["atr_por_litro_anidro"]) / FATORES["atr_por_litro_hidratado"],
                   us.cap_destilaria_m3 - anidro)
        for d in range(7):
            dia = inicio + pd.Timedelta(days=7 * w + d)
            f = (1 + rng.normal(0, 0.03)) / 7
            moag.append({"COD_UNIDADE": "U01", "DATA_MOAGEM": dia.strftime("%d/%m/%Y"),
                         "PESO_LIQUIDO_KG": br(cana_sem * f * 1000, 0), "ATR_KG_T": br(atr + rng.normal(0, 1.5), 2)})
            prod.append({"CODFIL": "U01", "DATA_APONTAMENTO": dia.strftime("%d/%m/%Y"),
                         "ACUCAR_KG": br(acucar * 1000 / 7, 0), "ANIDRO_L": br(anidro * 1000 / 7, 0),
                         "HIDRATADO_L": br(hidr * 1000 / 7, 0), "ENERGIA_KWH": "0", "BIOMETANO_M3": "0"})
        p = precos[w]
        dia_nf = (inicio + pd.Timedelta(days=7 * w + 2)).strftime("%d/%m/%Y")
        for nome, val in (("ACUCAR VHP", p.acucar_t), ("ETANOL ANIDRO", p.anidro_m3),
                          ("ETANOL HIDRATADO", p.hidratado_m3), ("CBIO", p.cbio)):
            fat.append({"DATA_EMISSAO": dia_nf, "PRODUTO": nome, "PRECO_UNIT_SEM_IMPOSTOS": br(val, 2)})
    pd.DataFrame(moag).to_csv(pasta / "gatec_moagem_diaria.csv", sep=";", index=False)
    pd.DataFrame(prod).to_csv(pasta / "erp_producao_diaria.csv", sep=";", index=False)
    pd.DataFrame(fat).to_csv(pasta / "erp_faturamento.csv", sep=";", index=False)
    fim = (inicio + pd.Timedelta(days=7 * semanas - 1)).strftime("%d/%m/%Y")
    pd.DataFrame([{"NUMCTR": "CT-2027-001", "PRODUTO": "ACUCAR VHP", "VOLUME": br(3000 * semanas, 0),
                   "PRECO": br(base.acucar_t, 2), "DATA_INICIO": inicio.strftime("%d/%m/%Y"),
                   "DATA_FIM": fim, "CLIENTE": "Trading Exemplo Ltda."}]
                 ).to_csv(pasta / "erp_contratos.csv", sep=";", index=False)
    forn = []
    for k in range(12):
        cpf = "".join(str(rng.integers(0, 10)) for _ in range(11))
        forn.append({"COD_FORNECEDOR": f"F{k + 1:03d}", "NOME_FORNECEDOR": f"Fornecedor Fictício {k + 1}",
                     "CPF_CNPJ": f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}", "MUNICIPIO": "Sertãozinho",
                     "CANA_ENTREGUE_T": br(float(rng.uniform(5_000, 60_000)), 0)})
    pd.DataFrame(forn).to_csv(pasta / "gatec_fornecedores.csv", sep=";", index=False)
