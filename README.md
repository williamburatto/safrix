# BioPlan

Otimização de receita, crédito e expansão para usinas de etanol e biogás. Versão 0.9.0 (protótipo).

O BioPlan decide o que a usina produz (açúcar, etanol anidro, etanol hidratado, eletricidade, biometano) e para onde vende o biometano, prevê preços e metano, mede o carbono com leituras assinadas e transforma a produção em lastro para CPR. O mesmo motor avalia novas plantas e novos combustíveis.

## Começar em 2 minutos

```bash
pip install -r requirements.txt && pip install -e .
BIOPLAN_MODO_DEMO=1 streamlit run streamlit_app.py      # app com dados fictícios
python -m pytest -q                                      # 78 testes
bioplan premissas                                        # o que ainda precisa ser confirmado
```

Para publicar no Streamlit Community Cloud ou em contêiner, ver [docs/implantacao.md](docs/implantacao.md). Para subir ao GitHub e trabalhar em equipe: [docs/github_checklist.md](docs/github_checklist.md), [CONTRIBUTING.md](CONTRIBUTING.md) e [docs/guia_equipe.md](docs/guia_equipe.md).

## Organização

```
bioplan/            núcleo em Python puro (sem Streamlit): modelos, otimização, dados, segurança
  dados/            regras regulatórias, rotas de combustíveis, mapeamentos GAtec/Senior
app/bioplan_app.py  interface Streamlit (uma das interfaces possíveis)
bioplan/api.py      API v1 (WSGI) para ERP, parceiros e um front-end comercial futuro
streamlit_app.py    ponto de entrada do Streamlit (local e Streamlit Cloud)
docs/               modelo de dados, protocolo do piloto, premissas, implantação, roteiro
tests/              78 testes automáticos
```

A regra que permite trocar de interface depois: **nenhuma conta mora no app**. Tudo o que o Streamlit faz chama funções de `bioplan/`, e a API expõe as mesmas funções. Um front-end comercial (React, app do ERP da Senior) consome a API sem reescrever o núcleo.

## Módulos

