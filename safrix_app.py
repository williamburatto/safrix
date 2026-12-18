"""Safrix — app Streamlit do módulo para usinas (piloto Senior/GAtec).

Rodar localmente:
    pip install -r requirements.txt
    streamlit run streamlit_app.py

No Streamlit Community Cloud, aponte o arquivo principal para streamlit_app.py
e cole os segredos de secrets.toml.exemplo (ver implantacao.md).

Login integrado: configure o provedor OIDC em .streamlit/secrets.toml (ver
secrets.toml.exemplo). Sem essa configuração, o app só abre em modo de
demonstração se SAFRIX_MODO_DEMO=1 (nunca em produção).
"""
from __future__ import annotations

import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from safrix import __version__, lgpd  # noqa: E402
from safrix_acesso import sessao_por_email  # noqa: E402
from safrix_conectores import PASTA_MAPEAMENTOS, ConectorArquivo, carregar_mapeamento, juntar  # noqa: E402
from safrix_otimizador import otimizar_mix  # noqa: E402
from safrix_parametros import Precos, Usina  # noqa: E402
from safrix_piloto import avaliar_piloto, gerar_exportacoes_demo, montar_semanas  # noqa: E402
from safrix_lastro import dossie_lastro  # noqa: E402
from safrix_rotas import BaseUsina, comparar, radar, sensibilidade  # noqa: E402
from safrix_parceiros import exportar_plano_erp  # noqa: E402
from safrix_plataforma import AcessoNegado, Plataforma  # noqa: E402
from safrix_regulatorio import carregar_regras  # noqa: E402
from safrix import textos  # noqa: E402
from safrix_adocao import CATEGORIAS_AJUSTE, indicadores  # noqa: E402

from safrix_config import aplicar_segredos, carregar as carregar_config  # noqa: E402

_RAIZ = Path(__file__).resolve().parent
_ICONE, _LOGO = _RAIZ / "safrix_icone.png", _RAIZ / "safrix_logo.png"
st.set_page_config(page_title="Safrix", page_icon=str(_ICONE) if _ICONE.exists() else "🌱", layout="wide")
if _LOGO.exists() and hasattr(st, "logo"):
    st.logo(str(_LOGO), icon_image=str(_ICONE) if _ICONE.exists() else None, size="large")


def _cabecalho():
    """Logo do Safrix no topo da página; sem o arquivo, o nome em texto."""
    if _LOGO.exists():
        st.image(str(_LOGO), width=230)
    else:
        st.title("Safrix")

from safrix_instalacao import verificar as _verificar_instalacao  # noqa: E402

_inst = _verificar_instalacao()
if not _inst["ok"]:
    st.error("Faltam arquivos do Safrix no repositório: " + ", ".join(_inst["faltam"]) +
             ". Envie esses arquivos para a raiz do GitHub (todos no mesmo nível) e recarregue a página.")
    st.stop()
_erro_segredos, _chaves_segredos = None, []
try:
    _chaves_segredos = list(dict(st.secrets).keys())
    aplicar_segredos(st.secrets)          # Streamlit Cloud: segredos de nível raiz viram SAFRIX_*
except FileNotFoundError:
    pass                                  # sem Secrets configurados
except Exception as _e:                   # Secrets com erro de formato (TOML inválido)
    _erro_segredos = str(_e)
CONFIG = carregar_config()
MODO_DEMO = CONFIG.modo_demo
if CONFIG.problemas():
    for _p in CONFIG.problemas():
        st.error(f"Configuração: {_p}")
    _prefixo_antigo = "BIO" + "PLAN_"     # nome antigo do produto, antes de Safrix
    _antigas = [k for k in _chaves_segredos if k.startswith(_prefixo_antigo)]
    if _erro_segredos:
        st.warning("Os Secrets do app têm erro de formato e não foram lidos. Confira aspas e sinais de igual "
                   f"(detalhe: {_erro_segredos[:200]}).")
    elif _antigas:
        st.warning("Os Secrets ainda usam o nome antigo (" + ", ".join(_antigas) + "). "
                   f"Troque {_prefixo_antigo} por SAFRIX_ em cada linha e salve.")
    st.markdown("**Como resolver no Streamlit Cloud:** abra o app → menu **⋮** → **Settings** → **Secrets**, "
                "cole as duas linhas abaixo, clique em **Save** e espere o app reiniciar (ou use **Reboot app**).")
    st.code('SAFRIX_AMBIENTE = "demonstracao"\nSAFRIX_MODO_DEMO = "1"', language="toml")
    st.caption("Para testar sem dados reais, defina SAFRIX_MODO_DEMO=1 (ver implantacao.md).")
    st.stop()


