# Protocolo do piloto sombra — Safrix com dados Senior/GAtec

Versão 0.1 (rascunho para discussão com a usina e a Senior).

## 1. Objetivo

Medir, com os dados da própria usina, quanto ela teria ganho por semana se tivesse seguido o plano do Safrix para o mix de açúcar, etanol anidro e etanol hidratado. O Safrix roda ao lado da operação, sem dar ordens e sem mexer em nenhum sistema.

## 2. Escopo e duração

- Uma unidade industrial que já usa o ERP Senior e a GAtec.
- 90 dias corridos: 2 semanas de preparação, 10 semanas de medição e 1 semana de fechamento.
- Escopo da versão 1: o mix (açúcar, anidro, hidratado). O biogás e o biometano entram quando houver medição semanal por rota.
- Retrospectiva opcional: a mesma conta sobre a safra anterior, para ter resultado já na primeira reunião.

## 3. Dados necessários

| Entidade do MDU | Origem | Frequência |
|---|---|---|
| `unidade` (capacidades) | ERP / engenharia industrial | uma vez |
| `moagem` (cana e ATR) | GAtec | diária, somada na semana |
| `producao` (açúcar, anidro, hidratado) | ERP, apontamento de produção | diária, somada na semana |
| `preco` (venda realizada, sem impostos) | ERP, faturamento | por nota, média semanal |
| `contrato` (vendas já fechadas) | ERP, contratos | quando houver mudança |
| `fornecedor` (opcional) | GAtec | uma vez |

Primeiro via relatórios exportados (`ConectorArquivo`), sem integração técnica. Depois, via API (`ConectorREST`), se a Senior liberar o acesso. Os nomes de colunas nos mapeamentos de exemplo são hipóteses a confirmar na semana 1.

## 4. Método de comparação

1. **Mesma matéria-prima:** o Safrix recebe o mesmo ATR que a usina de fato transformou na semana (o ATR implícito na produção real), as mesmas capacidades e o açúcar já contratado como piso.
2. **Sem saber o futuro:** o Safrix decide com os preços da semana anterior, que eram os conhecidos no momento da decisão.
3. **Mesma régua:** a decisão real e a do Safrix são avaliadas com os preços realizados da semana, incluindo o valor do CBIO por litro de etanol.
4. **Ganho medido:** a soma das diferenças semanais, com intervalo de confiança de 90% por reamostragem (bootstrap).
5. **Teto, só como referência:** a mesma conta com informação perfeita de preços. Não entra no ganho medido.

## 5. Limitações declaradas

- O Safrix não vê restrições que não estão nos dados: logística de expedição, qualidade do açúcar, paradas, decisões comerciais de longo prazo. Na semana 1, a usina lista as restrições que faltam; as relevantes viram restrições no modelo.
- O mix ótimo semanal pode exigir trocas que a fábrica não faz de uma semana para outra. A versão de horizonte (`horizonte.py`) trata estoques e pode ganhar um limite de variação semanal.
- Semanas com balanço de ATR fora de ±15% entre moagem e produção são marcadas para conferência.

## 6. Critérios de sucesso

- Qualidade dos dados de pelo menos 95% (registros sem problema grave).
- Ganho medido positivo, com o limite inferior do intervalo de 90% acima de zero.
- Pelo menos 3 recomendações que a equipe da usina considere aplicáveis.
- Um caso publicável, com a autorização da usina.

## 7. Governança e LGPD

- Acordo de confidencialidade e contrato de operador de dados (o Safrix como operador e a usina como controladora).
- Dados pessoais minimizados e pseudonimizados na entrada (`lgpd.py`). O nome de fornecedor não é guardado.
- Acesso só por login corporativo (OIDC), com papéis admin, analista e leitor.
- Trilha de auditoria encadeada por hash, conferível pela usina a qualquer momento.
- Ao fim do piloto, os dados são apagados ou devolvidos, à escolha da usina.

## 8. Cronograma

| Semana | Atividade | Responsável |
|---|---|---|
| 1 | Confirmar relatórios e colunas; ajustar os mapeamentos; listar restrições | Safrix + TI da usina + Senior |
| 2 | Carga retrospectiva da safra anterior; primeira leitura de qualidade | Safrix |
| 3–12 | Medição semanal; relatório toda segunda-feira | Safrix + mesa comercial |
| 13 | Relatório final e caso | Safrix + usina + Senior |
