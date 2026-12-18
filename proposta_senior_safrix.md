# Safrix como módulo de bioenergia para clientes Senior/GAtec

Rascunho de proposta, versão 0.1.

## O que é

O Safrix é um módulo de decisão para usinas de etanol e biogás. Ele lê os dados que o cliente já guarda no ERP Senior e na GAtec e responde a três perguntas:

- Qual mix de açúcar, anidro e hidratado rende mais nesta semana?
- Quanto vale cada gargalo da fábrica?
- Onde investir em biometano, e a dívida do projeto fecha?

O plano volta para o ERP como orçamento, ordem de produção e contrato.

## Por que interessa à Senior

- Valor novo para a base agro (GAtec), sem concorrer com o ERP: o Safrix é uma camada de decisão sobre os dados que já estão na Senior.
- Um tema em alta, biometano e créditos (CBIO e CGOB), com regras que mudam por estado.
- Uma prova concreta: um piloto sombra que mede o ganho nos dados do próprio cliente.

## Proposta em três passos

1. **Piloto sombra (90 dias)** numa usina cliente Senior/GAtec, com dados exportados e sem integração técnica. Protocolo em `protocolo_piloto.md`.
2. **Integração certificada:** conector oficial com as rotas de API da Senior/GAtec. O cliente contrata o Safrix à parte.
3. **Venda conjunta:** a equipe de agro da Senior oferece o módulo, com receita dividida. O formato do módulo com a marca Senior fica para quando houver casos provados.

## Papel da UniSENAI

- Desenvolvimento e validação do protótipo em Streamlit (`safrix_app.py`), com bolsistas e projetos de curso.
- Ponte com o SENAI-SP e as Unidades Embrapii para cofinanciar a pesquisa aplicada.
- Trilhas de formação para as equipes das usinas (operador, analista e gestor).

## O que já existe (versão 0.5)

- Modelo de Dados da Usina documentado (`modelo_dados_usina.md` e o JSON Schema).
- Conectores por arquivo e por API, com mapeamentos configuráveis para GAtec e ERP. Os nomes de campo ainda são hipóteses a confirmar com a Senior.
- Plataforma para vários clientes: isolamento, papéis, login corporativo (OIDC), LGPD (minimização, pseudonimização, direitos do titular, retenção), criptografia em repouso e trilha de auditoria encadeada.
- Piloto sombra com ganho medido e intervalo de confiança.
- Otimizador de mix, plano da safra com estoque, preço das barreiras regulatórias, planejador de expansão e dossiê bancável.

## Como a parceria funciona na prática (versão 0.5)

- **Integração:** API v1 (`safrix/api.py`) com login corporativo. O ERP pede o plano da semana, o piloto ou o dossiê de lastro, e recebe o plano de volta no formato de colunas dele (`parceiros.exportar_plano_erp`).
- **Repasse:** cada cliente indicado pela Senior é registrado. O uso faturável sai da trilha de auditoria e o relatório mensal mostra o repasse (`parceiros.relatorio_repasse`); o percentual é a negociar.
- **O que fica com cada lado:**
  - a Senior mantém o cliente e o ERP;
  - o Safrix mantém a base de regras, o histórico de previsão x realizado, o benchmark entre usinas e a metodologia de lastro.

  É essa divisão que faz a parceria valer mais do que uma cópia.

## O que pedimos à Senior

- Um contato técnico para confirmar os relatórios e a API da GAtec e do ERP.
- A indicação de uma usina cliente para o piloto.
- Uma reunião de fechamento do piloto para decidir o formato da parceria.
