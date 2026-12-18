# Premissas do Safrix

Gerado por `safrix premissas --md`. Situação: oficial, referência, hipótese ou demonstração.

## 1. Antes do piloto

| Tema | Premissa | Onde | Valor | Situação | Fonte | O que fazer |
|---|---|---|---|---|---|---|
| Carbono | NEEA do etanol | `parametros.py: Usina.neea_*` | 60 g/MJ | demonstracao | — | Usar a nota do certificado RenovaBio da usina |
| Dados | Colunas das exportações GAtec | `mapeamento_gatec_exportacao.json` | nomes supostos | hipotese | — | Pedir à GAtec/Senior uma exportação real e corrigir só este arquivo |
| Dados | Colunas do ERP Senior | `mapeamento_senior_erp_exportacao.json` | nomes supostos | hipotese | — | Idem, com os relatórios de apontamento e faturamento |
| Dados | Capacidades da usina (Usina) | `parametros.py: Usina` | usina de exemplo de 120 mil t/semana | demonstracao | — | Preencher com a usina do piloto (arquivo de configuração JSON) |
| Preços | Preços padrão (Precos) | `parametros.py: Precos` | hidratado R$ 2.680/m³ etc. | referencia | Cepea, jul./2026 | Trocar por série semanal real (CSV) no piloto |
| Preços | Modelo de previsão | `previsao.py` | sazonal + AR(1) | referencia | backtest próprio | Rodar o backtest com a série real; usar o ingênuo onde perder |
| Regras | Base regulatória por UF | `regras_regulatorias.json` | 12 regras | oficial | normas citadas em cada regra | Reverificar a cada 120 dias (monitor avisa) |
| Segurança | Chave mestra e provedor de login | `variáveis SAFRIX_CHAVE_MESTRA e secrets.toml` | — | demonstracao | — | Gerar chave própria e configurar o OIDC da instituição |
| Segurança | Retenção de dados | `plataforma.py: retencao_dias` | 730 dias | hipotese | — | Definir no contrato com a usina (LGPD) |

## 2. Antes do banco e da certificadora

| Tema | Premissa | Onde | Valor | Situação | Fonte | O que fazer |
|---|---|---|---|---|---|---|
| Biometano | Parâmetros do AM2 | `biodigestor.py: ParametrosAM2` | μ1, μ2, k6 da literatura | referencia | Bernard et al., 2001 | Calibrar com 60–90 dias de medição de uma planta |
| Biometano | DQO da vinhaça | `biodigestor.py: Planta.s1_entrada` | 25 g/L | referencia | faixa típica | Medir na usina (varia com o mix e a safra) |
| Biometano | CH4 por m³ de etanol | `parametros.py: Usina.ch4_nm3_por_m3_etanol` | 60 Nm³ | referencia | literatura | Substituir pelo resultado do gêmeo calibrado |
| Carbono | Demais fatores de emissão | `medicao.py: FATORES_ACV` | rede, diesel, cultivo | referencia | valores típicos | Trocar pelos da RenovaCalc vigente |
| Estruturação | Ganhos por ação do plano de 12 meses | `estruturacao.py: ACOES` | 0,1% a 0,7% da receita | hipotese | piloto de demonstração | Medir em usinas pequenas no piloto |
| Lastro | Descontos por ativo | `lastro.py: DESCONTOS` | etanol 22,5% … CGOB 60% | hipotese | — | Discutir com banco e certificadora; testar com certificacao.py |
| Lastro | Fator de histórico | `lastro.py: fator_historico` | 0,5 a 0,8 | hipotese | — | Calibrar com safras reais registradas |
| Lastro | Volatilidades dos choques | `lastro.py: choques_padrao` | por ativo | referencia | séries de preço | Reestimar com a série real de preços e produção |
| Preços | Preço do CGOB | `parametros.py: Precos.cgob` | R$ 60 | hipotese | mercado em formação | Atualizar com os primeiros negócios registrados |
| Regras | Meta de biometano no gás natural | `monitor de regras` | 0,5% em 2026 | oficial | Resolução CNPE nº 4/2026; ANP 995 e 996/2026 | Acompanhar metas plurianuais de 2027 |
| Saúde financeira | Limite de alavancagem e custo de capital | `saude.py: Grupo` | 3,5× e 14% a.a. | referencia | prática de mercado | Usar os limites dos contratos de dívida (covenants) do grupo |
| Saúde financeira | Choques do termômetro de crise | `saude.py: Choques` | seca 20%/ano, preço ±12%, hedge 50% | hipotese | — | Calibrar com o histórico de safras e preços do grupo |
| Saúde financeira | Valor de venda das usinas | `saude.py: multiplo_venda` | 5× EBITDA | hipotese | — | Usar ofertas reais ou laudos de avaliação |

## 3. Antes de escalar

| Tema | Premissa | Onde | Valor | Situação | Fonte | O que fazer |
|---|---|---|---|---|---|---|
| Carbono | IC de referência do biometano | `medicao.py: FATORES_ACV` | 8,55 gCO2e/MJ | oficial | Resolução CNPE nº 4/2026 | Conferir a cada nova resolução |
| Carbono | IC do GNV fóssil (comparador) | `medicao.py: FATORES_ACV` | 76,85 gCO2e/MJ | oficial | Resolução CNPE nº 4/2026 | Conferir a cada nova resolução |
| Mercado | Preços e alcance da linha de reestruturação | `saude.py: PremissasMercadoReestruturacao` | R$ 50 mil/mês por grupo; 0,05%/ano sobre dívida monitorada | hipotese | dívida/t: Itaú BBA 2025/26 | Validar com 3 grupos e 2 credores antes de usar com investidores |
| Negócio | Assinatura e preço por uso | `parceiros.py` | R$ 40 mil/usina/mês | hipotese | — | Validar com as primeiras usinas e com a Senior |
| Negócio | Premissas da projeção | `investidor.py: PremissasNegocio` | usinas/ano, equipe, churn | hipotese | — | Revisar com o time antes de cada conversa com investidor |
| Regras | Rotas e mercados de combustíveis | `rotas_combustiveis.json` | 8 mercados | oficial | normas citadas em cada mercado | Reverificar a cada 120 dias (radar avisa) |
