# Modelo de Dados da Usina (MDU) v1.0

Formato único que o Safrix lê. Os conectores (GAtec, ERP Senior, planilhas) traduzem os dados da origem para estas entidades. Gerado a partir de `safrix/modelo.py`; não editar à mão.

Convenções: semanas ISO `AAAA-Www`; preços sem impostos; campos marcados como **pessoal** passam pela camada da LGPD (pseudonimização) antes de serem gravados.

## `unidade` — Unidade

Uma unidade industrial (usina) e suas capacidades semanais.

| Campo | Descrição | Unidade | Origem típica | Obrigatório | Pessoal |
|---|---|---|---|---|---|
| `unidade_id` | Código da unidade na origem | — | ERP: filial/estabelecimento | sim | não |
| `nome` | Nome da unidade | — | ERP | sim | não |
| `uf` | Estado (sigla) | — | ERP | sim | não |
| `cap_acucar_t` | Capacidade da fábrica de açúcar (faixa: 0–…) | t/semana | Engenharia industrial | sim | não |
| `cap_destilaria_m3` | Capacidade de etanol total (faixa: 0–…) | m3/semana | Engenharia industrial | sim | não |
| `cap_anidro_m3` | Capacidade de desidratação (faixa: 0–…) | m3/semana | Engenharia industrial | sim | não |
| `cap_upgrading_nm3` | Purificação a biometano (faixa: 0–…) | Nm3/semana | Engenharia industrial | não | não |
| `cap_motores_mw` | Geração elétrica com biogás (faixa: 0–…) | MW | Engenharia industrial | não | não |
| `municipio` | Município | — | ERP | não | não |
| `grupo` | Grupo econômico | — | ERP | não | não |

## `moagem` — MoagemSemanal

Cana processada na semana e sua qualidade.

| Campo | Descrição | Unidade | Origem típica | Obrigatório | Pessoal |
|---|---|---|---|---|---|
| `unidade_id` | Código da unidade | — | GAtec | sim | não |
| `semana` | Semana ISO (AAAA-Www) | — | GAtec: data da pesagem | sim | não |
| `cana_t` | Cana moída (faixa: 0–…) | t | GAtec: pesagem/balança (CTT) | sim | não |
| `atr_kg_t` | ATR médio (faixa: 60–200) | kg/t | GAtec / laboratório PCTS | sim | não |

## `producao` — ProducaoSemanal

O que a usina de fato produziu e destinou na semana (a decisão real).

| Campo | Descrição | Unidade | Origem típica | Obrigatório | Pessoal |
|---|---|---|---|---|---|
| `unidade_id` | Código da unidade | — | ERP: apontamento de produção | sim | não |
| `semana` | Semana ISO | — | ERP | sim | não |
| `acucar_t` | Açúcar produzido (faixa: 0–…) | t | ERP: produção | sim | não |
| `anidro_m3` | Etanol anidro produzido (faixa: 0–…) | m3 | ERP: produção | sim | não |
| `hidratado_m3` | Etanol hidratado produzido (faixa: 0–…) | m3 | ERP: produção | sim | não |
| `energia_mwh` | Energia de biogás exportada (faixa: 0–…) | MWh | ERP / medição CCEE | não | não |
| `biometano_nm3` | Biometano vendido ou usado (faixa: 0–…) | Nm3 | ERP / medição | não | não |

## `preco` — PrecoSemanal

Preço médio de um produto na semana (venda realizada ou referência).

| Campo | Descrição | Unidade | Origem típica | Obrigatório | Pessoal |
|---|---|---|---|---|---|
| `semana` | Semana ISO | — | ERP: faturamento / mesa | sim | não |
| `produto` | acucar_t, anidro_m3, hidratado_m3, energia_mwh, cbio, cgob ou biometano_* | — | ERP | sim | não |
| `preco` | Preço médio, sem impostos (faixa: 0–…) | R$ por unidade do produto | ERP: notas fiscais | sim | não |
| `fonte` | realizado, previsto ou referência | — | — | não | não |

## `contrato` — Contrato

Venda já fechada que limita a decisão (ex.: açúcar com hedge).

| Campo | Descrição | Unidade | Origem típica | Obrigatório | Pessoal |
|---|---|---|---|---|---|
| `contrato_id` | Número do contrato | — | ERP: vendas/contratos | sim | não |
| `produto` | Produto contratado | — | ERP | sim | não |
| `volume` | Volume total (faixa: 0–…) | unidade do produto | ERP | sim | não |
| `preco` | Preço contratado (faixa: 0–…) | R$ por unidade | ERP | sim | não |
| `inicio` | Semana de início | — | ERP | sim | não |
| `fim` | Semana de fim | — | ERP | sim | não |
| `contraparte` | Cliente | — | ERP | não | **sim** |

## `fornecedor` — Fornecedor

Fornecedor de cana ou de matéria-prima (pode ser pessoa física).

| Campo | Descrição | Unidade | Origem típica | Obrigatório | Pessoal |
|---|---|---|---|---|---|
| `fornecedor_id` | Código do fornecedor | — | GAtec: cadastro de fornecedores | sim | não |
| `nome` | Nome ou razão social | — | GAtec | não | **sim** |
| `cpf_cnpj` | CPF ou CNPJ | — | GAtec | não | **sim** |
| `municipio` | Município | — | GAtec | não | não |
| `cana_t` | Cana entregue na safra (faixa: 0–…) | t | GAtec | não | não |

## Produtos aceitos em `preco.produto`

`acucar_t`, `anidro_m3`, `biometano_distribuidora`, `biometano_gnc`, `biometano_injecao`, `biometano_rede_local`, `cbio`, `cgob`, `diesel_l`, `energia_mwh`, `hidratado_m3`