def brl(v: float) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", ".")


@contextmanager
def guarda(nome: str):
    """Isola cada aba: um erro numa aba aparece nela e não derruba o app inteiro."""
    try:
        yield
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ in ("StopException", "RerunException", "RerunData"):
            raise
        st.error(f"Algo deu errado nesta aba ({nome}). As outras continuam funcionando. "
                 "Se repetir, abra um 'Problema' no GitHub com o texto abaixo.")
        with st.expander("Detalhes técnicos"):
            st.code(f"{type(e).__name__}: {e}")


@st.cache_data(show_spinner="Rodando o backtest…")
def backtest_cache(serie: tuple, inicio: int) -> dict:
    from safrix_previsao import backtest
    return backtest(list(serie), inicio=inicio)


@st.cache_data(show_spinner="Simulando 200 safras…")
def certificacao_cache() -> dict:
    from safrix_certificacao import backtest_simulado
    return backtest_simulado()[0]


def ajuda_aba(chave: str):
    with st.expander("Como ler esta tela"):
        st.write(textos.ajuda(chave))


@st.cache_resource
def plataforma() -> Plataforma:
    p = Plataforma(CONFIG.banco)
    if MODO_DEMO and not p.clientes_do_usuario("demo@usina-demo.com.br"):
        p.criar_cliente("usina_demo", "Usina Piloto Demo", "usina-demo.com.br")
        p.vincular("demo@usina-demo.com.br", "usina_demo", "admin", "Usuário de demonstração")
    return p


def _tem_oidc() -> bool:
    try:
        return "auth" in st.secrets
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------
def tela_login():
    _cabecalho()
    st.caption(f"Otimização de receita para usinas de bioenergia · versão {__version__}")
    if _tem_oidc():
        st.write("Entre com a conta corporativa da sua empresa.")
        if st.button("Entrar com login corporativo", type="primary"):
            st.login()
    elif MODO_DEMO:
        st.info("Modo de demonstração: sem login corporativo configurado.")
        if st.button("Entrar como usuário de demonstração", type="primary"):
            st.session_state["email_demo"] = "demo@usina-demo.com.br"
            st.rerun()
    else:
        st.error("Login corporativo não configurado. Veja secrets.toml.exemplo e implantacao.md.")
    st.stop()


def email_logado() -> str | None:
    if _tem_oidc():
        u = getattr(st, "user", None)
        if u is not None and getattr(u, "is_logged_in", False):
            return u.get("email")
        return None
    return st.session_state.get("email_demo")


email = email_logado()
if not email:
    tela_login()

plat = plataforma()
vinculos = plat.clientes_do_usuario(email)
if not vinculos and plat.cliente_por_dominio(email) is None:
    st.error("Seu usuário ainda não está ligado a nenhum cliente. Fale com o administrador da sua usina.")
    st.stop()

with st.sidebar:
    st.markdown(f"**{email}**")
    opcoes = {v["id"]: f"{v['nome']} ({v['papel']})" for v in vinculos}
    cliente_id = st.selectbox("Cliente", list(opcoes), format_func=opcoes.get) if len(opcoes) > 1 else \
        (vinculos[0]["id"] if vinculos else None)
    try:
        sessao = sessao_por_email(plat, email, cliente_id)
    except AcessoNegado as e:
        st.error(str(e)); st.stop()
    st.caption(f"Papel: {sessao.papel}")
    if st.button("Sair"):
        if _tem_oidc():
            st.logout()
        st.session_state.clear(); st.rerun()

_cabecalho()
(aba_inicio, aba_telas, aba_dados, aba_plano, aba_previsao, aba_piloto, aba_biometano, aba_lastro, aba_saude, aba_estrutura,
 aba_rotas, aba_regras, aba_adocao, aba_lgpd) = st.tabs(["Comece aqui", "Telas do comprador", "Dados", "Plano da semana", "Previsão de preços",
                                                        "Piloto sombra", "Biometano e carbono", "Lastro e certificação",
                                                        "Saúde do grupo", "Estruturação", "Novos combustíveis",
                                                        "Regras e premissas", "Adoção", "LGPD e auditoria"])

# ---------------------------------------------------------------------------
# Telas do comprador (0.9): milho, consórcio de biometano, credor e polo de granjas
# ---------------------------------------------------------------------------
with aba_telas, guarda("telas"):
    ajuda_aba("telas")
    import safrix_telas as telas_comprador  # noqa: E402
    telas_comprador.render()

