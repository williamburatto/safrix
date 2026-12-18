"""Inventário único das premissas do Safrix.

Todo número que não vem dos dados da usina está listado aqui, com onde
mora no código, de onde veio e se já foi confirmado. É o que precisa ser
revisto antes de mostrar um resultado a uma usina, banco ou certificadora.

Situações:
  oficial      — tirado de norma ou fonte pública, com data
  referencia   — literatura ou mercado; razoável, mas não é da usina
  hipotese     — escolha nossa, a confirmar
  demonstracao — só para exemplo; não usar em resultado real

`safrix premissas` imprime a lista; `verificar()` aponta o que está vencido.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from safrix_regulatorio import carregar_regras

DADOS = Path(__file__).parent


@dataclass(frozen=True)
class Premissa:
    tema: str
    nome: str
    onde: str
    valor: str
    situacao: str
    fonte: str
    acao: str
    prioridade: int  # 1 = antes do piloto, 2 = antes do banco/certificadora, 3 = antes de escalar


PREMISSAS: list[Premissa] = [
    # --- dados e conectores -------------------------------------------------
    Premissa("Dados", "Colunas das exportações GAtec", "mapeamento_gatec_exportacao.json", "nomes supostos",
             "hipotese", "—", "Pedir à GAtec/Senior uma exportação real e corrigir só este arquivo", 1),
    Premissa("Dados", "Colunas do ERP Senior", "mapeamento_senior_erp_exportacao.json", "nomes supostos",
             "hipotese", "—", "Idem, com os relatórios de apontamento e faturamento", 1),
    Premissa("Dados", "Capacidades da usina (Usina)", "parametros.py: Usina", "usina de exemplo de 120 mil t/semana",
             "demonstracao", "—", "Preencher com a usina do piloto (arquivo de configuração JSON)", 1),
    # --- preços e mercado -------------------------------------------------------
    Premissa("Preços", "Preços padrão (Precos)", "parametros.py: Precos", "hidratado R$ 2.680/m³ etc.",
             "referencia", "Cepea, jul./2026", "Trocar por série semanal real (CSV) no piloto", 1),
    Premissa("Preços", "Preço do CGOB", "parametros.py: Precos.cgob", "R$ 60",
             "hipotese", "mercado em formação", "Atualizar com os primeiros negócios registrados", 2),
    Premissa("Preços", "Modelo de previsão", "previsao.py", "sazonal + AR(1)",
             "referencia", "backtest próprio", "Rodar o backtest com a série real; usar o ingênuo onde perder", 1),
    # --- biometano ---------------------------------------------------------------
    Premissa("Biometano", "Parâmetros do AM2", "biodigestor.py: ParametrosAM2", "μ1, μ2, k6 da literatura",
             "referencia", "Bernard et al., 2001", "Calibrar com 60–90 dias de medição de uma planta", 2),
    Premissa("Biometano", "DQO da vinhaça", "biodigestor.py: Planta.s1_entrada", "25 g/L",
             "referencia", "faixa típica", "Medir na usina (varia com o mix e a safra)", 2),
    Premissa("Biometano", "CH4 por m³ de etanol", "parametros.py: Usina.ch4_nm3_por_m3_etanol", "60 Nm³",
             "referencia", "literatura", "Substituir pelo resultado do gêmeo calibrado", 2),
    # --- carbono -----------------------------------------------------------------
    Premissa("Carbono", "IC de referência do biometano", "medicao.py: FATORES_ACV", "8,55 gCO2e/MJ",
             "oficial", "Resolução CNPE nº 4/2026", "Conferir a cada nova resolução", 3),
    Premissa("Carbono", "IC do GNV fóssil (comparador)", "medicao.py: FATORES_ACV", "76,85 gCO2e/MJ",
             "oficial", "Resolução CNPE nº 4/2026", "Conferir a cada nova resolução", 3),
    Premissa("Carbono", "Demais fatores de emissão", "medicao.py: FATORES_ACV", "rede, diesel, cultivo",
             "referencia", "valores típicos", "Trocar pelos da RenovaCalc vigente", 2),
    Premissa("Carbono", "NEEA do etanol", "parametros.py: Usina.neea_*", "60 g/MJ",
             "demonstracao", "—", "Usar a nota do certificado RenovaBio da usina", 1),
    # --- lastro e crédito --------------------------------------------------------
    Premissa("Lastro", "Descontos por ativo", "lastro.py: DESCONTOS", "etanol 22,5% … CGOB 60%",
             "hipotese", "—", "Discutir com banco e certificadora; testar com certificacao.py", 2),
    Premissa("Lastro", "Fator de histórico", "lastro.py: fator_historico", "0,5 a 0,8",
             "hipotese", "—", "Calibrar com safras reais registradas", 2),
    Premissa("Lastro", "Volatilidades dos choques", "lastro.py: choques_padrao", "por ativo",
             "referencia", "séries de preço", "Reestimar com a série real de preços e produção", 2),
    # --- regras --------------------------------------------------------------------
    Premissa("Regras", "Base regulatória por UF", "regras_regulatorias.json", "12 regras",
             "oficial", "normas citadas em cada regra", "Reverificar a cada 120 dias (monitor avisa)", 1),
    Premissa("Regras", "Rotas e mercados de combustíveis", "rotas_combustiveis.json", "8 mercados",
             "oficial", "normas citadas em cada mercado", "Reverificar a cada 120 dias (radar avisa)", 3),
    Premissa("Regras", "Meta de biometano no gás natural", "monitor de regras", "0,5% em 2026",
             "oficial", "Resolução CNPE nº 4/2026; ANP 995 e 996/2026", "Acompanhar metas plurianuais de 2027", 2),
    # --- negócio -------------------------------------------------------------------
    Premissa("Negócio", "Assinatura e preço por uso", "parceiros.py", "R$ 40 mil/usina/mês",
             "hipotese", "—", "Validar com as primeiras usinas e com a Senior", 3),
    Premissa("Negócio", "Premissas da projeção", "investidor.py: PremissasNegocio", "usinas/ano, equipe, churn",
             "hipotese", "—", "Revisar com o time antes de cada conversa com investidor", 3),
    # --- saúde financeira e estruturação ------------------------------------------
    Premissa("Saúde financeira", "Limite de alavancagem e custo de capital", "saude.py: Grupo", "3,5× e 14% a.a.",
             "referencia", "prática de mercado", "Usar os limites dos contratos de dívida (covenants) do grupo", 2),
    Premissa("Saúde financeira", "Choques do termômetro de crise", "saude.py: Choques", "seca 20%/ano, preço ±12%, hedge 50%",
             "hipotese", "—", "Calibrar com o histórico de safras e preços do grupo", 2),
    Premissa("Saúde financeira", "Valor de venda das usinas", "saude.py: multiplo_venda", "5× EBITDA",
             "hipotese", "—", "Usar ofertas reais ou laudos de avaliação", 2),
    Premissa("Estruturação", "Ganhos por ação do plano de 12 meses", "estruturacao.py: ACOES", "0,1% a 0,7% da receita",
             "hipotese", "piloto de demonstração", "Medir em usinas pequenas no piloto", 2),
    Premissa("Mercado", "Preços e alcance da linha de reestruturação", "saude.py: PremissasMercadoReestruturacao",
             "R$ 50 mil/mês por grupo; 0,05%/ano sobre dívida monitorada", "hipotese", "dívida/t: Itaú BBA 2025/26",
             "Validar com 3 grupos e 2 credores antes de usar com investidores", 3),
    # --- segurança -------------------------------------------------------------------
    Premissa("Segurança", "Chave mestra e provedor de login", "variáveis SAFRIX_CHAVE_MESTRA e secrets.toml", "—",
             "demonstracao", "—", "Gerar chave própria e configurar o OIDC da instituição", 1),
    Premissa("Segurança", "Retenção de dados", "plataforma.py: retencao_dias", "730 dias",
             "hipotese", "—", "Definir no contrato com a usina (LGPD)", 1),
    # --- 0.9: novas plantas e telas do comprador ----------------------------
    Premissa("Milho", "Rendimentos da usina de milho", "milho.py: UsinaMilho", "420 L/t; DDGS 290 kg/t; óleo 18 kg/t; cavaco 0,30 t/t",
             "hipotese", "valores típicos de mercado", "Trocar pelos dados da usina parceira (MT)", 1),
    Premissa("Milho", "Preços e volatilidades do plano de milho", "milho.py: PrecosMilho e VOL_SEMANAL", "saca R$ 55; vol. 5% a 9% por semana",
             "demonstracao", "—", "Usar séries reais (Imea, Cepea) e ajustar o ModeloPreco", 1),
    Premissa("Milho", "Lastro de CPR da usina de milho", "milho.py: lastro_cpr", "P10 da receita de etanol, 4 semanas, desconto 20%",
             "hipotese", "—", "Validar desconto com credor", 2),
    Premissa("Biometano", "Meta do consórcio na regra paulista", "consorcio.py: META_ARSESP_NM3_DIA", "50 mil Nm³/dia",
             "referencia", "ARSESP (set. 2026), via apresentação principal", "Confirmar na deliberação vigente", 1),
    Premissa("Biometano", "Garantido do consórcio = soma dos P10", "consorcio.py: montar_consorcio", "conservador",
             "hipotese", "—", "Estimar a correlação entre plantas com dados reais", 2),
    Premissa("Polos", "Pagamento ao produtor por Nm³", "polos.py: PremissasPolo.pagamento_produtor_nm3", "R$ 0,80/Nm³",
             "hipotese", "—", "Negociar com a cooperativa do primeiro polo", 1),
    Premissa("Crédito", "Pesos da nota de prontidão", "pacote_credor.py: PESOS", "25/15/20/15/10/15",
             "hipotese", "—", "Validar com 2 credores", 2),
]


def tabela(prioridade: int | None = None):
    import pandas as pd
    df = pd.DataFrame([p.__dict__ for p in PREMISSAS])
    if prioridade is not None:
        df = df[df["prioridade"] == prioridade]
    return df.sort_values(["prioridade", "tema"]).reset_index(drop=True)


def verificar(hoje: str | None = None, dias: int = 120) -> list[str]:
    """Problemas objetivos: regras vencidas, mapeamentos ainda hipotéticos."""
    h = date.fromisoformat(hoje) if hoje else date.today()
    avisos = []
    regras, _ = carregar_regras()
    vencidas = [f"{r.uf}/{r.rota}" for r in regras if (h - date.fromisoformat(r.verificado_em)).days > dias]
    if vencidas:
        avisos.append(f"{len(vencidas)} regra(s) sem verificação há mais de {dias} dias: " + ", ".join(vencidas))
    rotas = json.loads((DADOS / "rotas_combustiveis.json").read_text(encoding="utf-8"))
    idade = (h - date.fromisoformat(rotas["versao"])).days
    if idade > dias:
        avisos.append(f"base de rotas de combustíveis com {idade} dias")
    for arq in sorted(DADOS.glob("mapeamento_*.json")):
        m = json.loads(arq.read_text(encoding="utf-8"))
        if m.get("situacao") == "hipotese":
            avisos.append(f"mapeamento {arq.name} ainda é hipótese")
    return avisos


def markdown() -> str:
    nomes = {1: "Antes do piloto", 2: "Antes do banco e da certificadora", 3: "Antes de escalar"}
    linhas = ["# Premissas do Safrix", "", "Gerado por `safrix premissas --md`. Situação: oficial, referência, "
              "hipótese ou demonstração.", ""]
    df = tabela()
    for p, g in df.groupby("prioridade"):
        linhas += [f"## {p}. {nomes[p]}", "", "| Tema | Premissa | Onde | Valor | Situação | Fonte | O que fazer |",
                   "|---|---|---|---|---|---|---|"]
        for _, r in g.iterrows():
            linhas.append(f"| {r.tema} | {r.nome} | `{r.onde}` | {r.valor} | {r.situacao} | {r.fonte} | {r.acao} |")
        linhas.append("")
    return "\n".join(linhas)
