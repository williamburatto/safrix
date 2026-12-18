"""Monitor de regras: triagem de textos normativos para revisão humana.

Lê textos de atos publicados (diário oficial, ANP, agências estaduais,
CREG e equivalentes de outros países), e para cada um:

1. classifica a relevância por temas (biometano, CBIO, gasoduto, etanol…);
2. extrai o que interessa: número do ato, órgão, data, estado, rota de
   venda tocada, palavras de mudança ("revoga", "altera", "fica permitido");
3. compara com a base de regras: é norma nova? mexe numa rota que o
   otimizador usa? a regra da base tem mais de 120 dias sem verificação?
4. gera alertas priorizados para um analista confirmar e só então alterar
   a base (`regras_regulatorias.json`).

Esta versão usa regras e expressões explícitas: é auditável e roda sem
custo. O ponto de encaixe para um modelo de linguagem é `Extrator`: a
interface é a mesma, e a decisão continua humana.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from safrix_regulatorio import Regra, carregar_regras

UFS = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR",
       "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"]
NOMES_UF = {"sao paulo": "SP", "parana": "PR", "pernambuco": "PE", "ceara": "CE", "minas gerais": "MG",
            "goias": "GO", "mato grosso do sul": "MS", "mato grosso": "MT", "santa catarina": "SC",
            "rio grande do sul": "RS", "rio de janeiro": "RJ", "bahia": "BA", "alagoas": "AL"}
ORGAOS = {"ANP": "BR", "ANEEL": "BR", "MME": "BR", "CNPE": "BR", "ARSESP": "SP", "AGEPAR": "PR",
          "ARPE": "PE", "ARCE": "CE", "AGR": "GO", "AGEMS": "MS", "CREG": "CO", "SEMA": None}
TEMAS = {
    "biometano": ["biometano", "biogas", "gas renovavel"],
    "cgob": ["cgob", "certificado de garantia de origem"],
    "cbio": ["cbio", "renovabio", "credito de descarbonizacao", "meta de descarbonizacao"],
    "etanol": ["etanol", "anidro", "hidratado", "mistura obrigatoria"],
    "gasoduto": ["gasoduto", "rede de distribuicao", "injecao", "transporte de gas"],
    "combustivel_do_futuro": ["combustivel do futuro", "probioqav", "saf", "querosene de aviacao sustentavel"],
    "energia": ["geracao distribuida", "tusd", "leilao de energia", "biomassa"],
}
ROTA_POR_TEMA = {"gasoduto": ["injecao_transporte", "rede_local"], "biometano": ["distribuidora", "gnc_caminhao"],
                 "cgob": ["cgob"], "cbio": ["cbio"], "energia": ["eletricidade"]}
MUDANCA = {"revoga": 3, "altera": 2, "fica permitido": 3, "fica vedado": 3, "fica autorizad": 3,
           "suspende": 3, "prorroga": 2, "estabelece": 1, "regulamenta": 2, "consulta publica": 1, "meta": 1}


TIPOS_ATO = {"resolucao": "Resolução", "deliberacao": "Deliberação", "instrucao normativa": "Instrução Normativa",
             "portaria": "Portaria", "lei": "Lei", "decreto": "Decreto"}


def _norm(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


@dataclass
class Extracao:
    ato: str | None
    orgao: str | None
    data: str | None
    uf: str | None
    temas: list[str]
    rotas: list[str]
    mudancas: list[str]
    relevancia: int


class Extrator:
    """Extração por regras. Uma versão com modelo de linguagem implementa o mesmo `extrair`."""

    def extrair(self, texto: str) -> Extracao:
        n = _norm(texto)
        m = re.search(r"(resolucao|portaria|deliberacao|lei|decreto|instrucao normativa)\s+(?:[a-z]+\s+)?"
                      r"(?:n[ºo°.]*\s*)?(\d[\d.]*(?:/\d{2,4})?)", n)
        ato = f"{TIPOS_ATO.get(m.group(1), m.group(1).title())} nº {m.group(2)}" if m else None
        orgao = next((o for o in ORGAOS if re.search(rf"\b{o.lower()}\b", n)), None)
        d = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2})", n)
        data_ = f"{d.group(3)}-{int(d.group(2)):02d}-{int(d.group(1)):02d}" if d else None
        uf = next((v for k, v in NOMES_UF.items() if k in n), None)
        if uf is None:
            uf = next((u for u in UFS if re.search(rf"\b{u}\b", texto)), None)
        if uf is None and orgao:
            uf = ORGAOS[orgao]
        temas = [t for t, ps in TEMAS.items() if any(p in n for p in ps)]
        rotas = sorted({r for t in temas for r in ROTA_POR_TEMA.get(t, [])})
        mud = [k for k in MUDANCA if re.search(rf"\b{k}", n)]
        rel = len(temas) * 2 + sum(MUDANCA[k] for k in mud)
        return Extracao(ato, orgao, data_, uf, temas, rotas, mud, rel)


@dataclass
class Alerta:
    prioridade: str
    titulo: str
    motivo: str
    extracao: Extracao
    regras_afetadas: list[str] = field(default_factory=list)
    acao: str = "Analista confirma e, se for o caso, atualiza regras_regulatorias.json"


def triar(textos: list[str], regras: list[Regra] | None = None, hoje: str | None = None,
          extrator: Extrator | None = None, dias_validade: int = 120) -> list[Alerta]:
    if regras is None:
        regras, _ = carregar_regras()
    extrator = extrator or Extrator()
    hoje_d = date.fromisoformat(hoje) if hoje else date.today()
    normas_base = {_norm(r.norma) for r in regras}
    alertas = []
    for t in textos:
        e = extrator.extrair(t)
        if not e.temas:
            continue
        afetadas = [f"{r.uf}/{r.rota}" for r in regras
                    if r.rota in e.rotas and (e.uf in (None, "BR") or r.uf in (e.uf, "BR"))]
        num = re.search(r"\d[\d.]*(?:/\d{2,4})?", e.ato or "")
        nova = num is not None and not any(num.group(0) in nb for nb in normas_base)
        if e.relevancia >= 6 and (afetadas or nova):
            pr = "alta"
        elif e.relevancia >= 3:
            pr = "media"
        else:
            pr = "baixa"
        motivo = []
        if nova:
            motivo.append("norma que não está na base")
        if afetadas:
            motivo.append(f"toca {len(afetadas)} regra(s) usadas pelo otimizador")
        if e.mudancas:
            motivo.append("termos de mudança: " + ", ".join(e.mudancas))
        alertas.append(Alerta(pr, f"{e.ato or 'Ato sem número'} — {e.orgao or 'órgão?'} ({e.uf or '?'})",
                              "; ".join(motivo) or "tema relevante", e, afetadas))
    # regras vencidas na base
    for r in regras:
        idade = (hoje_d - date.fromisoformat(r.verificado_em)).days
        if idade > dias_validade:
            alertas.append(Alerta("media", f"Regra {r.uf}/{r.rota} sem verificação há {idade} dias",
                                  "validade da verificação vencida", Extracao(r.norma, None, r.verificado_em, r.uf,
                                                                            [], [r.rota], [], 0), [f"{r.uf}/{r.rota}"],
                                  "Reverificar a fonte e atualizar verificado_em"))
    ordem = {"alta": 0, "media": 1, "baixa": 2}
    return sorted(alertas, key=lambda a: (ordem[a.prioridade], -a.extracao.relevancia))


TEXTOS_DEMO = [
    "ARSESP — Deliberação nº 1.712/2026, de 20/11/2026. Altera as condições de acesso de produtores de "
    "biometano à rede de distribuição de gás canalizado no Estado de São Paulo e fica permitido o "
    "contrato direto com consumidor livre.",
    "ANP — Resolução nº 1.031/2026, de 01/12/2026. Estabelece regras de certificação do CGOB e altera "
    "os requisitos de registro do Certificado de Garantia de Origem do Biometano.",
    "MME — Portaria nº 88/2026, de 28/11/2026. Abre consulta pública sobre as metas de descarbonização "
    "do RenovaBio (CBIO) para o ciclo 2027–2036.",
    "Prefeitura de Exemplo — Decreto nº 4.410/2026. Dispõe sobre poda de árvores em vias públicas.",
]