# ---------------------------------------------------------------------------
# Comece aqui: tour e glossário
# ---------------------------------------------------------------------------
with aba_inicio, guarda("inicio"):
    st.subheader(f"Bem-vindo ao Safrix {__version__}")
    if MODO_DEMO:
        st.info("Modo de demonstração: todos os dados são fictícios. Pode explorar sem medo.")
    for passo in textos.carregar()["tour"]:
        st.markdown(f"**{passo['titulo']}**  \n{passo['texto']}")
    st.subheader("Glossário")
    busca = st.text_input("Procurar termo", "")
    for t, d in sorted(textos.carregar()["glossario"].items()):
        if busca.lower() in (t + d).lower():
            st.markdown(f"**{t}** — {d}")

# ---------------------------------------------------------------------------
# Dados: exportações da GAtec e do ERP -> Modelo de Dados da Usina
# ---------------------------------------------------------------------------
with aba_dados, guarda("dados"):
    ajuda_aba("dados")
    st.subheader("Carregar exportações da GAtec e do ERP")
    st.caption("Os arquivos são traduzidos para o Modelo de Dados da Usina. Dados pessoais são "
               "minimizados e pseudonimizados antes de gravar.")
    disponiveis = sorted(p.stem.removeprefix("mapeamento_") for p in PASTA_MAPEAMENTOS.glob("mapeamento_*.json"))
    escolhidos = st.multiselect("Mapeamentos", disponiveis, default=[m for m in disponiveis if m != "planilha_padrao"])
    for m in escolhidos:
        mp = carregar_mapeamento(m)
        if mp.situacao != "confirmado":
            st.warning(f"{mp.sistema}: nomes de colunas ainda são hipótese. {mp.notas}")
    arquivos = st.file_uploader("Arquivos exportados (CSV, JSON ou Excel)", accept_multiple_files=True)
    col1, col2 = st.columns(2)
    usar_demo = col1.button("Usar exportações fictícias de demonstração")
    if (arquivos or usar_demo) and escolhidos:
        pasta = Path(tempfile.mkdtemp(prefix="safrix_"))
        if usar_demo:
            gerar_exportacoes_demo(pasta)
        for f in arquivos or []:
            (pasta / Path(f.name).name).write_bytes(f.getvalue())
        ext = juntar(*[ConectorArquivo(carregar_mapeamento(m), pasta).extrair() for m in escolhidos])
        st.session_state["extracao"] = ext
    ext = st.session_state.get("extracao")
    if ext is not None:
        c = st.columns(3)
        c[0].metric("Qualidade dos dados", f"{100 * ext.qualidade():.1f}%")
        c[1].metric("Registros", sum(len(v) for v in ext.dados.values()))
        c[2].metric("Problemas graves", len(ext.graves))
        st.dataframe(pd.DataFrame({k: [len(v)] for k, v in ext.dados.items()}), hide_index=True)
        if ext.problemas:
            with st.expander(f"Problemas encontrados ({len(ext.problemas)})"):
                st.dataframe(pd.DataFrame([p.__dict__ for p in ext.problemas]), hide_index=True)
        nome = st.text_input("Nome do conjunto", "Safra — exportação")
        if st.button("Gravar conjunto", type="primary"):
            try:
                cid = sessao.salvar_conjunto(nome, ext)
                st.success(f"Conjunto {cid} gravado, com a LGPD aplicada.")
            except AcessoNegado as e:
                st.error(str(e))

    st.divider()
    conjuntos = sessao.listar_conjuntos()
    st.subheader("Conjuntos gravados")
    if conjuntos:
        st.dataframe(pd.DataFrame(conjuntos), hide_index=True)
    else:
        st.caption("Nenhum conjunto ainda.")


def escolher_conjunto(chave: str):
    cs = sessao.listar_conjuntos()
    if not cs:
        st.info("Grave um conjunto na aba Dados primeiro.")
        return None
    cid = st.selectbox("Conjunto", [c["id"] for c in cs], key=chave,
                       format_func=lambda i: next(f"{c['id']} · {c['nome']} · {c['criado_em'][:10]}" for c in cs if c["id"] == i))
    return cid, sessao.carregar_conjunto(cid)


