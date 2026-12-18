# Roteiro de consolidação — o que depende do William

Versão 0.7.2. O código está consolidado: 72 testes, uma interface Streamlit, uma API, configuração única e um inventário de premissas (`safrix premissas`). O que falta não é programação: são **dados, decisões e validações** que só a frente de pesquisa e demanda pode fazer.

## 1. Antes do piloto (prioridade 1)

| # | Ajuste | Onde | Como fechar |
|---|---|---|---|
| 1 | Colunas reais das exportações GAtec e do ERP Senior | `mapeamento_*.json` | Pedir uma exportação de uma safra; corrigir só os JSON e mudar `situacao` para `confirmado` |
| 2 | Capacidades e contratos da usina-piloto | arquivo de configuração (`usina_exemplo.json` como modelo) | Uma reunião com a indústria da usina |
| 3 | Série real de preços semanais | CSV na aba Previsão | Cepea/B3; rodar o backtest e anotar onde o modelo perde |
| 4 | Nota de eficiência (NEEA) do etanol | `Usina.neea_*` | Certificado RenovaBio da usina |
| 5 | Chave mestra, login e retenção | segredos + contrato | Ver `implantacao.md`, fase B |

## 2. Antes do banco e da certificadora (prioridade 2)

| # | Ajuste | Onde | Como fechar |
|---|---|---|---|
| 6 | Calibrar o gêmeo do biodigestor | aba Biometano | 60 a 90 dias de vazão de vinhaça, DQO e metano de uma planta |
| 7 | Fatores de emissão | `medicao.py: FATORES_ACV` | Trocar pelos da RenovaCalc vigente. **Atenção:** com os fatores atuais o exemplo dá 18 gCO2e/MJ, acima da referência oficial do biometano (8,55). Revisar sobretudo o escape de metano (1%) e a alocação do cultivo |
| 8 | Descontos e fator de histórico do lastro | `lastro.py` | Discutir com um banco e uma certificadora; rodar `safrix certificacao` com os valores propostos |
| 9 | Preço do CGOB | `Precos.cgob` | Primeiros negócios registrados |
| 10 | Meta de biometano (0,5% em 2026) e metas de 2027 em diante | base de regras | Acompanhar CNPE e ANP; o monitor de regras ajuda na triagem |

## 3. Antes de escalar (prioridade 3)

| # | Ajuste | Como fechar |
|---|---|---|
| 11 | Preço da assinatura e do uso | Validar com as primeiras usinas e com a Senior |
| 12 | Premissas da projeção para investidores | Revisar com o time antes de cada conversa |
| 13 | Licença e propriedade intelectual | Acordo com UniSENAI, UDESC e parceiros |
| 14 | Banco PostgreSQL e front-end comercial | Contratar engenharia (ver `implantacao.md`, fase C) |

## Pesquisa que sai daqui (artigos)

- Gêmeo digital AM2 calibrado em biodigestor de vinhaça, com volume garantido P10.
- Lastro de CPR por P10 de carteira, com teste de Kupiec em safras reais.
- ACV semanal com medição assinada versus fator anual da certificação.
