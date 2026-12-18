# O que inserir e configurar no GitHub

## 1. Arquivos que vão para o repositório

Todos os arquivos do pacote, **num nível só** (sem pastas). São menos de 100, então cabem num único envio pelo navegador:

| Arquivos | Para que servem |
|---|---|
| `streamlit_app.py`, `safrix_app.py`, `safrix_telas.py` | ponto de entrada e interface Streamlit |
| `safrix.py`, `safrix_*.py` | núcleo do software (modelos, otimização, medição, crédito, segurança) |
| `*.json` | textos do app, regras regulatórias, rotas, países e mapeamentos GAtec/Senior |
| `requirements.txt`, `pyproject.toml` | dependências (o Streamlit Cloud lê o `requirements.txt`) |
| `secrets.toml.exemplo` | **modelo** de segredos (nunca o `secrets.toml` real) |
| `test_*.py`, `ci_testes.yml` | 98 testes automáticos e o roteiro para o GitHub rodá-los |
| `*.md`, `LICENSE` | documentação e regras do projeto |
| `Dockerfile`, `docker-compose.yml`, `.dockerignore` | caminho para piloto e versão comercial |
| `*_exemplo.csv`, `usina_exemplo.json` | dados fictícios de exemplo |
| `.gitignore` | impede que segredos, bancos e exportações reais subam |

**Nunca:** `secrets.toml`, `.env`, `*.db`, exportações reais de usina, chaves.

Depois de enviar, confira: o app avisa se faltar arquivo, e `python safrix_cli.py verificar` faz o mesmo no computador.

## 2. Configurações do repositório (uma vez)

1. **Repositório privado**: `Settings → General → Danger Zone → Change visibility` se tiver nascido público.
2. **Convidar** o Flávio e a Julliany: `Settings → Collaborators → Add people`, com papel **Write**.
3. **Testes automáticos** (opcional, recomendado): `Add file → Create new file`, nome `.github/workflows/testes.yml` (as barras criam as pastas) e cole o conteúdo de `ci_testes.yml`.
4. **Proteger a main** (depois do passo 3): `Settings → Branches → Add rule` para `main`: exigir pull request e que o check **testes** passe.
5. **Alertas de segurança**: `Settings → Code security` → ativar *Dependabot alerts*.
6. **Tema do app** (opcional): `Add file → Create new file`, nome `.streamlit/config.toml`, com o conteúdo do README.

## 3. Publicação no Streamlit Cloud

1. `Create app` → repositório → branch **main** → arquivo `streamlit_app.py` → Python 3.12.
2. Em *Secrets*, cole a parte "Fase A" de `secrets.toml.exemplo`.
3. Em *Settings → Sharing*, deixe o app privado e convide o Flávio e a Julliany pelo e-mail.
4. Para testar mudanças sem afetar o app da equipe, publique um segundo app apontando para uma branch `teste`.

## 4. Pelo terminal (alternativa ao navegador)

```bash
git init -b main
git add .
git commit -m "Safrix 0.9.1"
git remote add origin https://github.com/<seu-usuario>/safrix.git
git push -u origin main
git tag v0.9.1 && git push --tags
```

Depois, em `Releases → Draft a new release`, escolha a tag `v0.9.1` e cole o trecho da versão do `CHANGELOG.md`.
