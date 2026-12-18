"""Regras da LGPD (Lei 13.709/2018) aplicadas aos dados das usinas.

O Safrix precisa de números de operação, não de dados de pessoas. Por
isso a regra é: o dado pessoal é tratado na entrada, antes de gravar.

- Minimização: nome de fornecedor pessoa física não é guardado.
- Pseudonimização: CPF/CNPJ e cliente de contrato viram um código
  (HMAC-SHA256 com um segredo próprio de cada cliente). O mesmo CPF gera
  o mesmo código nas duas origens (GAtec e ERP), o que permite cruzar os
  dados sem guardar o CPF. Sem o segredo, o código não volta ao CPF.
- Direitos do titular: localizar e eliminar registros de uma pessoa a
  partir do CPF informado por ela (o CPF é convertido no mesmo código).
- Retenção: conjuntos de dados vencidos são apagados (ver Plataforma).
- Registro das operações de tratamento (art. 37): gerado por
  `registro_de_operacoes()`.

Este módulo implementa controles técnicos. A base legal e o texto final
do registro devem ser revistos pelo encarregado (DPO) da usina e pelo
jurídico antes do piloto.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import re

from safrix_conectores import ResultadoExtracao
from safrix_modelo import ENTIDADES, campos_pessoais

PREFIXO = "pseud:"

# Como cada campo pessoal é tratado: "remover" ou "pseudonimizar"
TRATAMENTO = {
    ("fornecedor", "nome"): "remover",
    ("fornecedor", "cpf_cnpj"): "pseudonimizar",
    ("contrato", "contraparte"): "pseudonimizar",
}

INVENTARIO = [
    {"dado": "CPF/CNPJ de fornecedor de cana", "entidade": "fornecedor.cpf_cnpj",
     "finalidade": "Cruzar entregas de cana entre GAtec e ERP sem identificar a pessoa",
     "base_legal": "Legítimo interesse (art. 7º, IX) — a confirmar pelo DPO",
     "tratamento": "Pseudonimizado na entrada (HMAC-SHA256 com segredo do cliente)",
     "retencao": "Prazo de retenção do cliente (padrão 730 dias)"},
    {"dado": "Nome de fornecedor", "entidade": "fornecedor.nome",
     "finalidade": "Nenhuma no Safrix", "base_legal": "Não se aplica",
     "tratamento": "Descartado na entrada (minimização)", "retencao": "Não é guardado"},
    {"dado": "Cliente de contrato de venda", "entidade": "contrato.contraparte",
     "finalidade": "Agrupar contratos por contraparte no cálculo de pisos de venda",
     "base_legal": "Execução de contrato / legítimo interesse — a confirmar pelo DPO",
     "tratamento": "Pseudonimizado na entrada", "retencao": "Prazo de retenção do cliente"},
    {"dado": "E-mail e nome de usuário da plataforma", "entidade": "usuarios",
     "finalidade": "Login e trilha de auditoria (quem fez o quê)",
     "base_legal": "Execução de contrato (art. 7º, V)",
     "tratamento": "Guardado; acesso restrito ao administrador do cliente",
     "retencao": "Enquanto durar o contrato + prazo legal da trilha"},
]


def _normalizar_id(valor: str) -> str:
    """CPF/CNPJ só com dígitos; outros textos em minúsculas sem espaços extras."""
    s = str(valor).strip()
    dig = re.sub(r"\D", "", s)
    return dig if len(dig) in (11, 14) else " ".join(s.lower().split())


def pseudonimo(valor: str | None, segredo: bytes) -> str | None:
    if valor is None or str(valor).strip() == "":
        return None
    if str(valor).startswith(PREFIXO):
        return str(valor)
    h = hmac.new(segredo, _normalizar_id(valor).encode("utf-8"), hashlib.sha256).hexdigest()
    return PREFIXO + h[:20]


def proteger(ext: ResultadoExtracao, segredo: bytes) -> ResultadoExtracao:
    """Aplica minimização e pseudonimização a todos os campos pessoais do MDU."""
    dados = copy.deepcopy(ext.dados)
    for ent, regs in dados.items():
        for campo in campos_pessoais(ent):
            acao = TRATAMENTO.get((ent, campo), "pseudonimizar")
            for r in regs:
                if campo not in r:
                    continue
                r[campo] = None if acao == "remover" else pseudonimo(r[campo], segredo)
    return ResultadoExtracao(ext.sistema, dados, list(ext.problemas))


def verificar_sem_dado_pessoal(dados: dict[str, list[dict]]) -> list[str]:
    """Confere que nenhum campo pessoal saiu em claro. Lista o que falhar."""
    falhas = []
    for ent, regs in dados.items():
        if ent not in ENTIDADES:
            continue
        for campo in campos_pessoais(ent):
            for i, r in enumerate(regs, 1):
                v = r.get(campo)
                if v is not None and not str(v).startswith(PREFIXO):
                    falhas.append(f"{ent}[{i}].{campo} em claro")
    return falhas


def localizar_titular(dados: dict[str, list[dict]], identificador: str, segredo: bytes) -> list[tuple[str, int]]:
    """Onde estão os registros de uma pessoa (pelo CPF/CNPJ ou nome informado)."""
    alvo = pseudonimo(identificador, segredo)
    achados = []
    for ent, regs in dados.items():
        if ent not in ENTIDADES:
            continue
        for campo in campos_pessoais(ent):
            achados += [(ent, i) for i, r in enumerate(regs) if r.get(campo) == alvo]
    return achados


def eliminar_titular(dados: dict[str, list[dict]], identificador: str, segredo: bytes) -> tuple[dict, int]:
    """Remove o vínculo da pessoa: o código vira None (o número operacional fica)."""
    alvo = pseudonimo(identificador, segredo)
    novos = copy.deepcopy(dados)
    n = 0
    for ent, regs in novos.items():
        if ent not in ENTIDADES:
            continue
        for campo in campos_pessoais(ent):
            for r in regs:
                if r.get(campo) == alvo:
                    r[campo] = None
                    n += 1
    return novos, n


def registro_de_operacoes(controlador: str, operador: str = "Safrix (operador)") -> str:
    """Rascunho do registro das operações de tratamento (art. 37), em Markdown."""
    linhas = [f"# Registro das operações de tratamento — {controlador}", "",
              f"Controlador: {controlador}. Operador: {operador}.", "",
              "Rascunho gerado pelo Safrix; revisar com o encarregado (DPO) e o jurídico.", "",
              "| Dado | Onde | Finalidade | Base legal | Tratamento | Retenção |",
              "|---|---|---|---|---|---|"]
    for i in INVENTARIO:
        linhas.append(f"| {i['dado']} | `{i['entidade']}` | {i['finalidade']} | {i['base_legal']} | "
                      f"{i['tratamento']} | {i['retencao']} |")
    linhas += ["", "Medidas de segurança: isolamento por cliente, controle de acesso por papel, "
               "login integrado (OIDC), criptografia dos conjuntos de dados em repouso quando a "
               "chave-mestra está configurada, trilha de auditoria encadeada por hash e eliminação "
               "por prazo de retenção.", ""]
    return "\n".join(linhas)