# ---------------------------------------------------------------------------
# Plano da semana
# ---------------------------------------------------------------------------
with aba_plano, guarda("plano"):
    ajuda_aba("plano")
    st.subheader("Plano de mix da semana (açúcar, anidro e hidratado)")
    esc = escolher_conjunto("cj_plano")
    if esc:
        cid, ext = esc
        unidades = [u["unidade_id"] for u in ext.dados.get("unidade", [])] or \
            sorted({m["unidade_id"] for m in ext.dados.get("moagem", [])})
        un = st.selectbox("Unidade", unidades)
        semanas = montar_semanas(ext, un)
        if semanas:
            s = semanas[st.select_slider("Semana", options=list(range(len(semanas))),
                                         value=len(semanas) - 1, format_func=lambda i: semanas[i].semana)]
            regras, _ = carregar_regras()
            res = otimizar_mix(s.usina, s.precos_realizados, regras=regras)
            c = st.columns(4)
            c[0].metric("Receita da semana", brl(res.receita), help=textos.termo("Mix"))
            c[1].metric("Açúcar", f"{res.quantidades['acucar_t']:,.0f} t".replace(",", "."))
            c[2].metric("Anidro", f"{res.quantidades['anidro_m3']:,.0f} m³".replace(",", "."))
            c[3].metric("Hidratado", f"{res.quantidades['hidratado_m3']:,.0f} m³".replace(",", "."))
            st.markdown("**Quanto vale uma unidade a mais de cada capacidade (R$)**")
            st.dataframe(pd.DataFrame([{"restrição": k, "valor": round(v, 2)} for k, v in res.sinais.items() if abs(v) > 1e-6]),
                         hide_index=True)
            for a in res.alertas + s.avisos:
                st.warning(a)
            plano_erp = exportar_plano_erp(res.quantidades, un, s.semana, "senior_erp_exportacao")
            st.download_button("Baixar plano no formato do ERP (CSV)",
                               plano_erp.to_csv(sep=";", index=False, decimal=",").encode("utf-8"),
                               f"plano_{s.semana}.csv", "text/csv")
            if st.button("Registrar este plano na trilha"):
                sessao.registrar_execucao("plano_semana", cid, {"semana": s.semana, "receita": res.receita,
                                                                "quantidades": res.quantidades})
                st.success("Plano registrado.")
            st.markdown("**Sua decisão sobre este plano**")
            seguir = st.radio("Vai seguir o plano?", ["Vou seguir", "Vou ajustar"], horizontal=True, key="dec_seguir")
            categoria = None
            if seguir == "Vou ajustar":
                categoria = st.selectbox("Principal motivo do ajuste", CATEGORIAS_AJUSTE, key="dec_cat")
            motivo = st.text_input("Em uma frase, por quê?", key="dec_motivo")
            if st.button("Registrar decisão"):
                sessao.registrar_execucao("decisao_plano", cid, {"semana": s.semana, "seguiu": seguir == "Vou seguir",
                                                                 "categoria": categoria, "motivo": motivo})
                st.success("Decisão registrada. Ela entra nos indicadores de adoção.")

# ---------------------------------------------------------------------------
# Piloto sombra
# ---------------------------------------------------------------------------
with aba_piloto, guarda("piloto"):
    ajuda_aba("piloto")
    st.subheader("Piloto sombra: ganho medido com os dados da usina")
    st.caption("O Safrix decide com os preços da semana anterior; a decisão real e a do Safrix são "
               "avaliadas com os mesmos preços realizados e o mesmo ATR.")
    esc = escolher_conjunto("cj_piloto")
    if esc:
        cid, ext = esc
        unidades = sorted({m["unidade_id"] for m in ext.dados.get("moagem", [])})
        un = st.selectbox("Unidade", unidades, key="un_piloto")
        if st.button("Calcular ganho medido", type="primary"):
            res = avaliar_piloto(montar_semanas(ext, un))
            st.session_state["piloto"] = res
            try:
                sessao.registrar_execucao("piloto_sombra", cid, res.resumo())
            except AcessoNegado:
                pass
        res = st.session_state.get("piloto")
        if res is not None and not res.tabela.empty:
            c = st.columns(4)
            c[0].metric("Ganho medido", brl(res.ganho_total), f"{res.ganho_pct:.2f}% da receita")
            c[1].metric("Intervalo de 90%", f"{brl(res.ganho_ic90[0])} a {brl(res.ganho_ic90[1])}")
            c[2].metric("Semanas com ganho", f"{res.semanas_com_ganho} de {len(res.tabela)}")
            c[3].metric("Teto (preço perfeito)", brl(res.teto_total))
            t = res.tabela.set_index("semana")
            st.markdown("**Ganho acumulado (R$)**")
            st.line_chart(t["ganho"].cumsum())
            st.markdown("**Fração do ATR em açúcar: real x Safrix**")
            st.line_chart(t[["mix_acucar_real", "mix_acucar_safrix"]])
            st.dataframe(res.tabela, hide_index=True)
            st.download_button("Baixar tabela semanal (CSV)", res.tabela.to_csv(index=False).encode("utf-8"),
                               "piloto_sombra.csv", "text/csv")
            for a in res.avisos:
                st.warning(a)

