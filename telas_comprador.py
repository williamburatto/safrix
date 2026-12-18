"""Aba 'Telas do comprador' (versão 0.9): as quatro telas da apresentação, com o motor real.

1. Usina de milho: plano da semana, faixa de margem, compra de grão, caldeira e lastro.
2. Consórcio de biometano: volume garantido por planta e proposta à distribuidora.
3. Relatório para o credor: pacote assinado que o banco confere sozinho.
4. Polo de granjas: ganho por granja e passos até o crédito.

Tudo roda com dados de demonstração até o piloto.
"""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from bioplan import consorcio, milho, pacote_credor, polo_granjas
from bioplan import medicao


def _brl(v: float) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def _num(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".")


@st.cache_data(show_spinner="Prevendo o biometano de cada planta com o gêmeo do biodigestor…")
def _previsao_consorcio(n: int, dias_futuro: int) -> pd.DataFrame:
    return consorcio.prever_plantas(consorcio.plantas_demo(), dias_futuro=dias_futuro, n=n)


@st.cache_data(show_spinner="Otimizando os polos de granjas…")
def _polo_demo(n_granjas: int) -> dict:
    return polo_granjas.demo(n_granjas)


@st.cache_data(show_spinner="Calculando o lastro e o teste de 200 safras…")
def _lastro_e_teste() -> tuple[float, dict]:
    from bioplan.certificacao import backtest_simulado
    from bioplan.lastro import calcular_lastro, simular_lastro
    from bioplan.parametros import Precos, Usina
    lastro = calcular_lastro(simular_lastro(Usina(), Precos(), n=300, seed=100)).total
    return float(lastro), backtest_simulado()[0]


def tela_milho():
    st.markdown("#### Plano da semana · usina de etanol de milho")
    st.caption("Compra de grão, mix de produtos, caldeira e crédito no mesmo cálculo. Valores padrão: hipóteses de demonstração.")
    with st.expander("Dados da usina e preços da semana"):
        c = st.columns(4)
        u = milho.UsinaMilho(
            milho_t_dia=c[0].number_input("Moagem (t/dia)", 200.0, 5000.0, 1500.0, 100.0),
            etanol_l_por_t=c[1].number_input("Rendimento (L/t)", 350.0, 460.0, 420.0, 5.0),
            estoque_milho_t=c[2].number_input("Estoque de milho (t)", 0.0, 50000.0, 4000.0, 500.0),
            estoque_cavaco_t=c[3].number_input("Estoque de cavaco (t)", 0.0, 50000.0, 4000.0, 500.0))
        c = st.columns(4)
        p = milho.PrecosMilho(
            milho_saca=c[0].number_input("Milho (R$/saca)", 20.0, 150.0, 55.0, 1.0),
            hidratado_m3=c[1].number_input("Hidratado (R$/m³)", 1500.0, 5000.0, 2900.0, 50.0),
            anidro_m3=c[2].number_input("Anidro (R$/m³)", 1500.0, 5000.0, 3150.0, 50.0),
            ddgs_t=c[3].number_input("DDGS (R$/t)", 300.0, 3000.0, 1100.0, 50.0))
    plano = milho.plano_semana(u, p)
    if plano["status"] != "otimo":
        st.error(f"O plano não fecha: {plano.get('mensagem')}")
        return
    faixa = milho.faixa_margem(u, p, n=200)
    compra = milho.recomendar_compra(milho.historico_milho_demo(base_saca=p.milho_saca))
    k = st.columns(4)
    k[0].metric("Margem prevista (P50)", _brl(faixa["p50"]))
    k[1].metric("Faixa P10–P90", f"{_brl(faixa['p10'])} a {_brl(faixa['p90'])}")
    k[2].metric("Milho a comprar", f"{_num(plano['milho_a_comprar_t'])} t")
    k[3].metric("Lastro para CPR (4 semanas)", _brl(milho.lastro_cpr(faixa)))
    e, d = st.columns([1.3, 1])
    with e:
        st.markdown("**Receita por destino do milho**")
        st.bar_chart(pd.Series(plano["receitas"], name="R$"), horizontal=True)
        st.caption(f"Moagem {_num(plano['milho_t'])} t · anidro {_num(plano['anidro_m3'])} m³ · "
                   f"hidratado {_num(plano['hidratado_m3'])} m³ · DDGS {_num(plano['ddgs_t'])} t")
    with d:
        st.markdown("**Avisos da semana**")
        (st.success if compra["comprar_agora"] else st.info)(compra["mensagem"])
        for a in milho.alertas(plano):
            (st.error if a["nivel"] == "urgente" else st.warning)(f"**{a['titulo']}** — {a['texto']}")
    st.caption("A faixa refaz o plano em 200 cenários de preço. O lastro usa o P10 da receita de etanol com 20% de "
               "desconto (hipótese). A previsão do milho usa uma série fictícia até termos o histórico real.")


