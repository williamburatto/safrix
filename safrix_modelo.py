"""Modelo de Dados da Usina (MDU), versão 1.

É o formato único que o Safrix entende. Cada conector (GAtec, ERP
Senior, planilha) traduz os dados da origem para estas entidades, e o
resto do sistema só conversa com elas. Assim, trocar ou somar uma origem
não mexe no otimizador.

Unidades: toneladas (t), metros cúbicos (m3), Nm3, MWh e reais (R$).
Semanas no formato ISO "AAAA-Www" (ex.: "2027-W15").

A documentação em modelo_dados_usina.md e o JSON Schema em
modelo_dados_usina.schema.json são gerados a partir deste arquivo
(funções `documentacao_markdown` e `json_schema`), para nunca ficarem
diferentes do código.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, fields, asdict
from typing import Any

VERSAO_MDU = "1.0"
_SEMANA = re.compile(r"^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$")


def campo(descricao: str, unidade: str = "", origem: str = "", pessoal: bool = False,
          obrigatorio: bool = True, minimo: float | None = None, maximo: float | None = None,
          default: Any = None):
    """Campo documentado: a descrição, a unidade e a origem viram documentação."""
    meta = {"descricao": descricao, "unidade": unidade, "origem": origem, "pessoal": pessoal,
            "obrigatorio": obrigatorio, "minimo": minimo, "maximo": maximo}
    if default is None and not obrigatorio:
        return field(default=None, metadata=meta)
    if default is not None:
        return field(default=default, metadata=meta)
    return field(metadata=meta)


@dataclass
class Unidade:
    """Uma unidade industrial (usina) e suas capacidades semanais."""
    unidade_id: str = campo("Código da unidade na origem", origem="ERP: filial/estabelecimento")
    nome: str = campo("Nome da unidade", origem="ERP")
    uf: str = campo("Estado (sigla)", origem="ERP")
    cap_acucar_t: float = campo("Capacidade da fábrica de açúcar", "t/semana", "Engenharia industrial", minimo=0)
    cap_destilaria_m3: float = campo("Capacidade de etanol total", "m3/semana", "Engenharia industrial", minimo=0)
    cap_anidro_m3: float = campo("Capacidade de desidratação", "m3/semana", "Engenharia industrial", minimo=0)
    cap_upgrading_nm3: float = campo("Purificação a biometano", "Nm3/semana", "Engenharia industrial",
                                     obrigatorio=False, minimo=0, default=0.0)
    cap_motores_mw: float = campo("Geração elétrica com biogás", "MW", "Engenharia industrial",
                                  obrigatorio=False, minimo=0, default=0.0)
    municipio: str | None = campo("Município", origem="ERP", obrigatorio=False)
    grupo: str | None = campo("Grupo econômico", origem="ERP", obrigatorio=False)


@dataclass
class MoagemSemanal:
    """Cana processada na semana e sua qualidade."""
    unidade_id: str = campo("Código da unidade", origem="GAtec")
    semana: str = campo("Semana ISO (AAAA-Www)", origem="GAtec: data da pesagem")
    cana_t: float = campo("Cana moída", "t", "GAtec: pesagem/balança (CTT)", minimo=0)
    atr_kg_t: float = campo("ATR médio", "kg/t", "GAtec / laboratório PCTS", minimo=60, maximo=200)


@dataclass
class ProducaoSemanal:
    """O que a usina de fato produziu e destinou na semana (a decisão real)."""
    unidade_id: str = campo("Código da unidade", origem="ERP: apontamento de produção")
    semana: str = campo("Semana ISO", origem="ERP")
    acucar_t: float = campo("Açúcar produzido", "t", "ERP: produção", minimo=0)
    anidro_m3: float = campo("Etanol anidro produzido", "m3", "ERP: produção", minimo=0)
    hidratado_m3: float = campo("Etanol hidratado produzido", "m3", "ERP: produção", minimo=0)
    energia_mwh: float = campo("Energia de biogás exportada", "MWh", "ERP / medição CCEE",
                               obrigatorio=False, minimo=0, default=0.0)
    biometano_nm3: float = campo("Biometano vendido ou usado", "Nm3", "ERP / medição",
                                 obrigatorio=False, minimo=0, default=0.0)


@dataclass
class PrecoSemanal:
    """Preço médio de um produto na semana (venda realizada ou referência)."""
    semana: str = campo("Semana ISO", origem="ERP: faturamento / mesa")
    produto: str = campo("acucar_t, anidro_m3, hidratado_m3, energia_mwh, cbio, cgob ou biometano_*",
                         origem="ERP")
    preco: float = campo("Preço médio, sem impostos", "R$ por unidade do produto", "ERP: notas fiscais", minimo=0)
    fonte: str | None = campo("realizado, previsto ou referência", obrigatorio=False)


@dataclass
class Contrato:
    """Venda já fechada que limita a decisão (ex.: açúcar com hedge)."""
    contrato_id: str = campo("Número do contrato", origem="ERP: vendas/contratos")
    produto: str = campo("Produto contratado", origem="ERP")
    volume: float = campo("Volume total", "unidade do produto", "ERP", minimo=0)
    preco: float = campo("Preço contratado", "R$ por unidade", "ERP", minimo=0)
    inicio: str = campo("Semana de início", origem="ERP")
    fim: str = campo("Semana de fim", origem="ERP")
    contraparte: str | None = campo("Cliente", origem="ERP", obrigatorio=False, pessoal=True)


@dataclass
class Fornecedor:
    """Fornecedor de cana ou de matéria-prima (pode ser pessoa física)."""
    fornecedor_id: str = campo("Código do fornecedor", origem="GAtec: cadastro de fornecedores")
    nome: str | None = campo("Nome ou razão social", origem="GAtec", obrigatorio=False, pessoal=True)
    cpf_cnpj: str | None = campo("CPF ou CNPJ", origem="GAtec", obrigatorio=False, pessoal=True)
    municipio: str | None = campo("Município", origem="GAtec", obrigatorio=False)
    cana_t: float | None = campo("Cana entregue na safra", "t", "GAtec", obrigatorio=False, minimo=0)


ENTIDADES: dict[str, type] = {
    "unidade": Unidade, "moagem": MoagemSemanal, "producao": ProducaoSemanal,
    "preco": PrecoSemanal, "contrato": Contrato, "fornecedor": Fornecedor,
}

PRODUTOS = {"acucar_t", "anidro_m3", "hidratado_m3", "energia_mwh", "cbio", "cgob",
            "biometano_injecao", "biometano_distribuidora", "biometano_gnc",
            "biometano_rede_local", "diesel_l"}


def semana_valida(s: str) -> bool:
    return bool(_SEMANA.match(str(s)))


def meta(entidade: type) -> dict[str, dict]:
    return {f.name: dict(f.metadata) for f in fields(entidade)}


def campos_pessoais(nome_entidade: str) -> list[str]:
    return [k for k, m in meta(ENTIDADES[nome_entidade]).items() if m.get("pessoal")]


def criar(nome_entidade: str, registro: dict) -> Any:
    """Cria a entidade a partir de um dicionário já no formato do MDU."""
    cls = ENTIDADES[nome_entidade]
    nomes = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in registro.items() if k in nomes})


def para_dict(obj) -> dict:
    return asdict(obj)


# ---------------------------------------------------------------------------
# Documentação gerada a partir do código
# ---------------------------------------------------------------------------
_TIPOS_JSON = {"str": "string", "float": "number", "int": "integer"}


def _tipo(f) -> str:
    t = str(f.type).replace("typing.", "")
    base = t.split("|")[0].strip()
    return _TIPOS_JSON.get(base, "string")


def json_schema() -> dict:
    defs = {}
    for nome, cls in ENTIDADES.items():
        props, req = {}, []
        for f in fields(cls):
            m = f.metadata
            p: dict[str, Any] = {"type": _tipo(f), "description": m["descricao"]}
            if not m["obrigatorio"]:
                p["type"] = [p["type"], "null"]
            if m["unidade"]:
                p["x-unidade"] = m["unidade"]
            if m["origem"]:
                p["x-origem"] = m["origem"]
            if m["pessoal"]:
                p["x-dado-pessoal"] = True
            if m["minimo"] is not None:
                p["minimum"] = m["minimo"]
            if m["maximo"] is not None:
                p["maximum"] = m["maximo"]
            if f.name == "semana" or f.name in ("inicio", "fim"):
                p["pattern"] = _SEMANA.pattern
            props[f.name] = p
            if m["obrigatorio"]:
                req.append(f.name)
        defs[nome] = {"type": "object", "description": (cls.__doc__ or "").strip(),
                      "properties": props, "required": req}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": f"Safrix — Modelo de Dados da Usina v{VERSAO_MDU}", "$defs": defs}


def documentacao_markdown() -> str:
    linhas = [f"# Modelo de Dados da Usina (MDU) v{VERSAO_MDU}", "",
              "Formato único que o Safrix lê. Os conectores (GAtec, ERP Senior, planilhas) "
              "traduzem os dados da origem para estas entidades. Gerado a partir de "
              "`safrix/modelo.py`; não editar à mão.", "",
              "Convenções: semanas ISO `AAAA-Www`; preços sem impostos; "
              "campos marcados como **pessoal** passam pela camada da LGPD "
              "(pseudonimização) antes de serem gravados.", ""]
    for nome, cls in ENTIDADES.items():
        linhas += [f"## `{nome}` — {cls.__name__}", "", (cls.__doc__ or "").strip(), "",
                   "| Campo | Descrição | Unidade | Origem típica | Obrigatório | Pessoal |",
                   "|---|---|---|---|---|---|"]
        for f in fields(cls):
            m = f.metadata
            faixa = ""
            if m["minimo"] is not None or m["maximo"] is not None:
                faixa = f" (faixa: {m['minimo'] if m['minimo'] is not None else '…'}–{m['maximo'] if m['maximo'] is not None else '…'})"
            linhas.append(f"| `{f.name}` | {m['descricao']}{faixa} | {m['unidade'] or '—'} | {m['origem'] or '—'} | "
                          f"{'sim' if m['obrigatorio'] else 'não'} | {'**sim**' if m['pessoal'] else 'não'} |")
        linhas.append("")
    linhas += ["## Produtos aceitos em `preco.produto`", "",
               ", ".join(f"`{p}`" for p in sorted(PRODUTOS)), ""]
    return "\n".join(linhas)
