# Safrix

Decisão, prova e crédito para usinas de bioenergia: cana, milho, biogás e biometano. Versão 0.9.1 (protótipo).

O Safrix decide o que a usina produz e para onde vende (açúcar, etanol anidro e hidratado, DDGS, eletricidade, biometano), prevê preços e metano, mede o carbono com leituras assinadas e transforma a produção em lastro para CPR que o credor confere sozinho. O mesmo motor avalia novas plantas, consórcios de biometano, polos de granjas e novos combustíveis.

## Como subir no GitHub e rodar no Streamlit

Todos os arquivos ficam **num nível só, sem pastas**, para enviar tudo de uma vez pelo navegador.

1. **GitHub:** crie um repositório (privado, se preferir) → **Add file → Upload files** → arraste todos os arquivos do zip → **Commit changes**. São menos de 100 arquivos, o limite do GitHub por envio.
   - O `.gitignore` começa com ponto e pode ficar escondido no seu computador (no Mac, `Cmd + Shift + .` mostra os arquivos ocultos). Envie-o também: ele impede que segredos e bancos de dados subam por engano.
2. **Streamlit Community Cloud** (share.streamlit.io): **Create app** → escolha o repositório → arquivo principal `streamlit_app.py` → em **Advanced settings** escolha Python 3.12 e cole em **Secrets**:
   ```toml
   SAFRIX_AMBIENTE = "demonstracao"
   SAFRIX_MODO_DEMO = "1"
   ```
   → **Deploy**. Cada envio novo ao GitHub atualiza o app sozinho.
3. Se faltar algum arquivo, o próprio app diz qual. No computador, `python safrix_cli.py verificar` faz a mesma conferência.

Opcional, criado depois pelo próprio GitHub (**Add file → Create new file**; ao digitar o nome com barras, o GitHub cria as pastas):
- `.streamlit/config.toml` com as cores do Safrix:
  ```toml
  [theme]
  base = "light"
  primaryColor = "#2F7D5B"
  backgroundColor = "#F5F4EE"
  secondaryBackgroundColor = "#E4EEE8"
  textColor = "#14231D"

  [browser]
  gatherUsageStats = false
  ```
- `.github/workflows/testes.yml` com o conteúdo de `ci_testes.yml`, para o GitHub rodar os testes a cada envio.

## Rodar no seu computador

```bash
pip install -r requirements.txt pytest
SAFRIX_MODO_DEMO=1 streamlit run streamlit_app.py     # no Windows: set SAFRIX_MODO_DEMO=1 e depois streamlit run streamlit_app.py
python -m pytest -q                                     # 98 testes
python safrix_cli.py premissas                          # o que ainda precisa ser confirmado
```

Para piloto e versão comercial (login, chave de criptografia, Docker), ver [implantacao.md](implantacao.md). Para trabalhar em equipe: [github_checklist.md](github_checklist.md), [CONTRIBUTING.md](CONTRIBUTING.md) e [guia_equipe.md](guia_equipe.md).

## Organização dos arquivos

| Arquivos | O que são |
|---|---|
| `streamlit_app.py` | Ponto de entrada do Streamlit (local e Cloud) |
| `safrix_app.py`, `safrix_telas.py` | Interface Streamlit: 14 abas, incluindo as **Telas do comprador** |
| `safrix.py` | Versão do Safrix; `from safrix import milho` carrega `safrix_milho.py` |
| `safrix_*.py` | Núcleo em Python puro (sem Streamlit): modelos, otimização, medição, crédito, segurança |
| `safrix_api.py`, `safrix_wsgi.py` | API v1 para ERP, parceiros e um front-end comercial futuro |
| `*.json` | Textos do app, regras regulatórias, rotas de combustíveis, países e mapeamentos GAtec/Senior (`mapeamento_*.json`) |
| `*_exemplo.csv`, `usina_exemplo.json` | Exemplos de entrada |
| `test_*.py` | 98 testes automáticos |
| `*.md` | Documentação: implantação, premissas, protocolo do piloto, guia da equipe, melhorias da 0.9 |

A regra que permite trocar de interface depois: **nenhuma conta mora no app**. Tudo o que o Streamlit faz chama funções dos módulos `safrix_*`, e a API expõe as mesmas funções.

## Módulos

