# Da versão 0.8 para a 0.9: o que precisava melhorar

A 0.8 tinha o motor (otimização, previsão, gêmeo do biodigestor, medição assinada, lastro, saúde do grupo e estruturação), mas as quatro telas da apresentação "Além da cana" prometiam coisas que o app ainda não mostrava. A 0.9 fecha essa distância com dados de demonstração. O que depende de dados reais ou de parceiros continua na lista de pendências.

## Feito na 0.9

| Tela da apresentação | O que faltava na 0.8 | O que a 0.9 entrega | Onde |
|---|---|---|---|
| 1. Usina de milho | Só havia modelo de usina de cana | Plano da semana do milho, margem P10–P90, hora de comprar grão, alerta de cavaco e lastro para CPR | `milho.py` |
| 2. Consórcio de biometano | O gêmeo previa uma planta por vez | Faixa de cada planta, menor grupo que atinge a meta paulista e proposta para a distribuidora | `consorcio.py` |
| 3. Relatório para o credor | Dossiê de lastro sem verificação independente | Pacote JSON assinado, nota de prontidão e verificação pelo credor (assinatura e leituras) | `pacote_credor.py` |
| 4. Polo de granjas | Otimização de polos sem a visão do produtor | Ganho mensal por granja, mapa e passos até o crédito | `polo_granjas.py` |
| App | As telas existiam só na apresentação | Aba **Telas do comprador** com as quatro telas | `safrix_telas.py` |

## Ainda falta (em ordem de prioridade)

| Item | Por que importa | Quem |
|---|---|---|
| Dados reais de uma usina de milho (rendimentos, preços de 3 anos de milho no Imea/Cepea) | Os números da tela 1 são hipóteses | William, com a usina parceira |
| Medidores reais num piloto (polo em SC ou usina em SP) | A medição assinada só foi testada com dados simulados | William |
| Calibrar o gêmeo do biodigestor em plantas reais e estimar a correlação entre plantas | O "garantido" do consórcio usa a soma dos P10, conservadora | William |
| Validar pesos da nota de prontidão e o desconto do lastro com 2 credores | Sem isso, a nota é opinião nossa | William e Flávio |
| Confirmar a meta de 50 mil Nm³/dia na deliberação vigente da ARSESP | É a regra que define o consórcio | Flávio |
| Conector com o ERP da usina (Senior/GAtec) | Hoje os dados entram por arquivo | William |
| Nuvem com cobrança por cliente e versão em inglês | Necessário para vender e para a Índia | William |
| Trilha de capacitação por tela | O comprador precisa saber ler cada tela | Julliany |

## Como ver no Streamlit

1. Envie todos os arquivos do zip para a raiz do repositório (Add file → Upload files).
2. No computador: `pip install -r requirements.txt` e depois `streamlit run streamlit_app.py`.
   Para testar sem login, defina antes `SAFRIX_MODO_DEMO=1` (no Windows: `set SAFRIX_MODO_DEMO=1`).
3. No Streamlit Community Cloud: o app já aponta para `streamlit_app.py`; basta enviar a versão nova ao GitHub e o app se atualiza.
4. Abra a aba **Telas do comprador**. A subaba do consórcio leva alguns segundos na primeira vez (prevê quatro plantas com o gêmeo do biodigestor); depois fica em cache.

O que conferir em cada tela:
- **Usina de milho**: mude o estoque de cavaco para 20 mil t e veja o alerta sumir; mude o preço do anidro para baixo e veja o plano mandar só o contrato para o anidro.
- **Consórcio**: suba a meta para 70 mil Nm³/dia e veja quanto falta.
- **Credor**: zere as safras de histórico e veja a nota cair e o item aparecer em "o que falta"; baixe o JSON.
- **Polo**: marque os passos feitos e veja a prontidão subir e o próximo passo mudar.
