"""Estruturação de usinas pequenas e médias: do diagnóstico ao plano de 12 meses.

Usinas menores costumam ter boa operação e pouca estrutura: dados em
planilhas soltas, custo por tonelada desconhecido, venda sem plano, crédito
caro por falta de garantia que o banco entenda. O módulo:

1. `diagnosticar`: maturidade de 1 a 4 em sete dimensões, a partir de
   perguntas simples (sim/não e níveis), com a explicação de cada nota;
2. `plano_12_meses`: as ações que mais rendem primeiro, respeitando o que
   depende do quê e a capacidade da equipe (duas frentes por vez);
3. `prontidao_credito`: o que falta para usar a produção como garantia
   (CPR com lastro medido) e pagar juros menores;
4. `estimar_valor`: valor de cada ação em R$ por ano para o porte da usina.

Os percentuais de ganho são faixas de referência a confirmar no piloto.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

DIMENSOES = {
    "dados": "Dados e sistemas",
    "custos": "Custos por etapa",
    "comercial": "Plano de produção e venda",
    "financeiro": "Caixa, dívida e crédito",
    "carbono": "Carbono e créditos",
    "biometano": "Vinhaça e biometano",
    "pessoas": "Pessoas e governança",
}

NIVEIS = {1: "Inicial", 2: "Básico", 3: "Estruturado", 4: "Referência"}

PERGUNTAS = {
    "dados": ["Os dados de moagem, ATR e produção estão num sistema (não só em planilhas)?",
              "Consegue exportar esses dados toda semana, no mesmo formato?",
              "Os dados de preços e contratos ficam no mesmo lugar que a produção?"],
    "custos": ["Sabe o custo por tonelada de cana colocada na usina (CCT)?",
               "Sabe o custo industrial por produto (açúcar, anidro, hidratado)?",
               "Compara esses custos com outras usinas do mesmo porte?"],
    "comercial": ["Decide o mix açúcar/etanol toda semana com base em preço?",
                  "Considera CBIO e energia na decisão do mix?",
                  "Tem política de hedge e contratos registrada?"],
    "financeiro": ["Tem fluxo de caixa de 13 semanas atualizado?",
                   "Conhece o cronograma de vencimentos e o custo de cada dívida?",
                   "Já usou CPR ou outra garantia de produção para captar?"],
    "carbono": ["Tem certificação RenovaBio válida?",
                "A nota de eficiência (NEEA) foi revisada nos últimos 2 anos?",
                "Vende CBIO com algum critério de preço, e não só quando precisa de caixa?"],
    "biometano": ["Sabe quanta vinhaça gera e qual a carga orgânica (DQO)?",
                  "Já avaliou um biodigestor, sozinho ou com usinas vizinhas?",
                  "Tem rota de venda possível (gasoduto, distribuidora, frota própria)?"],
    "pessoas": ["Há uma pessoa responsável pelo planejamento semanal?",
                "As decisões importantes ficam registradas com o motivo?",
                "A equipe recebeu treinamento em ferramentas de planejamento?"],
}


@dataclass(frozen=True)
class Acao:
    id: str
    dimensao: str
    titulo: str
    modulo: str               # onde no Safrix
    ganho_pct_receita: float  # ganho anual estimado (fração da receita) — faixa média de referência
    reducao_juros_pp: float   # redução do custo da dívida (pontos), se for o caso
    custo_mil: float          # custo de implantação (R$ mil)
    meses: int
    requer: tuple[str, ...] = ()
    abaixo_de: int = 3        # aplica se a dimensão está abaixo deste nível


ACOES = [
    Acao("exportacao", "dados", "Exportação semanal padronizada (GAtec/ERP ou planilha modelo)", "Dados / conectores", 0.0, 0, 15, 1),
    Acao("custos", "custos", "Custo por tonelada por etapa e por produto", "Benchmark", 0.003, 0, 40, 2, ("exportacao",)),
    Acao("plano_semana", "comercial", "Plano da semana com mix ótimo (açúcar, etanol, energia, CBIO)", "Plano da semana", 0.007, 0, 30, 1, ("exportacao",)),
    Acao("previsao", "comercial", "Previsão de preços e política de hedge escrita", "Previsão de preços", 0.002, 0, 20, 1, ("plano_semana",)),
    Acao("caixa13", "financeiro", "Fluxo de caixa de 13 semanas e mapa da dívida", "Saúde financeira", 0.0, 0.5, 25, 1, ("exportacao",)),
    Acao("renovabio", "carbono", "Revisar NEEA e certificação RenovaBio", "Biometano e carbono", 0.002, 0, 80, 4),
    Acao("lastro", "financeiro", "Dossiê de lastro para CPR (garantia que o banco entende)", "Lastro e certificação", 0.0, 1.0, 50, 2,
         ("caixa13", "exportacao"), abaixo_de=4),
    Acao("biodigestor", "biometano", "Estudo de biodigestor, sozinho ou em polo com vizinhas", "Novos combustíveis / polos", 0.0, 0, 60, 3,
         ("exportacao",), abaixo_de=3),
    Acao("trilha", "pessoas", "Trilha de capacitação níveis 1 e 2 e registro de decisões", "Comece aqui / Adoção", 0.001, 0, 20, 2),
    Acao("benchmark", "custos", "Comparação anônima com usinas do mesmo porte", "Benchmark", 0.002, 0, 5, 1, ("custos",), abaixo_de=4),
]


@dataclass
class PerfilUsina:
    nome: str = "Usina pequena de demonstração"
    moagem_t_safra: float = 1_200_000
    receita_mi: float = 420.0
    divida_mi: float = 260.0
    custo_divida: float = 0.19


def diagnosticar(respostas: dict[str, list[bool]]) -> pd.DataFrame:
    """Nível por dimensão: 1 + número de respostas 'sim' (3 perguntas → níveis 1 a 4)."""
    linhas = []
    for d, nome in DIMENSOES.items():
        r = respostas.get(d, [False] * len(PERGUNTAS[d]))
        n = 1 + sum(bool(x) for x in r[:3])
        faltam = [q for q, ok in zip(PERGUNTAS[d], r) if not ok]
        linhas.append({"dimensao": d, "nome": nome, "nivel": n, "nivel_nome": NIVEIS[n],
                       "proximo_passo": faltam[0] if faltam else "Manter e servir de referência"})
    return pd.DataFrame(linhas)


def estimar_valor(acao: Acao, perfil: PerfilUsina) -> float:
    return acao.ganho_pct_receita * perfil.receita_mi * 1e6 + acao.reducao_juros_pp / 100 * min(perfil.divida_mi, perfil.receita_mi) * 1e6


def plano_12_meses(diag: pd.DataFrame, perfil: PerfilUsina | None = None, frentes: int = 2, horizonte: int = 12) -> pd.DataFrame:
    """Ações aplicáveis, ordenadas por valor/custo, respeitando dependências e no máximo `frentes` ao mesmo tempo."""
    perfil = perfil or PerfilUsina()
    nivel = dict(zip(diag["dimensao"], diag["nivel"]))
    aplicaveis = {a.id: a for a in ACOES if nivel.get(a.dimensao, 1) < a.abaixo_de}
    feitas_antes = {a.id for a in ACOES if a.id not in aplicaveis}      # já atendidas pelo nível atual
    fim: dict[str, int] = {i: 0 for i in feitas_antes}
    ocupacao = [0] * (horizonte + 24)
    def destrava(aid: str, vistos=None) -> float:
        """Valor próprio mais o de tudo o que depende desta ação (direta ou indiretamente)."""
        vistos = vistos or set()
        filhos = [b for b in aplicaveis.values() if aid in b.requer and b.id not in vistos]
        vistos |= {b.id for b in filhos}
        return estimar_valor(aplicaveis[aid], perfil) + sum(destrava(b.id, vistos) for b in filhos)
    pend = sorted(aplicaveis.values(), key=lambda a: -(destrava(a.id) + 1) / a.custo_mil)
    linhas = []
    while pend:
        prontas = [a for a in pend if all(r in fim for r in a.requer)]
        if not prontas:      # dependência que não se aplica: libera
            a = pend[0]
        else:
            a = prontas[0]
        inicio = max([fim.get(r, 0) for r in a.requer] + [0])
        while any(ocupacao[m] >= frentes for m in range(inicio, inicio + a.meses)):
            inicio += 1
        for m in range(inicio, inicio + a.meses):
            ocupacao[m] += 1
        fim[a.id] = inicio + a.meses
        pend.remove(a)
        linhas.append({"acao": a.titulo, "dimensao": DIMENSOES[a.dimensao], "modulo_safrix": a.modulo,
                       "mes_inicio": inicio + 1, "mes_fim": inicio + a.meses, "custo_mil": a.custo_mil,
                       "valor_ano_mil": estimar_valor(a, perfil) / 1e3, "id": a.id})
    cols = ["acao", "dimensao", "modulo_safrix", "mes_inicio", "mes_fim", "custo_mil", "valor_ano_mil", "id"]
    df = pd.DataFrame(linhas, columns=cols).sort_values(["mes_inicio", "mes_fim"]).reset_index(drop=True)
    df["dentro_de_12_meses"] = df["mes_fim"] <= horizonte
    return df


def prontidao_credito(diag: pd.DataFrame) -> dict:
    nivel = dict(zip(diag["dimensao"], diag["nivel"]))
    requisitos = {"dados": 3, "financeiro": 3, "carbono": 2}
    faltas = [f"{DIMENSOES[d]}: nível {nivel[d]} (precisa {n})" for d, n in requisitos.items() if nivel[d] < n]
    return {"pronta": not faltas, "faltas": faltas,
            "mensagem": "Pode montar o dossiê de lastro e negociar CPR com garantia." if not faltas else
            "Antes de levar a produção como garantia ao banco: " + "; ".join(faltas) + "."}


def resumo(plano: pd.DataFrame) -> dict:
    dentro = plano[plano["dentro_de_12_meses"]]
    return {"acoes": len(dentro), "custo_mil": float(dentro["custo_mil"].sum()),
            "valor_ano_mil": float(dentro["valor_ano_mil"].sum()),
            "retorno_vezes": float(dentro["valor_ano_mil"].sum() / max(dentro["custo_mil"].sum(), 1e-9))}


def respostas_demo() -> dict[str, list[bool]]:
    return {"dados": [False, False, False], "custos": [True, False, False], "comercial": [True, False, False],
            "financeiro": [False, True, False], "carbono": [True, False, False], "biometano": [True, False, False],
            "pessoas": [True, False, False]}