# ---------------------------------------------------------------------------
# Lastro para CPR
# ---------------------------------------------------------------------------
with aba_lastro, guarda("lastro"):
    ajuda_aba("lastro")
    st.subheader("Lastro para CPR e limite de crédito")
    st.caption("Metodologia de lastro em bioenergia: P10 da carteira de ativos em centenas de safras simuladas, "
               "com desconto por ativo, fator de histórico, nota de risco e testes de estresse.")
    c1, c2, c3 = st.columns(3)
    usina_nome = c1.text_input("Usina", "Usina Piloto Demo")
    safra = c2.text_input("Safra", "2027/28")
    qualidade = c3.slider("Qualidade dos dados", 0.0, 1.0, 0.95)
    if st.button("Calcular dossiê de lastro", type="primary"):
        try:
            st.session_state["lastro"] = dossie_lastro(sessao, usina_nome, safra, Usina(), Precos(), qualidade, n=300)
        except AcessoNegado as e:
            st.error(str(e))
    d = st.session_state.get("lastro")
    if d:
        c = st.columns(3)
        c[0].metric("Lastro (P10, com descontos)", brl(d["lastro"]), help=textos.termo("Lastro") + " " + textos.termo("P10"))
        c[1].metric("Limite de crédito", brl(d["limite"]["limite"]),
                    f"histórico {d['limite']['f_hist']:.2f} · nota {d['limite']['f_nota']:.2f}")
        c[2].metric("Nota de risco", f"{d['nota_risco']:.0f} de 100")
        st.markdown("**Lastro por ativo**")
        st.dataframe(pd.DataFrame([{"ativo": a, **{k: round(v, 2) for k, v in x.items()}}
                                   for a, x in d["lastro_por_ativo"].items()]), hide_index=True)
        st.markdown("**Testes de estresse**")
        st.dataframe(pd.DataFrame([{"choque": k, "lastro": brl(v["lastro"]), "cobre o limite com folga": v["cobre"]}
                                   for k, v in d["estresse"]["choques"].items()]), hide_index=True)
        if not d["estresse"]["aprovado"]:
            st.error("O limite não passa em todos os choques: reduza o limite ou reveja os dados.")
        st.caption("Descontos e fatores são pontos de partida, a calibrar no piloto. Não é recomendação de crédito.")
    st.markdown("**Teste para a certificadora**: o lastro P10 acerta 9 safras em 10?")
    if st.button("Rodar teste de cobertura (200 safras)"):
        from safrix_certificacao import relatorio
        res = certificacao_cache()
        st.markdown(relatorio(res))
        st.download_button("Baixar relatório (Markdown)", relatorio(res), "certificacao_lastro.md")

# ---------------------------------------------------------------------------
# Novos combustíveis
# ---------------------------------------------------------------------------
with aba_rotas, guarda("rotas"):
    ajuda_aba("rotas")
    st.subheader("Novas rotas de combustível: viabilidade por país")
    st.caption("SAF (ATJ), E2G, captura de CO2, bio-metanol e e-metanol, contra o que a usina já ganha vendendo "
               "etanol, bagaço e biometano. Regras de cada país com fonte e data.")
    c1, c2, c3 = st.columns(3)
    cana = c1.number_input("Cana por safra (t)", value=4_000_000, step=100_000)
    etanol = c2.number_input("Etanol por safra (m³)", value=250_000, step=10_000)
    fr_rem = c3.slider("CO2 vendido como remoção (resto vira CBIO)", 0.0, 1.0, 0.5)
    if st.button("Comparar rotas", type="primary"):
        st.session_state["rotas"] = comparar(BaseUsina(cana_t_safra=cana, etanol_m3_ano=etanol, fracao_co2_remocao=fr_rem))
        try:
            sessao.registrar_execucao("rotas_combustiveis", None, {"cana": cana, "etanol": etanol})
        except AcessoNegado:
            pass
    df = st.session_state.get("rotas")
    if df is not None:
        el = df[df["elegivel"]]
        melhor = el.iloc[0]
        c = st.columns(3)
        c[0].metric("Melhor rota", f"{melhor['rota']} · {melhor['mercado']}")
        c[1].metric("VPL", brl(melhor["vpl"]), f"P(VPL>0) {100 * melhor['prob_vpl_positivo']:.0f}%")
        c[2].metric("Ganho por t de cana", f"R$ {melhor['r_por_t_cana']:.2f}")
        st.markdown("**Ganho anual equivalente por tonelada de cana (R$/t)**")
        st.bar_chart(el.assign(rota_mercado=el["rota"] + " · " + el["mercado"]).set_index("rota_mercado")["r_por_t_cana"])
        tab = df[["tecnologia", "mercado_nome", "elegivel", "vpl", "tir", "prob_vpl_positivo", "preco_atual",
                  "preco_equilibrio", "r_por_t_cana", "trl", "motivo"]].copy()
        st.dataframe(tab, hide_index=True)
        esc = st.selectbox("Sensibilidade da rota", [f"{r} · {m}" for r, m in zip(el["rota"], el["mercado"])])
        r, m = esc.split(" · ")
        st.dataframe(sensibilidade(r, m).round(0), hide_index=True)
    st.markdown("**Radar de regras por país**")
    rv = radar()
    st.dataframe(rv, hide_index=True)
    if rv["revisar"].any():
        st.warning("Há mercados com informação antiga: revise antes de decidir.")
    st.caption("Preços e custos marcados como hipótese no arquivo de dados devem ser trocados por cotações reais.")

