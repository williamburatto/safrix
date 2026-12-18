# Histórico de versões

## 0.9.1 — novo nome: Safrix, e todos os arquivos num nível só (dez./2026)

- **Novo nome:** BioPlan passa a se chamar **Safrix** no app, na documentação, nos comandos e nas variáveis de ambiente (`SAFRIX_MODO_DEMO`, `SAFRIX_CHAVE_MESTRA` etc.).
- **Sem pastas:** todos os arquivos ficam na raiz, para enviar tudo de uma vez pelo navegador do GitHub. Os módulos têm o prefixo `safrix_` (ex.: `safrix_milho.py`), os mapeamentos o prefixo `mapeamento_`, e `from safrix import milho` continua funcionando.
- **Conferência da instalação** (`safrix_instalacao.py`): se faltar um arquivo no repositório, o app diz qual em vez de quebrar; `python safrix_cli.py verificar` faz o mesmo no computador.
- Tema do Streamlit e testes automáticos do GitHub viraram passos opcionais (exigem pastas que o GitHub cria pelo próprio site); instruções no README e em `ci_testes.yml`.
- Docker sem instalação do pacote (roda direto dos arquivos). 98 testes.

## 0.9.0 — telas do comprador e plantas além da cana (dez./2026)

- **Usina de etanol de milho** (`milho.py`): plano da semana por programação linear (moagem, anidro e hidratado, DDGS e óleo), margem em faixa P10–P90 refazendo o plano em 300 cenários de preço, hora de comprar milho (modelo sazonal com reversão à média), alerta de estoque de cavaco da caldeira e lastro para CPR.
- **Consórcio de biometano** (`consorcio.py`): faixa de metano de cada planta pelo gêmeo do biodigestor, menor grupo que atinge a meta da regra paulista (programação inteira) e proposta para a chamada pública da distribuidora, com compromisso no P10.
- **Polo de granjas** (`polo_granjas.py`): ganho mensal por granja, mapa do polo e passos em ordem até o pedido de crédito, com nota de prontidão.
- **Pacote do credor** (`pacote_credor.py`): JSON assinado pela empresa com medição, lastro testado, carbono e nota de prontidão; `verificar_pacote` deixa o banco conferir sozinho a assinatura e as leituras (qualquer alteração aparece).
- App: nova aba **Telas do comprador** com as quatro telas da apresentação, ajuda e termos novos no glossário. Sete premissas novas no inventário. 93 testes.

## 0.8.0 — gargalos de grandes grupos e estruturação de usinas pequenas (dez./2026)

- **Saúde do grupo** (`saude.py`, aba e `safrix saude`): raio-X da estrutura de capital (dívida/EBITDA, juros/EBITDA, fluxo livre, cobertura da dívida, meses de caixa), valor criado por usina contra o custo de capital, gargalos em português, termômetro de crise (juros, seca/incêndio e preço juntos), venda de usinas que destrói menos valor (otimização inteira, com teto para preservar o núcleo), investimento de expansão que o balanço aguenta e trajetória de 3 anos para quatro estratégias.
- **Estruturação** (`estruturacao.py`, aba e `safrix estruturacao`): 21 perguntas em 7 dimensões, nível de maturidade, plano de 12 meses que começa pelo que destrava o resto, prontidão para crédito com lastro.
- Novos termos no glossário (alavancagem, EBITDA, custo de capital) e premissas novas no inventário. 78 testes.

## 0.7.2 — pronto para a equipe (dez./2026)

- Aba **Comece aqui** com tour e glossário pesquisável; quadro **Como ler esta tela** em todas as abas.
- Tour, glossário e ajuda em `textos_app.json`, editáveis pelo GitHub sem programar; os testes validam o arquivo.
- **Registro de decisão** no plano da semana (seguir ou ajustar, com motivo) e nova aba **Adoção** com os indicadores.
- Estabilidade: cada aba isolada (um erro não derruba o app), cache nas contas pesadas (backtest e certificação).
- Kit do GitHub: testes automáticos (Python 3.11 e 3.12), Dependabot, modelos de issue e pull request em português, CODEOWNERS de exemplo, CONTRIBUTING, licença restrita provisória, guia da equipe e checklist do GitHub. 72 testes.

## 0.7.1 — consolidação (dez./2026)

- Inventário único das premissas (`premissas.py`, `safrix premissas`, `premissas.md`), com prioridade e o que fazer em cada uma.
- Pronto para o Streamlit Community Cloud: `streamlit_app.py` na raiz, `requirements.txt`, `.streamlit/config.toml` e exemplo de segredos.
- Configuração num lugar só (`config.py`): seguro por padrão; demonstração só quando pedida; sem chave mestra o app não abre com dados reais.
- Caminho comercial: `Dockerfile`, `docker-compose.yml` (app + API), `safrix.wsgi` para gunicorn e rota `/saude` sem token.
- App reorganizado por tarefa (9 abas): previsão, biometano e carbono, lastro e certificação, regras e premissas; o usuário pode enviar CSV real de preços e de medições.
- ACV compara com as referências oficiais da Resolução CNPE nº 4/2026 (biometano 8,55 e GNV 76,85 gCO2e/MJ).
- Limpeza: imports sem uso, arquivos gerados fora do pacote, `.gitignore`. 69 testes.

## 0.7

Os itens que estavam "a desenvolver" na apresentação:

- `safrix previsao`: previsão de 4 semanas com backtest; no exemplo o modelo ganha do ingênuo em anidro, hidratado e CBIO e perde no açúcar (lá o sistema avisa para usar o ingênuo). Plano robusto ao risco.
- `safrix biodigestor`: calibra o AM2 com as medições (erro médio ~2,5% nos dados de exemplo) e diz quanto metano a planta entrega com 90% de chance.
- `safrix medicao`: verifica leituras assinadas; no exemplo, a semana de vazamento aparece com intensidade de carbono quase dobrada (35 contra 18 gCO2e/MJ).
- `safrix monitor`: prioriza atos novos que tocam rotas usadas pelo otimizador e avisa regras sem verificação há mais de 120 dias.
- `safrix certificacao`: 200 safras fora da amostra, 13% abaixo do lastro (esperado 10%), modelo não rejeitado (p = 0,17).
- Aba "Previsão, biodigestor e medição" no app. 65 testes.

Limites: parâmetros do AM2 e fatores de ACV são de referência; recalibrar com a planta e com a RenovaCalc vigente. O monitor usa regras explícitas, não IA generativa.

## 0.6

- **Novas rotas de combustível:** o Safrix compara o que a usina ganha hoje com o que ganharia transformando parte do etanol, do bagaço, do CO2 ou do biometano em SAF, metanol ou crédito de remoção, mercado a mercado.
- **Radar internacional:** cada mercado tem regra, fonte e data, e informação com mais de 120 dias é marcada para revisão. A elegibilidade muda tudo:
  - a UE não aceita SAF de etanol de cana 1G;
  - o 45Z dos EUA não aceita etanol brasileiro desde 2026;
  - o bagaço (2G) abre a porta europeia.
- **Na demonstração**, com premissas de trabalho:
  - bio-metanol para navios e captura de CO2 vendida como remoção têm VPL positivo;
  - SAF por ATJ só vira com preço perto de R$ 14 mil/t, ou cerca de € 2.290/t, acima da referência europeia de 2025.

## 0.5

O foco é o que a Senior não consegue copiar e o que torna a parceria fácil.

- **Difícil de copiar:**
  - o registro de lastro e a calibração previsão x realizado, que só crescem uma safra por ano;
  - o benchmark entre usinas de qualquer ERP, que exige uma parte neutra com consentimento;
  - a metodologia de lastro, que pode ser validada e citada em operações de crédito.
- **Fácil de integrar:**
  - API v1 estável, com login corporativo;
  - o plano volta ao ERP no formato de colunas dele;
  - medição de uso e relatório de repasse ao parceiro.
- **Lastro:** o P10 é tomado sobre a carteira de ativos, e não ativo por ativo, porque a usina troca açúcar por etanol conforme o preço. Na demonstração, o CBIO responde por menos de 1% do lastro.

## 0.4

- **Conectores e modelo de dados:** o Safrix lê os dados da GAtec e do ERP Senior por relatórios exportados, sem integração técnica, ou por API. Os nomes de colunas dos mapeamentos são hipóteses a confirmar com a Senior; quando chegarem os nomes reais, muda só o JSON.
- **Nuvem para vários clientes:** isolamento por cliente, papéis, login corporativo (OIDC), criptografia em repouso e trilha de auditoria encadeada.
- **LGPD:** o nome do fornecedor não é guardado; CPF/CNPJ e cliente de contrato viram código; direitos do titular e retenção.
- **Piloto sombra:** mede o ganho com os dados da própria usina. Na demonstração fictícia de 30 semanas, o ganho medido foi de 0,8% da receita do mix, com intervalo de 90% acima de zero. É um número de dados inventados; o piloto real é que vale.
- **Documentos para a Senior:** `protocolo_piloto.md` e `proposta_senior_safrix.md`.

## 0.3

- **Países:** o mesmo projeto em seis países da América Latina, com moeda, créditos, taxa de desconto e custo de investimento de cada um, o preço do gás que zera o VPL e uma nota de prontidão regulatória.
- **Polos:** centrais que agregam granjas pequenas, com escolha do local e do porte, e a renda paga aos produtores. É o motor da usina virtual de biogás, agora com a escolha dos locais.
- **Carteira de expansão:** projetos e ano de início, com orçamento por ano, teto por país e o ano em que a regra de cada país fica pronta. Projetos com VPL negativo ficam fora.
- **Risco cambial:** dívida em moeda local comparada com dívida em dólar.
- **Mapas:** distâncias por coordenadas, infraestrutura mais próxima e GeoJSON.
- **Comandos novos:** `paises`, `polos` e `carteira`.
- **Exemplos novos:** produtores, locais de polo e infraestrutura.
- **Testes:** de 18 para 30.

## 0.2

- **Plano da safra com estoque:** etanol de vários períodos, com tanques, limite de expedição e contratos. O CBIO é contado na venda.
- **Análise de sensibilidade:** tornado dos projetos de novas plantas.
- **Configuração em JSON:** com validação e mensagens de erro em português.
- **Rastreabilidade:** versão, data, versão das regras, impressão digital das entradas e alerta de regras antigas.
- **Linha de comando por subcomandos:** mix, safra, expansao, regras, banco e relatorio, com saída em JSON e CSV. Sem subcomando, gera o relatório, como na 0.1.
- **Empacotamento:** `pyproject.toml`, que cria o comando `safrix`.
- **Exemplos:** configuração e candidatos de exemplo.
- **Testes:** de 11 para 18 (balanço de estoque, contratos, tancagem, configuração, sensibilidade, impressão digital, regras antigas).
- **Relatório:** formatação de números no padrão brasileiro e legendas dos gráficos corrigidas.
