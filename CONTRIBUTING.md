# Como trabalhar no BioPlan

## Regra de ouro

A branch `main` é a versão estável: é dela que o Streamlit Cloud publica o app que o Flávio e a Julliany usam. Ninguém escreve direto na `main`; toda mudança entra por pull request com os testes verdes.

## Fluxo

1. Crie uma branch a partir da `main` com um nome curto: `textos-glossario`, `aba-adocao`, `corrige-previsao`.
2. Faça a mudança. Para código, rode `python -m pytest -q` antes de enviar.
3. Abra um pull request. O GitHub roda os testes sozinho (aba **Actions**).
4. Com os testes verdes e a revisão de quem é dono da parte (arquivo `CODEOWNERS`), faça o merge.
5. O Streamlit Cloud atualiza o app em poucos minutos.

## Quem mexe em quê

| Pessoa | Onde | Como |
|---|---|---|
| William | `bioplan/`, `app/`, `tests/` | código, com testes |
| Julliany | `bioplan/dados/textos_app.json`, `docs/capacitacao/` | pelo editor do GitHub (ícone de lápis) |
| Flávio | `docs/marketing/`, issues de sugestão | pelo editor do GitHub |
| Todos | **Issues** | para relatar problema ou sugerir melhoria |

O arquivo `textos_app.json` guarda o tour, o glossário e a ajuda de cada aba. Mudar um texto ali muda o app sem tocar em Python; os testes avisam se faltou uma vírgula ou uma aba ficou sem ajuda.

## Versões

Ao juntar um conjunto de mudanças que vale anunciar: atualize `CHANGELOG.md`, suba o número em `bioplan/__init__.py` e `pyproject.toml`, e crie uma tag (`v0.7.2`) com uma release no GitHub. Se uma versão nova der problema, o Streamlit Cloud pode voltar para a tag anterior.

## Nunca versionar

`.streamlit/secrets.toml`, `.env`, arquivos `.db`, exportações reais de usina, senhas e chaves. O `.gitignore` e os testes do GitHub bloqueiam os casos mais comuns, mas a responsabilidade é de quem envia.