# ---------------------------------------------------------------------------
# Previsão de preços
# ---------------------------------------------------------------------------
with aba_previsao, guarda("previsao"):
    ajuda_aba("previsao")
    from safrix_previsao import PRODUTOS_PRECO, ModeloPreco, backtest, gerar_historico
    st.subheader("Previsão de preços (4 semanas)")
    arq_hist = st.file_uploader("Série semanal de preços (CSV com acucar_t, anidro_m3, hidratado_m3, cbio)", type="csv")
    hist = pd.read_csv(arq_hist) if arq_hist else gerar_historico()
    if not arq_hist:
        st.info("Sem arquivo: usando série de demonstração.")
    prod = st.selectbox("Produto", PRODUTOS_PRECO)
    st.line_chart(ModeloPreco().ajustar(hist[prod].to_numpy()).prever(4))
    bt = backtest_cache(tuple(hist[prod].round(4)), max(52, len(hist) - 40))
    msg = (f"Backtest: erro médio {bt['mape_modelo'].mean():.1%} contra {bt['mape_ingenuo'].mean():.1%} do método ingênuo; "
           f"cobertura do intervalo de 80%: {bt['cobertura_80']:.0%}.")
    (st.caption if bt["ganha_do_ingenuo"] else st.warning)(msg + ("" if bt["ganha_do_ingenuo"] else " Use o preço da última semana."))

# ---------------------------------------------------------------------------
# Biometano: gêmeo do biodigestor e carbono medido
# ---------------------------------------------------------------------------
with aba_biometano, guarda("biometano"):
    ajuda_aba("biometano")
    import numpy as _np
    from safrix_biodigestor import Planta, calibrar, medicoes_demo, prever as prever_ch4, volume_garantido
    from safrix_medicao import FATORES_ACV, agregar_leituras, demo as demo_med, intensidade_carbono, verificar
    st.subheader("Gêmeo digital do biodigestor")
    arq_med = st.file_uploader("Medições diárias (CSV com vazao_m3, metano_nm3; opcional s1_entrada)", type="csv")
    c1, c2 = st.columns(2)
    dias = c1.number_input("Dias a prever", 10, 120, 60)
    vazao = c2.number_input("Vinhaça planejada (m³/dia)", 0.0, 20000.0, 1000.0)
    if st.button("Calibrar e prever", type="primary"):
        med = pd.read_csv(arq_med) if arq_med else medicoes_demo(90)[0]
        p, info = calibrar(med, Planta())
        pv = prever_ch4(p, Planta(), med["vazao_m3"].to_numpy(), _np.full(int(dias), float(vazao)),
                        sigma_obs_rel=info["sigma_rel"], n=30)
        st.line_chart(pv.set_index("dia")[["p10", "p50", "p90"]])
        vg = volume_garantido(pv)
        st.metric("Metano garantido com 90% de chance", f"{vg['p10_total_nm3']:,.0f} Nm³".replace(",", "."),
                  f"{vg['fracao_garantida']:.0%} do esperado · erro de calibração {info['erro_medio_pct']:.1f}%")
    st.subheader("Medição assinada e intensidade de carbono")
    leit, chaves = demo_med()
    v = verificar(leit, chaves, 24)
    (st.success if v["integra"] else st.error)(f"{v['n_validas']} de {v['n_total']} leituras com assinatura e cadeia válidas.")
    ic = intensidade_carbono(agregar_leituras(v["validas"]))
    st.bar_chart(ic["ic_gco2e_mj"])
    st.caption(f"Referência oficial do biometano: {FATORES_ACV['biometano_ref_gco2e_por_mj']} gCO2e/MJ; "
               f"GNV fóssil: {FATORES_ACV['gnv_gco2e_por_mj']} (Resolução CNPE nº 4/2026). Leituras de demonstração.")