| Módulo | Arquivo | O que faz |
|---|---|---|
| Otimizador semanal | `safrix_otimizador.py` | Programação linear: divide o ATR entre açúcar, anidro e hidratado e destina o metano da vinhaça. O CBIO entra no preço do etanol e o CGOB no preço de cada rota. |
| **Plano da safra com estoque** | `safrix_horizonte.py` | Liga as semanas pelos tanques. Produz quando o etanol está barato e vende quando sobe, respeitando tanques, expedição e contratos de entrega mínima. Mostra o valor da tancagem. |
| Sinais de investimento | `safrix_otimizador.py` | Valor-sombra de cada capacidade: quanto rende uma unidade a mais. |
| Valor da flexibilidade | `safrix_otimizador.py` | Replanejamento semanal contra plano fixo, em centenas de cenários. |
| Rotas regulatórias | `safrix_regulatorio.py` + `regras_regulatorias.json` | Regras por estado e rota, com norma, fonte e data. |
| Preço das barreiras | `safrix_otimizador.py` | Quanto a usina deixa de ganhar por cada rota sem regra confirmada. |
| Planejador nacional | `safrix_expansao.py` | VPL, TIR e custo nivelado por local candidato e rota; projetos travados só por regra. |
| **Sensibilidade** | `safrix_sensibilidade.py` | Gráfico de tornado: quais premissas mais mexem no VPL de um projeto. |
| Dossiê bancável | `safrix_bancavel.py` | Caixa e dívida ano a ano, ICSD, chance de inadimplência, dívida máxima, efeito do CGOB. |
| Integridade dos atributos | `safrix_integridade.py` | Bloqueia dupla contagem antes da emissão. |
| **Configuração validada** | `safrix_configuracao.py` | Lê a usina, preços, custos e tanques de um arquivo JSON e recusa chaves desconhecidas, valores negativos, frações acima de 1, UF inválida e combinações incoerentes. |
| **Rastreabilidade** | `safrix_auditoria.py` | Versão do Safrix, versão das regras e impressão digital (SHA-256) das entradas em cada resultado; alerta de regras verificadas há mais de 180 dias. |
| **Países da América Latina** | `safrix_paises.py` + `paises.json` | Perfis de Brasil, Colômbia, Chile, México, Argentina e Peru: moeda, câmbio, regulação do biometano, instrumentos de carbono, com fonte. Compara o mesmo projeto em cada país, calcula o preço do gás que zera o VPL e dá uma nota de prontidão regulatória. Não soma certificado e crédito de carbono do mesmo m³. |
| **Polos de produtores pequenos** | `safrix_polos.py` | Programação linear inteira: onde abrir centrais de purificação, de que porte, e quais granjas ligar a cada uma, pagando cada produtor por Nm³. Mostra a renda paga aos produtores. |
| **Carteira de expansão** | `safrix_carteira.py` | Escolhe quais projetos fazer e em que ano, com orçamento anual, teto por país e o ano em que a regra de cada país fica pronta. |
| **Risco cambial** | `safrix_bancavel.py` | Compara dívida em moeda local com dívida em dólar (juro menor, risco de câmbio). |
| **Mapas** | `safrix_geo.py` | Distâncias por coordenadas, infraestrutura mais próxima e exportação em GeoJSON (QGIS, Kepler, mapas web). |
| Relatório | `safrix_relatorio.py` | Relatório HTML com todos os módulos. |
| **Modelo de Dados da Usina** | `safrix_modelo.py` | Formato único (unidade, moagem, produção, preço, contrato, fornecedor) com unidade, origem e marcação de dado pessoal em cada campo. Gera `modelo_dados_usina.md` e o JSON Schema. |
| **Conectores GAtec e ERP Senior** | `safrix_conectores.py` + `mapeamento_` | Lê relatórios exportados (CSV, JSON, Excel) ou uma API REST com token e paginação. Mapeamento em JSON: coluna da origem → campo do MDU, conversão de unidades, datas e números no padrão brasileiro, soma diária → semanal, validação e nota de qualidade. |
| **Plataforma em nuvem** | `safrix_plataforma.py` | Vários clientes isolados, papéis (admin, analista, leitor), criptografia em repouso (Fernet), retenção por prazo e trilha de auditoria encadeada por hash, protegida contra alteração. |
| **Login integrado** | `safrix_acesso.py` | OIDC (Entra ID, Google Workspace ou outro): confere assinatura, emissor, público e validade do token; liga o e-mail ao cliente. |
| **LGPD** | `safrix_lgpd.py` | Minimização e pseudonimização na entrada (HMAC por cliente), localizar e eliminar dados do titular, rascunho do registro das operações (art. 37). |
| **Piloto sombra** | `safrix_piloto.py` | Ganho medido semana a semana contra a decisão real da usina, sem olhar o futuro, com intervalo de confiança e teto com preço perfeito. |
| **App Streamlit** | `safrix_app.py` | Login, carga das exportações, plano da semana (com exportação ao ERP), piloto sombra, lastro para CPR, LGPD e auditoria. |
| **Lastro para CPR** | `safrix_lastro.py` | A metodologia em código: P10 da carteira em safras simuladas, desconto por ativo, limite com fator de histórico e nota de risco, quatro testes de estresse, registro único dos lotes (previsto → gerado → comprometido → entregue) e calibração previsão x realizado. |
| **Benchmark entre usinas** | `safrix_benchmark.py` | Comparação com outras usinas só com consentimento, contribuinte por código, mínimo de 5 usinas por grupo, só medianas e quartis; revogar apaga. |
| **Parceiros** | `safrix_parceiros.py` | Clientes indicados por parceiro (ex.: Senior), uso faturável medido pela trilha, relatório mensal de repasse e plano exportado no formato de colunas do ERP. |
| **Novas rotas de combustível** | `safrix_rotas.py` + `rotas_combustiveis.json` | SAF por ATJ (etanol 1G e 2G), E2G, captura de CO2 (BECCS), bio-metanol e e-metanol, avaliados em cada mercado (Brasil, UE, EUA, Japão, Índia, navegação, remoção voluntária): elegibilidade, VPL, TIR, preço de equilíbrio, probabilidade de VPL positivo, ganho por tonelada de cana e radar de regras com data e fonte. |
| **Previsão de preços** | `safrix_previsao.py` | Modelo sazonal + AR(1) por produto, quantis P10/P50/P90, backtest contra o método ingênuo (o modelo só é usado onde ganha) e plano robusto ao risco (média menos penalidade pelo pior 10%, CVaR). |
| **Gêmeo digital do biodigestor** | `safrix_biodigestor.py` | Modelo AM2 de duas etapas, calibração com as medições da planta, previsão de metano com faixa, volume garantido com 90% de chance e alerta de acidificação. |
| **Medição assinada e ACV dinâmica** | `safrix_medicao.py` | Leituras assinadas (Ed25519) e encadeadas por hash: detecta alteração, leitura apagada, chave errada e lacuna de tempo. Intensidade de carbono por semana a partir das leituras válidas. |
| **Monitor de regras** | `safrix_monitor_regras.py` | Triagem de atos normativos: número, órgão, data, estado, temas, termos de mudança; cruza com a base de regras e prioriza alertas para revisão humana. Ponto de encaixe para modelo de linguagem em `Extrator`. |
| **Pacote para a certificadora** | `safrix_certificacao.py` | Backtest de cobertura do P10 do lastro, teste de Kupiec e relatório em Markdown para o dossiê. |
| **Modelo de negócio** | `safrix_investidor.py` | Projeção 2027–2032, mercado (TAM/SAM/SOM), unit economics e rodada sugerida. |
| **API v1** | `safrix_api.py` | Servidor WSGI com login OIDC: plano da semana, piloto, lastro, exportação ao ERP e o contrato da API. Só biblioteca padrão. |
| **Usina de etanol de milho** | `safrix_milho.py` | Plano da semana (moagem, anidro e hidratado, DDGS, óleo), margem P10–P90 em 300 cenários de preço, hora de comprar milho, alerta de cavaco da caldeira e lastro para CPR. |
| **Consórcio de biometano** | `safrix_consorcio.py` | Faixa de metano de cada planta pelo gêmeo do biodigestor, menor grupo que atinge a meta da regra paulista e proposta para a distribuidora. |
| **Polo de granjas** | `safrix_polo_granjas.py` | Ganho mensal por granja, mapa do polo e passos até o pedido de crédito. |
| **Pacote do credor** | `safrix_pacote_credor.py` | Relatório de lastro em JSON assinado, nota de prontidão e verificação pelo próprio credor (assinatura e leituras). |
| **Conferência dos arquivos** | `safrix_instalacao.py` | Lista o que precisa estar no repositório; o app e `python safrix_cli.py verificar` avisam o que falta. |