def tela_consorcio():
    st.markdown("#### Consórcio de biometano · quanto o grupo pode prometer")
    st.caption("O gêmeo do biodigestor prevê a faixa de cada planta; a otimização escolhe o menor grupo que atinge a meta.")
    c = st.columns(3)
    meta = c[0].number_input("Meta do consórcio (Nm³/dia)", 10_000.0, 200_000.0, consorcio.META_ARSESP_NM3_DIA, 5_000.0,
                             help="Volume que dá prioridade na regra paulista (ver premissas).")
    dias = c[1].select_slider("Horizonte (dias)", [15, 30, 60], 30)
    n = c[2].select_slider("Simulações por planta", [20, 40, 80], 40)
    tab = _previsao_consorcio(n, dias)
    cons = consorcio.montar_consorcio(tab, meta)
    k = st.columns(3)
    k[0].metric("Volume garantido (soma dos P10)", f"{_num(cons['garantido'])} Nm³/dia")
    k[1].metric("Meta", f"{_num(meta)} Nm³/dia",
                f"folga {_num(cons['folga'])}" if cons["atinge"] else f"faltam {_num(cons['falta'])}",
                delta_color="normal" if cons["atinge"] else "inverse")
    k[2].metric("Volume mais provável (P50)", f"{_num(cons['provavel'])} Nm³/dia")
    (st.success if cons["atinge"] else st.error)(cons["mensagem"])
    mostrar = tab.copy()
    mostrar["no consórcio"] = mostrar["planta"].isin(cons["selecionadas"])
    st.dataframe(mostrar.style.format({"p10": "{:,.0f}", "p50": "{:,.0f}", "p90": "{:,.0f}", "fracao_garantida": "{:.0%}"}),
                 hide_index=True, use_container_width=True)
    st.bar_chart(tab.set_index("planta")[["p10", "p50", "p90"]])
    if cons["atinge"]:
        prop = consorcio.proposta_distribuidora(cons, tab)
        md = consorcio.proposta_markdown(prop)
        with st.expander("Proposta para a chamada pública da distribuidora"):
            st.markdown(md)
        st.download_button("Baixar proposta (Markdown)", md, "proposta_consorcio_biometano.md")
    st.caption("Plantas fictícias. A soma dos P10 é conservadora: se as plantas não falham juntas, o grupo entrega mais.")