| Módulo | Arquivo | O que faz |
|---|---|---|
| Otimizador semanal | `otimizador.py` | Programação linear: divide o ATR entre açúcar, anidro e hidratado e destina o metano da vinhaça. O CBIO entra no preço do etanol e o CGOB no preço de cada rota. |
| **Plano da safra com estoque** | `horizonte.py` | Liga as semanas pelos tanques. Produz quando o etanol está barato e vende quando sobe, respeitando tanques, expedição e contratos de entrega mínima. Mostra o valor da tancagem. |
| Sinais de investimento | `otimizador.py` | Valor-sombra de cada capacidade: quanto rende uma unidade a mais. |
| Valor da flexibilidade | `otimizador.py` | Replanejamento semanal contra plano fixo, em centenas de cenários. |
| Rotas regulatórias | `regulatorio.py` + `dados/regras_regulatorias.json` | Regras por estado e rota, com norma, fonte e data. |
| Preço das barreiras | `otimizador.py` | Quanto a usina deixa de ganhar por cada rota sem regra confirmada. |
| Planejador nacional | `expansao.py` | VPL, TIR e custo nivelado por local candidato e rota; projetos travados só por regra. |
| **Sensibilidade** | `sensibilidade.py` | Gráfico de tornado: quais premissas mais mexem no VPL de um projeto. |
| Dossiê bancável | `bancavel.py` | Caixa e dívida ano a ano, ICSD, chance de inadimplência, dívida máxima, efeito do CGOB. |
| Integridade dos atributos | `integridade.py` | Bloqueia dupla contagem antes da emissão. |
| **Configuração validada** | `configuracao.py` | Lê a usina, preços, custos e tanques de um arquivo JSON e recusa chaves desconhecidas, valores negativos, frações acima de 1, UF inválida e combinações incoerentes. |
| **Rastreabilidade** | `auditoria.py` | Versão do BioPlan, versão das regras e impressão digital (SHA-256) das entradas em cada resultado; alerta de regras verificadas há mais de 180 dias. |
| **Países da América Latina** | `paises.py` + `dados/paises.json` | Perfis de Brasil, Colômbia, Chile, México, Argentina e Peru: moeda, câmbio, regulação do biometano, instrumentos de carbono, com fonte. Compara o mesmo projeto em cada país, calcula o preço do gás que zera o VPL e dá uma nota de prontidão regulatória. Não soma certificado e crédito de carbono do mesmo m³. |
| **Polos de produtores pequenos** | `polos.py` | Programação linear inteira: onde abrir centrais de purificação, de que porte, e quais granjas ligar a cada uma, pagando cada produtor por Nm³. Mostra a renda paga aos produtores. |
| **Carteira de expansão** | `carteira.py` | Escolhe quais projetos fazer e em que ano, com orçamento anual, teto por país e o ano em que a regra de cada país fica pronta. |
| **Risco cambial** | `bancavel.py` | Compara dívida em moeda local com dívida em dólar (juro menor, risco de câmbio). |
| **Mapas** | `geo.py` | Distâncias por coordenadas, infraestrutura mais próxima e exportação em GeoJSON (QGIS, Kepler, mapas web). |
| Relatório | `relatorio.py` | Relatório HTML com todos os módulos. |
| **Modelo de Dados da Usina** | `modelo.py` | Formato único (unidade, moagem, produção, preço, contrato, fornecedor) com unidade, origem e marcação de dado pessoal em cada campo. Gera `docs/modelo_dados_usina.md` e o JSON Schema. |
| **Conectores GAtec e ERP Senior** | `conectores.py` + `dados/mapeamentos/` | Lê relatórios exportados (CSV, JSON, Excel) ou uma API REST com token e paginação. Mapeamento em JSON: coluna da origem → campo do MDU, conversão de unidades, datas e números no padrão brasileiro, soma diária → semanal, validação e nota de qualidade. |
| **Plataforma em nuvem** | `plataforma.py` | Vários clientes isolados, papéis (admin, analista, leitor), criptografia em repouso (Fernet), retenção por prazo e trilha de auditoria encadeada por hash, protegida contra alteração. |
| **Login integrado** | `acesso.py` | OIDC (Entra ID, Google Workspace ou outro): confere assinatura, emissor, público e validade do token; liga o e-mail ao cliente. |
| **LGPD** | `lgpd.py` | Minimização e pseudonimização na entrada (HMAC por cliente), localizar e eliminar dados do titular, rascunho do registro das operações (art. 37). |
| **Piloto sombra** | `piloto.py` | Ganho medido semana a semana contra a decisão real da usina, sem olhar o futuro, com intervalo de confiança e teto com preço perfeito. |
| **App Streamlit** | `app/bioplan_app.py` | Login, carga das exportações, plano da semana (com exportação ao ERP), piloto sombra, lastro para CPR, LGPD e auditoria. |
| **Lastro para CPR** | `lastro.py` | A metodologia em código: P10 da carteira em safras simuladas, desconto por ativo, limite com fator de histórico e nota de risco, quatro testes de estresse, registro único dos lotes (previsto → gerado → comprometido → entregue) e calibração previsão x realizado. |
| **Benchmark entre usinas** | `benchmark.py` | Comparação com outras usinas só com consentimento, contribuinte por código, mínimo de 5 usinas por grupo, só medianas e quartis; revogar apaga. |
| **Parceiros** | `parceiros.py` | Clientes indicados por parceiro (ex.: Senior), uso faturável medido pela trilha, relatório mensal de repasse e plano exportado no formato de colunas do ERP. |
| **Novas rotas de combustível** | `rotas.py` + `dados/rotas_combustiveis.json` | SAF por ATJ (etanol 1G e 2G), E2G, captura de CO2 (BECCS), bio-metanol e e-metanol, avaliados em cada mercado (Brasil, UE, EUA, Japão, Índia, navegação, remoção voluntária): elegibilidade, VPL, TIR, preço de equilíbrio, probabilidade de VPL positivo, ganho por tonelada de cana e radar de regras com data e fonte. |
| **Previsão de preços** | `previsao.py` | Modelo sazonal + AR(1) por produto, quantis P10/P50/P90, backtest contra o método ingênuo (o modelo só é usado onde ganha) e plano robusto ao risco (média menos penalidade pelo pior 10%, CVaR). |
| **Gêmeo digital do biodigestor** | `biodigestor.py` | Modelo AM2 de duas etapas, calibração com as medições da planta, previsão de metano com faixa, volume garantido com 90% de chance e alerta de acidificação. |
| **Medição assinada e ACV dinâmica** | `medicao.py` | Leituras assinadas (Ed25519) e encadeadas por hash: detecta alteração, leitura apagada, chave errada e lacuna de tempo. Intensidade de carbono por semana a partir das leituras válidas. |
| **Monitor de regras** | `monitor_regras.py` | Triagem de atos normativos: número, órgão, data, estado, temas, termos de mudança; cruza com a base de regras e prioriza alertas para revisão humana. Ponto de encaixe para modelo de linguagem em `Extrator`. |
| **Pacote para a certificadora** | `certificacao.py` | Backtest de cobertura do P10 do lastro, teste de Kupiec e relatório em Markdown para o dossiê. |
| **Modelo de negócio** | `investidor.py` | Projeção 2027–2032, mercado (TAM/SAM/SOM), unit economics e rodada sugerida. |
| **API v1** | `api.py` | Servidor WSGI com login OIDC: plano da semana, piloto, lastro, exportação ao ERP e o contrato da API. Só biblioteca padrão. |