# ---------------------------------------------------------------------------
# Regras e premissas
# ---------------------------------------------------------------------------
with aba_regras, guarda("regras"):
    ajuda_aba("regras")
    from safrix_monitor_regras import TEXTOS_DEMO, triar
    from safrix_premissas import tabela as tab_premissas, verificar as verificar_premissas
    st.subheader("Monitor de regras")
    texto = st.text_area("Cole atos normativos (um por parágrafo)", "\n\n".join(TEXTOS_DEMO), height=180)
    for al in triar([t.strip() for t in texto.split("\n\n") if t.strip()]):
        st.write(f"**{al.prioridade.upper()}** · {al.titulo} — {al.motivo}")
    st.subheader("Premissas a confirmar")
    for x in verificar_premissas():
        st.warning(x)
    st.dataframe(tab_premissas(), hide_index=True)

# ---------------------------------------------------------------------------
# Saúde financeira do grupo (grandes grupos)
# ---------------------------------------------------------------------------
with aba_saude, guarda("saude"):
    ajuda_aba("saude")
    from dataclasses import replace as _replace
    from safrix_saude import capex_seguro, desinvestir, diagnosticar, efeito_safrix, estressar, grupo_demo, trajetoria
    st.subheader("Raio-X da estrutura de capital")
    st.caption("Grupo de demonstração com 12 usinas e números fictícios. Na versão com dados reais, vem do ERP e da contabilidade.")
    g0 = grupo_demo()
    c1, c2, c3 = st.columns(3)
    selic = c1.slider("Selic (%)", 5.0, 20.0, g0.selic * 100, 0.25) / 100
    divida = c2.number_input("Dívida líquida (R$ mi)", 0.0, 100_000.0, g0.divida_liquida_mi, 500.0)
    capex = c3.number_input("Investimento de expansão no ano (R$ mi)", 0.0, 20_000.0, g0.capex_expansao_mi, 100.0)
    g = _replace(g0, selic=selic, divida_liquida_mi=divida, capex_expansao_mi=capex)
    diag = diagnosticar(g)
    ind = diag["indicadores"]
    c = st.columns(4)
    c[0].metric("Dívida / EBITDA", f"{ind['alavancagem']:.1f}×".replace(".", ","), help=textos.termo("Alavancagem"))
    c[1].metric("Juros / EBITDA", f"{ind['juros_sobre_ebitda']:.0%}")
    c[2].metric("Fluxo de caixa livre", brl(ind["fluxo_livre_mi"] * 1e6))
    est = estressar(g)
    c[3].metric("Chance de passar do limite em 12 meses", f"{est['prob_rompe_limite']:.0%}",
                help="Simula juros, quebra de safra (seca, incêndio) e preço ao mesmo tempo.")
    st.markdown("**Gargalos encontrados**")
    for gg in diag["gargalos"]:
        (st.error if gg["gravidade"] == "alta" else st.warning)(f"**{gg['tema']}:** {gg['texto']} → {gg['acao']}")
    st.markdown("**Usinas: quem cria e quem destrói valor**")
    st.dataframe(diag["por_unidade"][["usina", "uf", "ebitda_mi", "margem_ebitda", "retorno_capital", "valor_criado_mi", "tch"]],
                 hide_index=True)
    st.markdown("**Caminho de volta ao limite (cenário base)**")
    traj = trajetoria(g)
    st.line_chart(traj.drop(columns="limite").T)
    st.dataframe(traj.round(2))
    v = desinvestir(g)
    if v.get("necessario") and v.get("viavel"):
        st.info(f"Venda que destrói menos valor: {', '.join(v['vender'])}. Paga {brl(v['divida_paga_mi'] * 1e6)} de dívida "
                f"e leva a alavancagem a {str(round(v['alavancagem_final'], 1)).replace('.', ',')}×. A regra 'vender as maiores' venderia "
                f"{', '.join(v['comparacao']['regra_maiores']['vender'])}.")
    elif v.get("necessario"):
        st.warning(v["mensagem"])
    cs = capex_seguro(g)
    st.metric("Investimento de expansão que o balanço aguenta (90% de chance)", brl(cs["capex_seguro_mi"] * 1e6))
    ef = efeito_safrix(g)
    st.caption(f"Efeito do Safrix: +{brl((ef['ebitda_mix_mi'] + ef['ebitda_biometano_mi']) * 1e6)} de EBITDA por ano e "
               f"{brl(ef['juros_economizados_mi'] * 1e6)} de juros a menos; alavancagem de "
               f"{str(round(ef['alavancagem_antes'], 2)).replace('.', ',')}× para {str(round(ef['alavancagem_depois'], 2)).replace('.', ',')}×. Não é recomendação de investimento.")

