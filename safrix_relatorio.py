"""Relatório HTML de demonstração do Safrix."""
from __future__ import annotations

import base64
import html
import io
from datetime import date

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from safrix_parametros import Usina, Precos, Custos, FONTES_FATORES
from safrix_regulatorio import carregar_regras, situacao_rotas, NOMES_ROTAS
from safrix_otimizador import otimizar_mix, preco_das_barreiras, valor_da_flexibilidade
from safrix_expansao import planejar, resumo_nacional, candidatos_demo
from safrix_bancavel import Projeto, Divida, analisar, efeito_do_cgob
from safrix_integridade import checar
from safrix_horizonte import Tancagem, valor_da_tancagem, precos_sazonais
from safrix_sensibilidade import tornado
from safrix_auditoria import metadados, regras_desatualizadas
from safrix_paises import comparar_paises, carregar_paises
from safrix_polos import otimizar_polos, produtores_demo
from safrix_carteira import montar_projetos, otimizar_carteira
from safrix_bancavel import comparar_moeda_divida

VERDE, ESCURO, AMBAR, CINZA = "#2F7D5B", "#14231D", "#C98A1B", "#8A958F"
NOMES_VARS = {"acucar_t": "Açúcar (t)", "anidro_m3": "Etanol anidro (m³)", "hidratado_m3": "Etanol hidratado (m³)",
              "eletricidade": "Biogás → eletricidade (Nm³)", "injecao_transporte": "Biometano → gasoduto (Nm³)",
              "distribuidora": "Biometano → distribuidora (Nm³)", "gnc_caminhao": "Biometano → GNC caminhão (Nm³)",
              "rede_local": "Biometano → rede local (Nm³)", "frota_neea": "Biometano → frota, melhora a nota (Nm³)",
              "frota_cgob": "Biometano → frota, gera CGOB (Nm³)"}
NOMES_SINAIS = {"atr_t": "Mais 1 t de ATR (cana ou qualidade)", "fabrica_acucar_t": "Mais 1 t/semana na fábrica de açúcar",
                "desidratacao_m3": "Mais 1 m³/semana de desidratação (anidro)", "destilaria_m3": "Mais 1 m³/semana de destilaria",
                "acucar_contratado_t": "1 t a menos de açúcar contratado", "metano_disponivel_nm3": "Mais 1 Nm³ de metano (biodigestão)",
                "upgrading_nm3": "Mais 1 Nm³/semana de purificação", "motores_nm3": "Mais 1 Nm³/semana de motores",
                "frota_nm3": "Mais 1 Nm³/semana de frota convertida"}


def _rs(x: float, casas: int = 0) -> str:
    if abs(x) < 0.5 * 10 ** -casas:
        x = 0.0
    s = f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def _num(x: float, casas: int = 0) -> str:
    return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


ROTULOS_ROTA = {"injecao_transporte": "gasoduto", "distribuidora": "distribuidora", "gnc_caminhao": "GNC por caminhão",
                "rede_local": "rede local", "nenhuma": "nenhuma", "só frota": "só frota"}


def _rota_legivel(r: str) -> str:
    partes = [p.strip() for p in str(r).split("+")]
    return " + ".join(ROTULOS_ROTA.get(p, p) for p in partes)


def _mi(x: float) -> str:
    return f"R$ {_num(x / 1e6, 1)} mi"


def _png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
    plt.close(fig)
    return f'<img alt="" src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}">'


def _estilo(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors="#3D4A44")
    ax.grid(axis="y", color="#E3E7E1", linewidth=0.8)
    ax.set_axisbelow(True)