def tela_credor():
    st.markdown("#### Relatório de lastro · pacote que o credor confere sozinho")
    st.caption("Medição assinada, lastro testado e carbono num JSON assinado pela empresa.")
    c = st.columns(4)
    usina = c[0].text_input("Usina", "Usina Santa Clara")
    credor = c[1].text_input("Credor", "Banco de demonstração")
    safras = c[2].number_input("Safras de histórico", 0, 20, 4)
    regras = c[3].checkbox("Obrigações regulatórias em dia", True)
    leituras, chaves = medicao.demo()
    lastro, teste = _lastro_e_teste()
    v = medicao.verificar(leituras, chaves)
    ic = medicao.intensidade_carbono(medicao.agregar_leituras(v["validas"], "D"))
    ic_media = float((ic["ic_gco2e_mj"] * ic["biometano_nm3"]).sum() / ic["biometano_nm3"].sum())
    ref = medicao.FATORES_ACV["biometano_ref_gco2e_por_mj"]
    pac = pacote_credor.montar_pacote(usina, leituras, chaves, lastro, teste, ic_media, ref, int(safras), regras,
                                      pacote_credor.chave_empresa_demo(), credor)
    pr = pac["corpo"]["prontidao"]
    e, d = st.columns([1, 2])
    with e:
        st.metric("Prontidão para crédito", f"{pr['nota']} de 100")
        st.progress(pr["nota"] / 100)
        for f in pr["faltam"]:
            st.warning(f)
    with d:
        k = st.columns(2)
        k[0].metric("Lastro disponível para CPR (P10)", _brl(lastro))
        k[1].metric("Intensidade de carbono", f"{ic_media:.1f} gCO₂e/MJ", f"referência {ref:.2f}", delta_color="off")
        med = pac["corpo"]["medicao"]
        st.dataframe(pd.DataFrame([
            {"checagem": "Leituras assinadas", "resultado": f"{_num(med['validas'])} de {_num(med['leituras'])}"},
            {"checagem": "Cadeia de registros", "resultado": "íntegra" if med["integra"] else f"{med['problemas']} problemas"},
            {"checagem": "Teste do lastro (200 safras)", "resultado":
                f"{'aprovado' if teste['aprovado'] else 'reprovado'} (p = {teste['p_valor']:.2f})"},
            {"checagem": "Raiz da medição", "resultado": med["raiz"][:16] + "…"},
        ]), hide_index=True, use_container_width=True)
    conf = pacote_credor.verificar_pacote(pac, leituras)
    (st.success if conf["ok"] else st.error)("Verificação do credor: " + ("pacote e leituras conferem." if conf["ok"]
                                                                          else "; ".join(conf["problemas"])))
    st.download_button("Baixar pacote do credor (JSON)", json.dumps(pac, ensure_ascii=False, indent=2),
                       "pacote_credor.json", "application/json")
    st.caption("Medidores e safras de demonstração (inclui a semana de vazamento). O peso de cada item da nota é "
               "hipótese a validar com credores. Não é recomendação de crédito.")


def tela_polo():
    st.markdown("#### Polo de granjas · o que cada produtor ganha e o que falta para o crédito")
    st.caption("A otimização escolhe polos e granjas; a tela mostra o maior polo encontrado.")
    n = st.select_slider("Granjas na região", [20, 40, 60], 40)
    d = _polo_demo(n)
    p = d["polo"]
    if not p["polo"]:
        st.info("Nenhum polo compensa com essas premissas.")
        return
    with st.expander("Situação do polo"):
        cols = st.columns(4)
        s = polo_granjas.SituacaoPolo(
            contrato_dejetos=cols[0].checkbox("Contrato de dejetos", True),
            medidor_granjas=cols[1].checkbox("Medidores nas granjas", False),
            licenca=cols[2].checkbox("Licença ambiental", False),
            garantias=cols[3].checkbox("Seguro e garantias", False))
    pr = polo_granjas.prontidao_polo(s)
    k = st.columns(4)
    k[0].metric("Polo", p["polo"], f"{p['n_granjas']} granjas", delta_color="off")
    k[1].metric("Biometano previsto", f"{_num(p['nm3_dia'])} Nm³/dia")
    k[2].metric("Ganho médio por granja", f"{_brl(p['ganho_medio_mes'])}/mês")
    k[3].metric("Prontidão do polo", f"{pr['nota']} de 100")
    e, dcol = st.columns([1.2, 1])
    with e:
        mapa = pd.concat([p["mapa"].assign(tamanho=200, cor="#E8A9A0"),
                          p["mapa_polo"].rename(columns={"polo": "nome"}).assign(tamanho=900, cor="#10261F")])
        st.map(mapa, latitude="lat", longitude="lon", size="tamanho", color="cor")
    with dcol:
        st.markdown("**Passos até o crédito**")
        st.dataframe(polo_granjas.plano_ate_credito(s), hide_index=True, use_container_width=True)
    st.markdown("**Granjas do polo**")
    st.dataframe(p["granjas"].style.format({"km": "{:.0f}", "nm3_dia": "{:,.0f}", "ganho_mes": "R$ {:,.0f}"}),
                 hide_index=True, use_container_width=True)
    st.caption("Granjas e locais fictícios no oeste catarinense. O pagamento por Nm³ ao produtor é hipótese (premissas).")


def render():
    st.subheader("Telas do comprador")
    st.caption("O que cada comprador recebe: usina de milho, consórcio de biometano, credor e polo de granjas.")
    t1, t2, t3, t4 = st.tabs(["Usina de milho", "Consórcio de biometano", "Relatório para o credor", "Polo de granjas"])
    with t1:
        tela_milho()
    with t2:
        tela_consorcio()
    with t3:
        tela_credor()
    with t4:
        tela_polo()