# ---------------------------------------------------------------------------
# Estruturação (usinas pequenas e médias)
# ---------------------------------------------------------------------------
with aba_estrutura, guarda("estruturacao"):
    ajuda_aba("estruturacao")
    from safrix_estruturacao import DIMENSOES, PERGUNTAS, PerfilUsina, diagnosticar as diag_est, plano_12_meses, \
        prontidao_credito, resumo as resumo_est
    st.subheader("Diagnóstico em 21 perguntas")
    respostas = {}
    for d, nome in DIMENSOES.items():
        with st.expander(nome):
            respostas[d] = [st.checkbox(q, key=f"est_{d}_{i}") for i, q in enumerate(PERGUNTAS[d])]
    c1, c2 = st.columns(2)
    receita = c1.number_input("Receita anual (R$ mi)", 10.0, 5000.0, 420.0, 10.0)
    divida_p = c2.number_input("Dívida (R$ mi)", 0.0, 5000.0, 260.0, 10.0)
    dg = diag_est(respostas)
    st.bar_chart(dg.set_index("nome")["nivel"])
    pr = prontidao_credito(dg)
    (st.success if pr["pronta"] else st.warning)(pr["mensagem"])
    plano = plano_12_meses(dg, PerfilUsina(receita_mi=receita, divida_mi=divida_p))
    r = resumo_est(plano)
    st.metric("Valor estimado por ano das ações do plano", brl(r["valor_ano_mil"] * 1e3),
              f"custo de implantação {brl(r['custo_mil'] * 1e3)}")
    st.dataframe(plano[["mes_inicio", "mes_fim", "acao", "modulo_safrix", "custo_mil", "valor_ano_mil"]], hide_index=True)
    st.caption("Ganhos são faixas de referência a confirmar no piloto.")

# ---------------------------------------------------------------------------
# Adoção
# ---------------------------------------------------------------------------
with aba_adocao, guarda("adocao"):
    ajuda_aba("adocao")
    st.subheader("O Safrix entrou na rotina?")
    ind = indicadores(sessao.listar_execucoes(("plano_semana", "decisao_plano")))
    c = st.columns(4)
    pct = lambda v: "—" if v is None else f"{v:.0%}"  # noqa: E731
    c[0].metric("Semanas com plano", ind["semanas_com_plano"])
    c[1].metric("Planos seguidos", pct(ind["taxa_seguidas"]), help="Meta proposta: 70% ou mais")
    c[2].metric("Decisões com motivo", pct(ind["taxa_com_motivo"]), help="Meta proposta: 90% ou mais")
    c[3].metric("Pessoas usando", ind["usuarios"])
    if ind["motivos_de_ajuste"]:
        st.markdown("**Por que o plano foi ajustado**")
        st.bar_chart(pd.Series(ind["motivos_de_ajuste"]))
    elif not ind["decisoes"]:
        st.caption("Nenhuma decisão registrada ainda. Registre na aba Plano da semana.")

# ---------------------------------------------------------------------------
# LGPD e auditoria
# ---------------------------------------------------------------------------
with aba_lgpd, guarda("lgpd"):
    ajuda_aba("lgpd")
    st.subheader("Trilha de auditoria")
    ok, quebra = plat.verificar_trilha(sessao.cliente_id)
    if ok:
        st.success("Trilha íntegra: nenhum evento foi alterado ou apagado.")
    else:
        st.error(f"Trilha quebrada a partir do evento {quebra}.")
    st.dataframe(pd.DataFrame(sessao.trilha()), hide_index=True)

    st.subheader("Registro das operações de tratamento (art. 37)")
    st.markdown(lgpd.registro_de_operacoes(opcoes.get(sessao.cliente_id, sessao.cliente_id) if vinculos else sessao.cliente_id))

    if sessao.papel == "admin":
        st.subheader("Direitos do titular")
        ident = st.text_input("CPF/CNPJ informado pelo titular", type="password")
        c1, c2 = st.columns(2)
        if ident and c1.button("Localizar registros"):
            st.write(sessao.titular_localizar(ident) or "Nenhum registro encontrado.")
        if ident and c2.button("Eliminar vínculo do titular"):
            st.write(f"{sessao.titular_eliminar(ident)} campos desvinculados.")

st.caption(f"Safrix {__version__} · escopo do piloto: mix açúcar, anidro e hidratado")