## Comandos

| Comando | O que faz |
|---|---|
| `bioplan saude [--selic 0.12 --divida 15000]` | Gargalos financeiros de um grupo, termômetro de crise e caminho de volta ao limite |
| `bioplan estruturacao [--respostas arq.json]` | Diagnóstico de maturidade e plano de 12 meses para usinas pequenas |
| `bioplan premissas [--md arquivo]` | Lista premissas por prioridade e avisa regras vencidas e mapeamentos ainda hipotéticos |
| `bioplan previsao` | Previsão de 4 semanas com backtest e plano robusto ao risco |
| `bioplan biodigestor --medicoes arq.csv` | Calibra o gêmeo do biodigestor e dá o volume garantido |
| `bioplan medicao --leituras arq.json` | Verifica leituras assinadas e calcula a intensidade de carbono |
| `bioplan monitor --textos arq.txt` | Triagem de atos normativos |
| `bioplan certificacao` | Teste de cobertura do lastro para a certificadora |
| `bioplan piloto`, `lastro`, `rotas`, `modelo` | Piloto sombra, dossiê de lastro, novos combustíveis, modelo de dados |

## O que é real e o que é hipótese

- **Fatores reais:**
  - fatores de conversão do ATR (Consecana-SP);
  - 1 CGOB = 100 m³ (Resolução ANP 996/2026);
  - fórmula do CBIO.
- **Regras:** as linhas da base regulatória têm fonte e data. Os estados sem regra levantada aparecem como "a verificar", e isso não significa que a rota seja proibida.
- **Hipóteses de demonstração:**
  - preços, custos, capacidades e tanques;
  - o rendimento de metano da vinhaça;
  - o preço do CGOB;
  - os fatores de emissão;
  - a trajetória sazonal de preços;
  - os locais candidatos, as granjas e os locais de polo, que são fictícios;
  - na América Latina, o câmbio, o preço do gás industrial, o preço dos créditos, a taxa de desconto e o fator de custo de cada país;
  - a fração de metano evitado por substrato.

Lista completa e atualizável: `bioplan premissas` e [docs/premissas.md](docs/premissas.md).

## Próximos passos

Ver [docs/roteiro_consolidacao.md](docs/roteiro_consolidacao.md). Histórico de versões em [CHANGELOG.md](CHANGELOG.md).
