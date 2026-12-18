"""Conectores: levam os dados da GAtec, do ERP Senior ou de planilhas
para o Modelo de Dados da Usina (MDU).

Como funciona
-------------
Cada origem tem um *mapeamento* em JSON (ver safrix/mapeamento_).
O mapeamento diz, para cada entidade do MDU:
  - de onde ler (arquivo exportado ou rota de API);
  - qual coluna da origem vira qual campo do MDU;
  - conversões de unidade (ex.: kg -> t, L -> m3) e o formato da data.

Os nomes de colunas e rotas nos mapeamentos de exemplo são HIPÓTESES de
trabalho: devem ser confirmados com a Senior/GAtec antes do piloto. O
código não muda quando os nomes mudam; só o JSON.

Dois tipos de conector:
  - ConectorArquivo: lê exportações em CSV, JSON ou Excel (relatórios da
    GAtec e do ERP). É o caminho do piloto, sem integração técnica.
  - ConectorREST: lê de uma API REST com token, com paginação. Pronto
    para receber as rotas reais quando a Senior liberar o acesso.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable

import pandas as pd

from safrix_modelo import ENTIDADES, PRODUTOS, criar, meta, semana_valida

PASTA_MAPEAMENTOS = Path(__file__).parent

CONVERSOES: dict[str, Callable[[float], float]] = {
    "kg_para_t": lambda v: v / 1000.0,
    "l_para_m3": lambda v: v / 1000.0,
    "kwh_para_mwh": lambda v: v / 1000.0,
    "m3_para_nm3": lambda v: v,            # biometano medido já em condição de referência
    "por_l_para_por_m3": lambda v: v * 1000.0,
    "por_kg_para_por_t": lambda v: v * 1000.0,
    "nenhuma": lambda v: v,
}


class MapeamentoInvalido(ValueError):
    pass


# ---------------------------------------------------------------------------
# Datas e números no formato brasileiro
# ---------------------------------------------------------------------------
def numero_br(v: Any, formato: str = "br") -> float | None:
    """Converte texto em número.

    formato "br": ponto separa milhar e vírgula separa decimal
    ('16.332.880' -> 16332880; '1.234,56' -> 1234.56).
    formato "en": vírgula separa milhar e ponto separa decimal.
    """
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("R$", "").replace(" ", "").replace("\u00a0", "")
    if not s:
        return None
    if formato == "br":
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    return float(s)


def semana_iso(v: Any, formato: str | None = None) -> str:
    """Data (ou semana já pronta) para semana ISO 'AAAA-Www'."""
    if v is None:
        raise ValueError("data vazia")
    if isinstance(v, str) and semana_valida(v.strip()):
        return v.strip()
    if isinstance(v, (datetime, pd.Timestamp)):
        d = v.date() if hasattr(v, "date") else v
    elif isinstance(v, date):
        d = v
    else:
        s = str(v).strip()
        d = datetime.strptime(s, formato).date() if formato else pd.to_datetime(s, dayfirst=True).date()
    a, s_, _ = d.isocalendar()
    return f"{a}-W{s_:02d}"


# ---------------------------------------------------------------------------
# Mapeamento
# ---------------------------------------------------------------------------
@dataclass
class RegraEntidade:
    entidade: str
    origem: str                         # arquivo (relativo) ou rota da API
    campos: dict[str, str]              # campo MDU -> coluna da origem
    conversoes: dict[str, str] = field(default_factory=dict)
    fixos: dict[str, Any] = field(default_factory=dict)    # valores constantes
    formato_data: str | None = None
    agregar_semana: bool = False        # soma registros diários na semana
    # para preços em formato "longo" na origem: coluna do produto e tradução
    produtos: dict[str, str] = field(default_factory=dict)
    formato_numero: str = "br"          # "br" (1.234,56) ou "en" (1,234.56)


@dataclass
class Mapeamento:
    nome: str
    sistema: str
    versao: str
    situacao: str                       # "hipotese" ou "confirmado"
    regras: dict[str, RegraEntidade]
    notas: str = ""


def carregar_mapeamento(caminho: str | Path) -> Mapeamento:
    p = Path(caminho)
    if not p.exists():
        p = PASTA_MAPEAMENTOS / f"mapeamento_{caminho}.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    regras = {}
    for ent, r in d["entidades"].items():
        if ent not in ENTIDADES:
            raise MapeamentoInvalido(f"Entidade desconhecida no mapeamento: {ent}")
        validos = set(meta(ENTIDADES[ent]))
        for campo_mdu in list(r["campos"]) + list(r.get("fixos", {})):
            if campo_mdu not in validos:
                raise MapeamentoInvalido(f"{ent}.{campo_mdu} não existe no MDU")
        for campo_mdu, conv in r.get("conversoes", {}).items():
            if conv not in CONVERSOES:
                raise MapeamentoInvalido(f"Conversão desconhecida: {conv}")
        regras[ent] = RegraEntidade(entidade=ent, origem=r["origem"], campos=r["campos"],
                                    conversoes=r.get("conversoes", {}), fixos=r.get("fixos", {}),
                                    formato_data=r.get("formato_data"),
                                    agregar_semana=r.get("agregar_semana", False),
                                    produtos=r.get("produtos", {}),
                                    formato_numero=r.get("formato_numero", d.get("formato_numero", "br")))
    return Mapeamento(d["nome"], d["sistema"], d.get("versao", "0"), d.get("situacao", "hipotese"),
                      regras, d.get("notas", ""))


# ---------------------------------------------------------------------------
# Tradução de linhas da origem para o MDU
# ---------------------------------------------------------------------------
_NUMERICOS = {"float"}


def _e_numerico(ent: str, campo_mdu: str) -> bool:
    from dataclasses import fields as _f
    for f in _f(ENTIDADES[ent]):
        if f.name == campo_mdu:
            return str(f.type).split("|")[0].strip() in _NUMERICOS
    return False


@dataclass
class Problema:
    entidade: str
    linha: int | None
    campo: str | None
    mensagem: str
    grave: bool = True


def traduzir(regra: RegraEntidade, linhas: Iterable[dict]) -> tuple[list[dict], list[Problema]]:
    ent = regra.entidade
    saida, problemas = [], []
    for i, linha in enumerate(linhas, start=1):
        reg: dict[str, Any] = dict(regra.fixos)
        try:
            for campo_mdu, col in regra.campos.items():
                if col not in linha:
                    raise KeyError(col)
                v = linha[col]
                if campo_mdu in ("semana", "inicio", "fim"):
                    v = semana_iso(v, regra.formato_data)
                elif _e_numerico(ent, campo_mdu):
                    v = numero_br(v, regra.formato_numero)
                    if v is not None and campo_mdu in regra.conversoes:
                        v = CONVERSOES[regra.conversoes[campo_mdu]](v)
                elif v is not None and not (isinstance(v, float) and pd.isna(v)):
                    v = str(v).strip()
                else:
                    v = None
                if campo_mdu == "produto" and regra.produtos:
                    v = regra.produtos.get(v, v)
                reg[campo_mdu] = v
        except KeyError as e:
            problemas.append(Problema(ent, i, str(e).strip("'"), f"coluna {e} ausente na origem"))
            continue
        except (ValueError, TypeError) as e:
            problemas.append(Problema(ent, i, None, f"valor inválido: {e}"))
            continue
        saida.append(reg)
    if regra.agregar_semana and saida:
        saida = _agregar(ent, saida)
    return saida, problemas


def _agregar(ent: str, regs: list[dict]) -> list[dict]:
    df = pd.DataFrame(regs)
    chave = [c for c in ("unidade_id", "semana", "produto") if c in df.columns]
    if ent == "moagem":
        # ATR da semana é a média ponderada pela cana
        df["_atr_x_cana"] = df["atr_kg_t"] * df["cana_t"]
        g = df.groupby(chave, as_index=False).agg(cana_t=("cana_t", "sum"), _a=("_atr_x_cana", "sum"))
        g["atr_kg_t"] = g["_a"] / g["cana_t"]
        return g.drop(columns="_a").to_dict("records")
    if ent == "preco":
        return df.groupby(chave, as_index=False).agg(preco=("preco", "mean")).to_dict("records")
    num = [c for c in df.columns if c not in chave and pd.api.types.is_numeric_dtype(df[c])]
    return df.groupby(chave, as_index=False)[num].sum().to_dict("records")


# ---------------------------------------------------------------------------
# Validação contra o MDU
# ---------------------------------------------------------------------------
def validar(ent: str, regs: list[dict]) -> list[Problema]:
    probs = []
    m = meta(ENTIDADES[ent])
    vistos = set()
    for i, r in enumerate(regs, start=1):
        for campo_mdu, info in m.items():
            v = r.get(campo_mdu)
            if v is None:
                if info["obrigatorio"]:
                    probs.append(Problema(ent, i, campo_mdu, "campo obrigatório vazio"))
                continue
            if isinstance(v, float):
                if info["minimo"] is not None and v < info["minimo"]:
                    probs.append(Problema(ent, i, campo_mdu, f"{v:g} abaixo do mínimo {info['minimo']:g}"))
                if info["maximo"] is not None and v > info["maximo"]:
                    probs.append(Problema(ent, i, campo_mdu, f"{v:g} acima do máximo {info['maximo']:g}"))
        if ent == "preco" and r.get("produto") not in PRODUTOS:
            probs.append(Problema(ent, i, "produto", f"produto desconhecido: {r.get('produto')}"))
        chave = tuple(r.get(k) for k in ("unidade_id", "semana", "produto", "contrato_id", "fornecedor_id"))
        if ent != "unidade" and chave in vistos:
            probs.append(Problema(ent, i, None, "registro repetido para a mesma chave", grave=False))
        vistos.add(chave)
    return probs


# ---------------------------------------------------------------------------
# Conectores
# ---------------------------------------------------------------------------
@dataclass
class ResultadoExtracao:
    sistema: str
    dados: dict[str, list[dict]]
    problemas: list[Problema]

    @property
    def graves(self) -> list[Problema]:
        return [p for p in self.problemas if p.grave]

    def qualidade(self) -> float:
        """Fração de registros sem problema grave (0 a 1)."""
        total = sum(len(v) for v in self.dados.values()) + len(self.graves)
        return 1.0 if total == 0 else 1.0 - len(self.graves) / total

    def entidades(self, nome: str) -> list:
        return [criar(nome, r) for r in self.dados.get(nome, [])]


class Conector:
    def __init__(self, mapeamento: Mapeamento):
        self.mapeamento = mapeamento

    def linhas(self, regra: RegraEntidade) -> list[dict]:
        raise NotImplementedError

    def extrair(self, entidades: Iterable[str] | None = None) -> ResultadoExtracao:
        dados, probs = {}, []
        for ent, regra in self.mapeamento.regras.items():
            if entidades and ent not in entidades:
                continue
            try:
                brutas = self.linhas(regra)
            except Exception as e:  # origem fora do ar ou arquivo ausente
                probs.append(Problema(ent, None, None, f"não foi possível ler '{regra.origem}': {e}"))
                continue
            regs, p = traduzir(regra, brutas)
            probs += p + validar(ent, regs)
            dados[ent] = regs
        return ResultadoExtracao(self.mapeamento.sistema, dados, probs)


class ConectorArquivo(Conector):
    """Lê relatórios exportados (CSV com ; ou ,, JSON ou Excel) de uma pasta."""

    def __init__(self, mapeamento: Mapeamento, pasta: str | Path):
        super().__init__(mapeamento)
        self.pasta = Path(pasta)

    def linhas(self, regra: RegraEntidade) -> list[dict]:
        p = self.pasta / regra.origem
        suf = p.suffix.lower()
        if suf == ".csv":
            with open(p, encoding="utf-8-sig") as fh:
                primeira = fh.readline()
            sep = ";" if primeira.count(";") > primeira.count(",") else ","
            df = pd.read_csv(p, sep=sep, dtype=str, encoding="utf-8-sig")
        elif suf == ".json":
            df = pd.DataFrame(json.loads(p.read_text(encoding="utf-8")))
        elif suf in (".xlsx", ".xls"):
            df = pd.read_excel(p, dtype=str)
        else:
            raise ValueError(f"formato não suportado: {suf}")
        return df.where(pd.notna(df), None).to_dict("records")


class ConectorREST(Conector):
    """Lê de uma API REST com token (Bearer) e paginação por página.

    `config` aceita: url_base, token, pagina_param ("page"), tamanho_param
    ("size"), tamanho (200), chave_itens ("items" ou None se a resposta
    já for uma lista), timeout (30). A sessão HTTP pode ser injetada para
    testes. As rotas reais da Senior/GAtec ainda precisam ser confirmadas.
    """

    def __init__(self, mapeamento: Mapeamento, config: dict, sessao=None):
        super().__init__(mapeamento)
        self.cfg = {"pagina_param": "page", "tamanho_param": "size", "tamanho": 200,
                    "chave_itens": "items", "timeout": 30, **config}
        if sessao is None:
            import requests
            sessao = requests.Session()
        self.sessao = sessao

    def linhas(self, regra: RegraEntidade) -> list[dict]:
        url = self.cfg["url_base"].rstrip("/") + "/" + regra.origem.lstrip("/")
        cab = {"Authorization": f"Bearer {self.cfg['token']}", "Accept": "application/json"}
        todas, pagina = [], 0
        while True:
            params = {self.cfg["pagina_param"]: pagina, self.cfg["tamanho_param"]: self.cfg["tamanho"]}
            r = self.sessao.get(url, headers=cab, params=params, timeout=self.cfg["timeout"])
            r.raise_for_status()
            corpo = r.json()
            itens = corpo if self.cfg["chave_itens"] is None else corpo.get(self.cfg["chave_itens"], [])
            todas += itens
            if len(itens) < self.cfg["tamanho"]:
                return todas
            pagina += 1


def juntar(*resultados: ResultadoExtracao) -> ResultadoExtracao:
    """Une extrações de várias origens (ex.: GAtec + ERP) num só conjunto."""
    dados: dict[str, list[dict]] = {}
    probs: list[Problema] = []
    sistemas = []
    for r in resultados:
        sistemas.append(r.sistema)
        probs += r.problemas
        for ent, regs in r.dados.items():
            dados.setdefault(ent, []).extend(regs)
    return ResultadoExtracao(" + ".join(sistemas), dados, probs)