## Comandos

| Comando | O que faz |
|---|---|
| `python safrix_cli.py verificar` | Confere se todos os arquivos chegaram ao repositório |
| `python safrix_cli.py saude [--selic 0.12 --divida 15000]` | Gargalos financeiros de um grupo, termômetro de crise e caminho de volta ao limite |
| `python safrix_cli.py estruturacao [--respostas arq.json]` | Diagnóstico de maturidade e plano de 12 meses para usinas pequenas |
| `python safrix_cli.py premissas [--md arquivo]` | Lista premissas por prioridade e avisa regras vencidas e mapeamentos ainda hipotéticos |
| `python safrix_cli.py previsao` | Previsão de 4 semanas com backtest e plano robusto ao risco |
| `python safrix_cli.py biodigestor --medicoes arq.csv` | Calibra o gêmeo do biodigestor e dá o volume garantido |
| `python safrix_cli.py medicao --leituras arq.json` | Verifica leituras assinadas e calcula a intensidade de carbono |
| `python safrix_cli.py monitor --textos arq.txt` | Triagem de atos normativos |
| `python safrix_cli.py certificacao` | Teste de cobertura do lastro para a certificadora |
| `python safrix_cli.py piloto` (e `lastro`, `rotas`, `modelo`) | Piloto sombra, dossiê de lastro, novos combustíveis, modelo de dados |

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

Lista completa e atualizável: `python safrix_cli.py premissas` e [premissas.md](premissas.md).

## Próximos passos

Ver [roteiro_consolidacao.md](roteiro_consolidacao.md). Histórico de versões em [CHANGELOG.md](CHANGELOG.md).