def _tabela(df: pd.DataFrame) -> str:
    cab = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    linhas = "".join("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in r) + "</tr>" for r in df.itertuples(index=False))
    return f"<table><thead><tr>{cab}</tr></thead><tbody>{linhas}</tbody></table>"


CSS = """
body{font-family:Inter,Arial,sans-serif;color:#14231D;background:#F5F4EE;margin:0}
main{max-width:1080px;margin:0 auto;padding:40px 28px 80px}
h1{font-size:34px;margin:0 0 6px} h2{font-size:24px;margin:44px 0 10px;border-top:2px solid #BFD8CC;padding-top:22px}
h3{font-size:18px;margin:22px 0 8px} p,li{line-height:1.55;color:#3D4A44}
.aviso{background:#FBF1DC;border-left:5px solid #C98A1B;padding:12px 16px;margin:18px 0}
.novo{display:inline-block;background:#14231D;color:#E8B04A;font-size:12px;font-weight:700;padding:2px 8px;border-radius:10px;margin-left:8px;vertical-align:middle}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:16px 0}
.kpi{background:#FCFBF7;border:1px solid #DDE3DB;border-radius:10px;padding:14px}
.kpi b{display:block;font-size:24px;color:#14231D} .kpi span{font-size:13px;color:#5E6B65}
table{border-collapse:collapse;width:100%;font-size:14px;background:#FCFBF7;margin:10px 0}
th{background:#E7ECE4;text-align:left;padding:8px} td{border-top:1px solid #E3E7E1;padding:7px 8px;vertical-align:top}
img{max-width:100%} .fonte{font-size:13px;color:#5E6B65}
"""


def gerar(caminho: str = "relatorio_safrix.html", usina: Usina | None = None, precos: Precos | None = None,
          custos: Custos | None = None, candidatos: pd.DataFrame | None = None, n_cenarios: int = 300,
          tanques: Tancagem | None = None, precos_semanais: list[Precos] | None = None) -> str:
    usina, precos, custos = usina or Usina(), precos or Precos(), custos or Custos()
    regras, versao = carregar_regras()
    mix = otimizar_mix(usina, precos, custos, regras)
    barreiras = preco_das_barreiras(usina, precos, custos, regras)
    flex = valor_da_flexibilidade(usina, precos, custos, regras, n=n_cenarios)
    cand = candidatos if candidatos is not None else candidatos_demo()
    plano = planejar(cand, precos, custos, regras=regras)
    resumo = resumo_nacional(plano)
    pj = Projeto()
    banco = analisar(pj, Divida())
    tanques = tanques or Tancagem()
    ps = precos_semanais or precos_sazonais(precos, 34)
    tanc = valor_da_tancagem(usina, ps, custos=custos, regras=regras, tanques=tanques)
    viaveis = plano[plano["viavel_hoje"]]
    alvo_nome = viaveis.iloc[0]["nome"] if len(viaveis) else plano.iloc[0]["nome"]
    torn = tornado(cand[cand["nome"] == alvo_nome].iloc[0], precos, custos, regras=regras)
    vencidas = regras_desatualizadas(regras)
    meta = metadados(versao, usina, precos, custos, tanques, cand.to_dict("records"))
    cgob_ef = efeito_do_cgob(pj, Divida())

    partes = [f"<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><title>Safrix — relatório de demonstração</title><style>{CSS}</style></head><body><main>"]
    partes.append("<h1>Safrix</h1><p>Otimização de receita e expansão para usinas de etanol e biogás. Relatório gerado em "
                  f"{date.today().strftime('%d/%m/%Y')}.</p>")
    partes.append("<div class='aviso'><b>Dados de demonstração.</b> A usina, os preços, os custos e os locais candidatos são hipóteses "
                  "para mostrar o funcionamento. Os números servem para entender a lógica, não para decidir investimento. "
                  "A base de regras regulatórias tem fonte e data em cada linha; estados sem regra levantada aparecem como “a verificar”.</div>")

    # 1. Plano da semana
    partes.append(f"<h2>1. Plano da semana: {html.escape(usina.nome)} ({usina.uf})</h2>")
    partes.append("<p>O otimizador divide o ATR entre açúcar, anidro e hidratado e decide para onde vai o metano da vinhaça. "
                  "O valor do CBIO entra no preço do etanol; o do CGOB entra no preço de cada rota de biometano, só onde a regra libera.</p>")
    kp = [("Receita da semana", _rs(mix.receita)), ("ATR em açúcar", f"{_num(mix.mix_acucar * 100, 1)}%"),
          ("Biometano vendido", f"{_num(sum(mix.quantidades[k] for k in ['injecao_transporte','distribuidora','gnc_caminhao','rede_local','frota_neea','frota_cgob']))} Nm³"),
          ("Receita por safra (34 sem.)", _mi(mix.receita * 34))]
    partes.append("<div class='kpis'>" + "".join(f"<div class='kpi'><span>{a}</span><b>{b}</b></div>" for a, b in kp) + "</div>")
    df = pd.DataFrame([{"Item": NOMES_VARS[k], "Quantidade": _num(v), "Valor unitário": _rs(mix.valores_unitarios[k], 2),
                        "Receita": _rs(mix.receita_por_item[k])} for k, v in mix.quantidades.items() if v > 0.5])
    partes.append(_tabela(df))
    if mix.alertas:
        partes.append("<ul>" + "".join(f"<li>{html.escape(a)}</li>" for a in mix.alertas) + "</ul>")

    partes.append("<h3>Sinais de investimento <span class='novo'>DIFERENCIAL</span></h3>")
    partes.append("<p>Quanto a usina ganharia por semana com uma unidade a mais de cada capacidade (valor-sombra da otimização). "
                  "Zero quer dizer que a capacidade não é gargalo hoje.</p>")
    sin = pd.DataFrame([{"Capacidade": NOMES_SINAIS.get(k, k), "Ganho por unidade": _rs(v, 2)}
                        for k, v in sorted(mix.sinais.items(), key=lambda kv: -kv[1])])
    partes.append(_tabela(sin))

    # 2. Flexibilidade
    partes.append("<h2>2. Valor da flexibilidade semanal</h2>")
    partes.append(f"<p>Em {n_cenarios} cenários de preço (açúcar, etanol, energia, CBIO, CGOB e diesel), o plano refeito a cada semana "
                  "é comparado com um plano fixo decidido no preço médio.</p>")
    kp = [("Ganho médio por semana", _rs(flex['ganho_semana_medio'])), ("Ganho médio por safra", _mi(flex['ganho_safra_medio'])),
          ("Ganho P10 / P90 por semana", f"{_rs(flex['ganho_semana_p10'])} / {_rs(flex['ganho_semana_p90'])}"),
          ("Receita média semanal", _rs(flex['receita_adaptativa_media']))]
    partes.append("<div class='kpis'>" + "".join(f"<div class='kpi'><span>{a}</span><b>{b}</b></div>" for a, b in kp) + "</div>")
    fig, ax = plt.subplots(figsize=(8, 3))
    g = (flex["receitas_adaptativas"] - flex["receitas_fixas"]) / 1e3
    ax.hist(g, bins=30, color=VERDE)
    ax.set_xlabel("Ganho do replanejamento por semana (R$ mil)"); ax.set_ylabel("Cenários"); _estilo(ax)
    partes.append(_png(fig))

    # 2b. Várias semanas
    partes.append("<h2>2b. Plano da safra, semana a semana, com estoque <span class='novo'>DIFERENCIAL</span></h2>")
    partes.append(f"<p>As semanas ficam ligadas pelos tanques: o etanol pode ser produzido quando está barato e vendido quando sobe, "
                  f"respeitando a capacidade dos tanques ({_num(tanques.cap_anidro_m3)} m³ de anidro e {_num(tanques.cap_hidratado_m3)} m³ de hidratado), "
                  f"o limite de expedição e os contratos. O CBIO é contado na venda. Trajetória de preços de demonstração: {len(ps)} semanas.</p>")
    kp = [("Receita da safra com tanques", _mi(tanc['receita_com_tanques'])), ("Sem poder estocar", _mi(tanc['receita_sem_tanques'])),
          ("Ganho da tancagem", _mi(tanc['ganho_da_tancagem'])), ("CBIOs gerados na safra", _num(tanc['plano']['cbio_gerados'].sum()))]
    partes.append("<div class='kpis'>" + "".join(f"<div class='kpi'><span>{a}</span><b>{b}</b></div>" for a, b in kp) + "</div>")
    pl = tanc["plano"]
    fig, ax = plt.subplots(figsize=(8, 3.2))
    ax.bar(pl["semana"], (pl["venda_anidro"] + pl["venda_hidratado"]) / 1e3, color="#BFD8CC", label="Venda de etanol (mil m³)")
    ax.plot(pl["semana"], (pl["estoque_anidro"] + pl["estoque_hidratado"]) / 1e3, color=ESCURO, lw=2, label="Estoque no fim da semana (mil m³)")
    ax2 = ax.twinx()
    ax2.plot(pl["semana"], [p.hidratado_m3 for p in ps], color=AMBAR, lw=1.5, ls="--", label="Preço do hidratado (R$/m³)")
    ax.set_xlabel("Semana da safra"); _estilo(ax); ax2.spines["top"].set_visible(False)
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3)
    partes.append(_png(fig))

    # 3. Barreiras e rotas
    partes.append(f"<h2>3. Rotas regulatórias em {usina.uf} e preço das barreiras <span class='novo'>DIFERENCIAL</span></h2>")
    sit = situacao_rotas(regras, usina.uf)
    partes.append(_tabela(pd.DataFrame([{"Rota": NOMES_ROTAS[k], "Situação": r.status.replace('_', ' '), "Requisito": r.requisito,
                                         "Norma": r.norma, "Verificado em": r.verificado_em} for k, r in sit.items()])))
    partes.append(f"<p class='fonte'>Base de regras, versão {versao}. Fontes de cada linha no arquivo regras_regulatorias.json.</p>")
    if barreiras:
        partes.append("<p>Quanto a usina ganharia por safra se cada rota hoje “a verificar” fosse confirmada como liberada:</p>")
        partes.append(_tabela(pd.DataFrame([{"Rota": NOMES_ROTAS[b['rota']], "Ganho por semana": _rs(b['ganho_semana']),
                                             "Ganho por safra": _mi(b['ganho_safra']), "Volume usado (Nm³/semana)": _num(b['volume_nm3_semana'])}
                                            for b in barreiras])))

    # 4. Mapa nacional
    partes.append("<h2>4. Planejador nacional de novas plantas <span class='novo'>DIFERENCIAL</span></h2>")
    partes.append("<p>Para cada local candidato, o sistema testa as rotas liberadas no estado, com a frota própria consumindo primeiro, "
                  "e calcula o valor presente líquido (VPL, 15 anos, 12% ao ano). Depois repete com as barreiras retiradas. "
                  "<b>Os locais abaixo são fictícios.</b></p>")
    kp = [("Projetos viáveis hoje", f"{resumo['viaveis_hoje']} de {resumo['candidatos']}"),
          ("Investimento viável hoje", _mi(resumo['investimento_viavel_hoje'])),
          ("Travados só por regra", f"{resumo['travados_por_regra']} ({_mi(resumo['investimento_travado'])})"),
          ("Valor total das barreiras (VPL)", _mi(resumo['valor_total_das_barreiras']))]
    partes.append("<div class='kpis'>" + "".join(f"<div class='kpi'><span>{a}</span><b>{b}</b></div>" for a, b in kp) + "</div>")
    t = plano.copy()
    tab = pd.DataFrame({"Local": t["nome"], "UF": t["uf"], "Nm³/dia": t["nm3_dia"].map(_num),
                        "Melhor rota hoje": t["melhor_rota_hoje"].map(_rota_legivel), "VPL hoje": t["vpl_hoje"].map(_mi),
                        "TIR hoje": t["tir_hoje"].map(lambda x: "—" if pd.isna(x) else f"{_num(x * 100, 1)}%"),
                        "Sem barreira": t["melhor_rota_sem_barreira"].map(_rota_legivel), "VPL sem barreira": t["vpl_sem_barreira"].map(_mi),
                        "Travado por regra": t["travado_por_regra"].map({True: "sim", False: "não"})})
    partes.append(_tabela(tab))
    fig, ax = plt.subplots(figsize=(8, 4))
    y = np.arange(len(t))[::-1]
    ax.barh(y, t["vpl_sem_barreira"] / 1e6, color="#BFD8CC", label="VPL sem barreira")
    ax.barh(y, t["vpl_hoje"] / 1e6, color=[VERDE if v > 0 else AMBAR for v in t["vpl_hoje"]], height=0.5, label="VPL hoje")
    ax.set_yticks(y); ax.set_yticklabels([f"{n} ({u})" for n, u in zip(t["nome"], t["uf"])], fontsize=8)
    ax.axvline(0, color=ESCURO, lw=0.8); ax.set_xlabel("R$ milhões"); ax.legend(frameon=False, fontsize=8, loc="lower right"); _estilo(ax)
    partes.append(_png(fig))

    # 4b. Sensibilidade
    partes.append(f"<h3>Sensibilidade do projeto “{html.escape(alvo_nome)}”</h3>")
    partes.append(f"<p>Cada premissa variada em ±{_num(torn.attrs['variacao'] * 100)}%, mantendo as outras. VPL base: {_mi(torn.attrs['vpl_base'])}. "
                  "As premissas do topo são as que o banco vai querer ver comprovadas.</p>")
    fig, ax = plt.subplots(figsize=(8, 3.6))
    b = torn.attrs["vpl_base"] / 1e6
    yy = np.arange(len(torn))[::-1]
    for y, (_, r) in zip(yy, torn.iterrows()):
        lo, hi = sorted([r["vpl_baixo"] / 1e6, r["vpl_alto"] / 1e6])
        ax.barh(y, hi - lo, left=lo, color=VERDE if r["vpl_alto"] >= r["vpl_baixo"] else AMBAR)
    ax.axvline(b, color=ESCURO, lw=1)
    ax.set_yticks(yy); ax.set_yticklabels(torn["premissa"], fontsize=8); ax.set_xlabel("VPL (R$ milhões)"); _estilo(ax)
    partes.append(_png(fig))
    partes.append("<p class='fonte'>Verde: o VPL sobe quando a premissa sobe. Âmbar: o VPL cai quando a premissa sobe.</p>")

    # 5. Dossiê bancável
    partes.append("<h2>5. Dossiê bancável <span class='novo'>DIFERENCIAL</span></h2>")
    partes.append(f"<p>Projeto de demonstração: {_mi(pj.capex)} de investimento, {_num(pj.nm3_dia)} Nm³/dia, dívida de "
                  f"{_num(Divida().fracao * 100)}% em {Divida().prazo} anos a {_num(Divida().taxa * 100)}% ao ano. "
                  "O índice de cobertura (ICSD) é o caixa do ano dividido pela parcela; bancos costumam pedir pelo menos 1,2 a 1,4.</p>")
    kp = [("ICSD mínimo, cenário mediano", _num(banco['icsd_minimo_p50'], 2)), ("ICSD mínimo, cenário ruim (P10)", _num(banco['icsd_minimo_p10'], 2)),
          ("Chance de algum ano abaixo de 1,0", f"{_num(banco['prob_icsd_abaixo_1'] * 100, 1)}%"),
          ("Dívida máxima com ICSD P10 ≥ 1,3", f"{_mi(banco['divida_maxima_p10'])} ({_num(banco['fracao_divida_maxima'] * 100)}%)")]
    partes.append("<div class='kpis'>" + "".join(f"<div class='kpi'><span>{a}</span><b>{b}</b></div>" for a, b in kp) + "</div>")
    partes.append(f"<p>Vender CGOB aumenta a dívida que o projeto aguenta de {_mi(cgob_ef['divida_sem_cgob'])} para "
                  f"{_mi(cgob_ef['divida_com_cgob'])} (+{_mi(cgob_ef['acrescimo'])}), mesmo com preço do CGOB muito incerto.</p>")
    fig, ax = plt.subplots(figsize=(8, 3.2))
    anos = np.arange(1, pj.anos + 1)
    ax.plot(anos, banco["caixa_p50_ano"] / 1e6, color=VERDE, lw=2, label="Caixa, cenário mediano")
    ax.plot(anos, banco["caixa_p10_ano"] / 1e6, color=AMBAR, lw=2, label="Caixa, cenário ruim (P10)")
    ax.bar(anos, banco["servico_divida"] / 1e6, color=CINZA, alpha=0.5, label="Parcela da dívida")
    ax.set_xlabel("Ano"); ax.set_ylabel("R$ milhões"); ax.legend(frameon=False, fontsize=8); _estilo(ax)
    partes.append(_png(fig))

    # 6. Integridade
    partes.append("<h2>6. Integridade dos atributos <span class='novo'>DIFERENCIAL</span></h2>")
    decl = pd.DataFrame([["L-01", "cgob", 100_000, "Usina"], ["L-01", "neea_frota", 40_000, "Usina"],
                         ["L-02", "cgob", 80_000, "Usina"], ["L-02", "cgob", 30_000, "Trading"],
                         ["L-03", "cbio", 50_000, "Usina"], ["L-03", "cgob", 50_000, "Usina"]],
                        columns=["lote", "atributo", "volume", "titular"])
    med = pd.DataFrame([["L-01", 120_000], ["L-02", 100_000], ["L-03", 50_000]], columns=["lote", "volume_medido"])
    ach = checar(decl, med)
    partes.append("<p>Antes de emitir, o sistema cruza o que foi declarado sobre cada lote com o volume medido. Exemplo com três lotes fictícios:</p>")
    partes.append(_tabela(pd.DataFrame([{"Lote": a.lote, "Nível": a.nivel, "Achado": a.mensagem} for a in ach])))

    # 7. Premissas
    partes.append("<h2>7. Premissas e fontes</h2>")
    partes.append(_tabela(pd.DataFrame([{"Parâmetro": k, "Origem": v} for k, v in FONTES_FATORES.items()])))
    partes.append("<p class='fonte'>Preços: hipóteses de demonstração (nov./2026); hidratado próximo de R$ 2,68/L (Cepea, Ribeirão Preto, jul./2026). "
                  "Custos de investimento: curva de escala com expoente 0,7, a calibrar com orçamentos reais. "
                  "Preço do CGOB: hipótese, pois o mercado está em formação.</p>")
    # 8. Expansão nacional e latino-americana
    partes.append("<h2>8. Expansão no Brasil e na América Latina <span class='novo'>NOVO</span></h2>")
    dp = carregar_paises()
    comp = comparar_paises(dados=dp)
    partes.append("<h3>8a. O mesmo projeto em seis países</h3>")
    partes.append("<p>Planta de referência de 20 mil Nm³/dia de biometano de dejeto suíno. Cada país usa seu preço de gás industrial, "
                  "seus créditos (sem somar certificado e crédito de carbono do mesmo m³), sua taxa de desconto e seu custo de investimento. "
                  "O “gás de equilíbrio” é o preço do gás que zera o VPL. <b>Câmbio, preços e taxas são hipóteses de triagem.</b></p>")
    partes.append(_tabela(pd.DataFrame({"País": comp["nome"], "Biometano": comp["biometano"],
        "Gás hoje (US$/MMBtu)": comp["gas_hoje_usd_mmbtu"].map(lambda v: _num(v, 1)),
        "Gás de equilíbrio (US$/MMBtu)": comp["gas_equilibrio_usd_mmbtu"].map(lambda v: _num(v, 1)),
        "Créditos (R$/Nm³)": comp["creditos_brl_nm3"].map(lambda v: _num(v, 2)),
        "VPL": comp["vpl_brl"].map(_mi), "Prontidão (0–5)": comp["prontidao"].map(lambda v: _num(v, 1))})))
    partes.append(f"<p class='fonte'>Perfis de países: versão {dp['versao']}. Fontes das normas e instrumentos em paises.json "
                  "(CREG, Carbon Pulse, KPMG, CEPAL, Portafolio, El Desconcierto).</p>")

    pol = otimizar_polos(*produtores_demo())
    partes.append("<h3>8b. Polos que agregam produtores pequenos</h3>")
    partes.append("<p>40 granjas fictícias no oeste de Santa Catarina e seis locais possíveis de polo. O sistema escolhe onde abrir centrais "
                  "de purificação, de que tamanho, e quais granjas ligar a cada uma, pagando cada produtor por Nm³ entregue.</p>")
    kp = [("Granjas atendidas", f"{pol['produtores_atendidos']} de {pol['produtores_total']}"), ("Polos abertos", str(len(pol['polos']))),
          ("Renda paga aos produtores", _mi(pol['renda_produtores_ano']) + "/ano"), ("VPL do sistema", _mi(pol['vpl_sistema']))]
    partes.append("<div class='kpis'>" + "".join(f"<div class='kpi'><span>{a}</span><b>{b}</b></div>" for a, b in kp) + "</div>")
    prod, locs = produtores_demo()
    fig, ax = plt.subplots(figsize=(8, 4.2))
    cores = [VERDE, AMBAR, "#3C6E9F", "#8E4E8A", ESCURO, CINZA]
    lig = pol["ligacoes"].merge(prod[["nome", "lat", "lon"]], left_on="produtor", right_on="nome")
    for k, (_, h) in enumerate(pol["polos"].iterrows()):
        sub = lig[lig["polo"] == h["polo"]]
        for _, g in sub.iterrows():
            ax.plot([g["lon"], h["lon"]], [g["lat"], h["lat"]], color=cores[k % 6], lw=0.8, alpha=0.6)
        ax.scatter(sub["lon"], sub["lat"], s=sub["nm3_dia"] / 12, color=cores[k % 6], alpha=0.85)
        ax.scatter([h["lon"]], [h["lat"]], marker="s", s=140, color=cores[k % 6], edgecolor=ESCURO, zorder=5)
        ax.annotate(f"{h['polo']} ({_num(h['porte_nm3_dia'])} Nm³/d)", (h["lon"], h["lat"]), xytext=(6, 8), textcoords="offset points", fontsize=8)
    fora = prod[~prod["nome"].isin(lig["produtor"])]
    ax.scatter(fora["lon"], fora["lat"], s=fora["nm3_dia"] / 12, facecolors="none", edgecolors=CINZA, label="Não ligada")
    nao_abertos = locs[~locs["nome"].isin(pol["polos"]["polo"])]
    ax.scatter(nao_abertos["lon"], nao_abertos["lat"], marker="s", s=60, facecolors="none", edgecolors=CINZA, label="Local não escolhido")
    ax.set_xlabel("Longitude"); ax.set_ylabel("Latitude"); ax.legend(frameon=False, fontsize=8, loc="lower left"); _estilo(ax)
    partes.append(_png(fig))
    partes.append(_tabela(pd.DataFrame({"Polo": pol["polos"]["polo"], "Porte (Nm³/dia)": pol["polos"]["porte_nm3_dia"].map(_num),
        "Ocupação": pol["polos"]["ocupacao"].map(lambda v: f"{_num(v * 100)}%"), "Granjas": pol["polos"]["produtores"],
        "Investimento": pol["polos"]["capex"].map(_mi)})))

    partes.append("<h3>8c. Carteira de expansão</h3>")
    proj = montar_projetos(plano, pol, comp)
    cart = otimizar_carteira(proj, [250e6] * 5)
    partes.append("<p>Projetos do planejador nacional, dos polos e das plantas de referência nos outros países, com R$ 250 milhões por ano "
                  "durante 5 anos. O investimento de cada projeto se divide entre o ano de início (60%) e o seguinte (40%). "
                  "Países sem regra pronta só entram a partir do ano em que a regra é esperada.</p>")
    if len(cart["plano"]):
        partes.append(_tabela(pd.DataFrame({"Projeto": cart["plano"]["id"], "País": cart["plano"]["pais"], "Início": cart["plano"]["ano_inicio"].map(lambda v: f"ano {v}"),
            "Investimento": cart["plano"]["capex"].map(_mi), "VPL": cart["plano"]["vpl"].map(_mi)})))
    if len(cart["fora"]):
        partes.append("<p>Ficaram de fora:</p>")
        partes.append(_tabela(pd.DataFrame({"Projeto": cart["fora"]["id"], "País": cart["fora"]["pais"], "VPL": cart["fora"]["vpl"].map(_mi), "Motivo": cart["fora"]["motivo"]})))
    partes.append("<p class='fonte'>Com as premissas atuais, os projetos fora do Brasil não fecham: o gás de equilíbrio está acima do preço do gás local. "
                  "Eles entram na carteira quando o preço do gás, os créditos ou o custo de investimento mudam, o que o sistema recalcula.</p>")

    partes.append("<h3>8d. Dívida em moeda local ou em dólar</h3>")
    md = comparar_moeda_divida(pj)
    partes.append("<p>Bancos multilaterais costumam emprestar em dólar a juro menor, mas a receita do projeto é em moeda local. "
                  "O sistema mede o efeito do câmbio na cobertura da dívida.</p>")
    partes.append(_tabela(pd.DataFrame({"Dívida": md["divida"], "Juro": md["juro"].map(lambda v: f"{_num(v * 100, 1)}%"),
        "ICSD mínimo mediano": md["icsd_min_p50"].map(lambda v: _num(v, 2)), "ICSD mínimo P10": md["icsd_min_p10"].map(lambda v: _num(v, 2)),
        "Chance de ano abaixo de 1,0": md["prob_abaixo_1"].map(lambda v: f"{_num(v * 100, 1)}%"), "Dívida máxima": md["divida_maxima"].map(_mi)})))

    # 9. Auditoria
    partes.append("<h2>9. Rastreabilidade</h2>")
    if vencidas:
        partes.append(f"<div class='aviso'>{len(vencidas)} regra(s) verificada(s) há mais de 180 dias: reconferir antes de decidir.</div>")
    partes.append(_tabela(pd.DataFrame([{"Campo": k, "Valor": v} for k, v in meta.items()])))
    partes.append("<p class='fonte'>A impressão digital (SHA-256) muda se qualquer entrada mudar: com ela, o mesmo resultado pode ser refeito e conferido.</p>")
    partes.append("</main></body></html>")
    texto = "".join(partes)
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(texto)
    return caminho
