# Implantação do Safrix: do Streamlit ao produto comercial

Três fases com o mesmo código. Só muda onde roda e a configuração.

| | A. Demonstração | B. Piloto | C. Comercial |
|---|---|---|---|
| Onde | Streamlit Community Cloud | Contêiner em nuvem no Brasil | Contêineres gerenciados (app, API, banco) |
| Dados | Só fictícios | De uma usina, com contrato | De várias usinas, por cliente |
| Login | Nenhum (modo demo) | OIDC corporativo | OIDC por cliente + perfis |
| Banco | Temporário | SQLite cifrado em volume | PostgreSQL gerenciado (a implementar) |
| Interface | Streamlit | Streamlit + API | Front-end próprio ou ERP via API |

## A. Streamlit Community Cloud (demonstração)

1. Suba todos os arquivos para a raiz de um repositório no GitHub (privado, se preferir); ficam num nível só, sem pastas. Não versione `secrets.toml` nem `.env` (o `.gitignore` já cuida).
2. Em share.streamlit.io: **Create app** → repositório → arquivo principal `streamlit_app.py` → Python 3.12 em **Advanced settings**.
3. Em **Advanced settings → Secrets**, cole:
   ```toml
   SAFRIX_AMBIENTE = "demonstracao"
   SAFRIX_MODO_DEMO = "1"
   ```
4. O Cloud instala `requirements.txt` da raiz. A primeira subida leva alguns minutos.

**Não use dados reais de usina nesta fase.** O disco do Cloud é temporário e a infraestrutura não é sua: serve para mostrar, não para operar. Confira os termos de uso do Streamlit Community Cloud antes de usá-lo com clientes.

## B. Piloto (dados de uma usina)

1. Gere a chave mestra e guarde num cofre de segredos:
   `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
2. Registre o Safrix no provedor de login da usina ou da UniSENAI (Microsoft Entra ID ou Google Workspace) e preencha a seção `[auth]` de `secrets.toml.exemplo`.
3. Crie `.env` com `SAFRIX_CHAVE_MESTRA` e, para a API, `SAFRIX_OIDC_EMISSOR`, `SAFRIX_OIDC_PUBLICO`, `SAFRIX_OIDC_JWKS`.
4. Suba: `docker compose up -d --build` (app na porta 8501, API na 8080, dados no volume `dados`).
5. Coloque um proxy com HTTPS na frente (o provedor de nuvem costuma oferecer) e libere só os domínios da usina.
6. Defina a retenção dos dados no contrato e ajuste `retencao_dias` do cliente.

Sem chave mestra o app se recusa a abrir fora do modo de demonstração, para não gravar dados de usina sem criptografia.

## C. Versão comercial

O que já está pronto para isso:
- **Núcleo separado da interface.** Nenhuma conta mora no Streamlit, então trocar de front-end não exige reescrever modelos.
- **API v1 versionada**, com contrato em `GET /v1/contrato`, login OIDC, perfis, trilha de auditoria e `/saude` para o balanceador.
- **Multi-cliente** (clientes, vínculos, papéis), LGPD (pseudonimização, retenção, atendimento ao titular) e trilha encadeada.
- **Imagem única** (`Dockerfile`): `streamlit` ou `gunicorn safrix_wsgi:application`.
- **Licenças das dependências** (numpy, scipy, pandas, matplotlib, Streamlit, cryptography, PyJWT, Authlib) são permissivas e admitem uso comercial.

O que falta, em ordem:
1. **Banco PostgreSQL** no lugar do SQLite (`plataforma.py` é o único ponto a trocar), com backup e réplica.
2. **Fila de tarefas** para os cálculos longos (lastro, certificação, piloto), para não travar a interface.
3. **Front-end comercial** sobre a API (ou tela dentro do ERP da Senior), com a marca e o fluxo definidos pelo marketing.
4. **Cobrança e medição de uso** (`parceiros.py` já mede execuções por cliente).
5. **Segurança e conformidade:** testes de invasão, registro centralizado, política de chaves e trilha até a ISO 27001.
6. **Licença do Safrix:** definir licença proprietária e acordos de PI com UniSENAI, UDESC e parceiros antes de vender.
