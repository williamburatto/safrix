"""Linha de comando do Safrix.

Subcomandos:
  relatorio   relatório HTML completo (todos os módulos)
  mix         plano de uma semana (JSON)
  safra       plano de várias semanas com estoque (CSV)
  expansao    ranking de locais candidatos (CSV)
  regras      situação das rotas num estado
  banco       dossiê bancável de um projeto (JSON)
  paises      o mesmo projeto comparado em países da América Latina
  polos       onde abrir centrais que agregam produtores pequenos (CSV e GeoJSON)
  carteira    quais projetos fazer, em que ano, com o orçamento disponível

Exemplos:
  python safrix_cli.py relatorio --saida relatorio.html
  python safrix_cli.py mix --config usina_exemplo.json
  python safrix_cli.py safra --config usina_exemplo.json --precos-semanais precos.csv --saida plano.csv
  python safrix_cli.py expansao --candidatos candidatos_exemplo.csv
  python safrix_cli.py regras --uf PE
"""
from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

from safrix_parametros import Usina, Precos, Custos
from safrix_horizonte import Tancagem, planejar_horizonte, precos_sazonais
from safrix_configuracao import carregar, ConfigInvalida
from safrix_regulatorio import carregar_regras, situacao_rotas, NOMES_ROTAS
from safrix_otimizador import otimizar_mix
from safrix_expansao import planejar, candidatos_demo, resumo_nacional
from safrix_bancavel import Projeto, Divida, analisar
from safrix_auditoria import metadados
from safrix_paises import comparar_paises, ProjetoReferencia
from safrix_polos import otimizar_polos, produtores_demo, PremissasPolo
from safrix_carteira import montar_projetos, otimizar_carteira
from safrix_geo import geojson_pontos, salvar_geojson


def _config(a):
    if getattr(a, "config", None):
        return carregar(a.config)
    u = Usina(uf=getattr(a, "uf", "SP").upper())
    return u, Precos(), Custos(), Tancagem()


def _precos_semanais(caminho: str, base: Precos) -> list[Precos]:
    """CSV com uma linha por semana; colunas com nomes de Precos (as ausentes usam o preço base)."""
    df = pd.read_csv(caminho)
    validas = set(base.dict())
    extras = set(df.columns) - validas - {"semana"}
    if extras:
        raise ConfigInvalida(f"Colunas desconhecidas no CSV de preços: {sorted(extras)}")
    return [Precos(**{**base.dict(), **{k: float(v) for k, v in r.items() if k in validas}}) for r in df.to_dict("records")]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="safrix", description="Otimização de receita e expansão de usinas de bioenergia")
    sub = ap.add_subparsers(dest="cmd")

    r = sub.add_parser("relatorio", help="relatório HTML completo")
    r.add_argument("--config"); r.add_argument("--uf", default="SP"); r.add_argument("--candidatos")
    r.add_argument("--precos-semanais"); r.add_argument("--cenarios", type=int, default=300)
    r.add_argument("--saida", default="relatorio_safrix.html")

    m = sub.add_parser("mix", help="plano de uma semana")
    m.add_argument("--config"); m.add_argument("--uf", default="SP")

    s = sub.add_parser("safra", help="plano de várias semanas com estoque")
    s.add_argument("--config"); s.add_argument("--uf", default="SP"); s.add_argument("--precos-semanais")
    s.add_argument("--semanas", type=int, default=34); s.add_argument("--saida", default="plano_safra.csv")

    e = sub.add_parser("expansao", help="ranking de locais candidatos")
    e.add_argument("--candidatos"); e.add_argument("--saida", default="ranking_locais.csv")

    g = sub.add_parser("regras", help="situação das rotas num estado")
    g.add_argument("--uf", required=True)

    b = sub.add_parser("banco", help="dossiê bancável")
    b.add_argument("--capex", type=float); b.add_argument("--nm3-dia", type=float); b.add_argument("--fracao-divida", type=float)

    pa = sub.add_parser("paises", help="comparar o mesmo projeto em vários países")
    pa.add_argument("--substrato", default="dejeto suíno"); pa.add_argument("--nm3-dia", type=float, default=20_000)
    pa.add_argument("--saida", default="comparacao_paises.csv")

    po = sub.add_parser("polos", help="centrais que agregam produtores pequenos")
    po.add_argument("--produtores", help="CSV: nome, lat, lon, nm3_dia, substrato")
    po.add_argument("--locais", help="CSV: nome, lat, lon")
    po.add_argument("--pais", default="BR"); po.add_argument("--pagamento", type=float, help="R$ por Nm3 pago ao produtor")
    po.add_argument("--km-max", type=float); po.add_argument("--saida", default="polos")

    ca = sub.add_parser("carteira", help="carteira de expansão com orçamento")
    ca.add_argument("--projetos", help="CSV: id, pais, capex, vpl, ano_min (sem isso, usa os módulos de demonstração)")
    ca.add_argument("--orcamento", type=float, default=250e6, help="orçamento por ano, R$")
    ca.add_argument("--anos", type=int, default=5); ca.add_argument("--teto-pais", type=float)
    ca.add_argument("--saida", default="carteira.csv")

    pi = sub.add_parser("piloto", help="piloto sombra: ganho medido com dados do ERP/GAtec")
    pi.add_argument("--pasta", help="pasta com as exportações (sem isso, gera dados de demonstração)")
    pi.add_argument("--mapeamentos", nargs="+", default=["gatec_exportacao", "senior_erp_exportacao"],
                    help="nomes ou caminhos dos mapeamentos JSON")
    pi.add_argument("--unidade", default="U01"); pi.add_argument("--saida", default="piloto_sombra.csv")

    la = sub.add_parser("lastro", help="lastro para CPR: P10, limite e testes de estresse")
    la.add_argument("--config"); la.add_argument("--uf", default="SP"); la.add_argument("--qualidade", type=float, default=0.95)
    la.add_argument("--cenarios", type=int, default=300); la.add_argument("--historico", type=int, default=0,
                    help="safras já entregues dentro da previsão (0 a 3)")

    ro = sub.add_parser("rotas", help="novas rotas de combustível: viabilidade por país")
    ro.add_argument("--etanol", type=float, default=250_000, help="m³ de etanol por safra")
    ro.add_argument("--cana", type=float, default=4_000_000, help="t de cana por safra")
    ro.add_argument("--saida", default="rotas_combustiveis.csv")

    sa = sub.add_parser("saude", help="gargalos financeiros de um grupo, termômetro de crise e caminho de volta")
    sa.add_argument("--selic", type=float); sa.add_argument("--divida", type=float, help="dívida líquida em R$ mi")
    es = sub.add_parser("estruturacao", help="diagnóstico de maturidade e plano de 12 meses para usinas pequenas")
    es.add_argument("--respostas", help="JSON {dimensao: [true, false, true]} (sem isso, demonstração)")
    es.add_argument("--receita", type=float, default=420.0); es.add_argument("--divida", type=float, default=260.0)

    sub.add_parser("verificar", help="confere se todos os arquivos do Safrix estão no repositório")
    pr = sub.add_parser("premissas", help="lista as premissas a confirmar e o que está vencido")
    pr.add_argument("--prioridade", type=int, choices=[1, 2, 3]); pr.add_argument("--md", help="salva a lista em Markdown")

    pv = sub.add_parser("previsao", help="previsão de preços com backtest e plano robusto ao risco")
    pv.add_argument("--historico", help="CSV semanal com acucar_t, anidro_m3, hidratado_m3, cbio (sem isso, demonstração)")
    pv.add_argument("--semanas", type=int, default=4); pv.add_argument("--aversao", type=float, default=0.5)

    bd = sub.add_parser("biodigestor", help="gêmeo digital: calibra com medições e prevê o metano")
    bd.add_argument("--medicoes", help="CSV com vazao_m3, metano_nm3 (opcional s1_entrada)")
    bd.add_argument("--dias", type=int, default=60); bd.add_argument("--vazao", type=float, default=1000.0)

    me = sub.add_parser("medicao", help="verifica leituras assinadas e calcula a intensidade de carbono")
    me.add_argument("--leituras", help="JSON com leituras e chaves públicas (sem isso, demonstração)")

    mo = sub.add_parser("monitor", help="triagem de textos normativos (um ato por linha)")
    mo.add_argument("--textos", help="arquivo de texto, um ato por parágrafo")

    ce = sub.add_parser("certificacao", help="teste de cobertura do P10 do lastro para a certificadora")
    ce.add_argument("--safras", type=int, default=200); ce.add_argument("--saida", default="certificacao_lastro.md")

    dm = sub.add_parser("modelo", help="gera a documentação do Modelo de Dados da Usina")
    dm.add_argument("--pasta", default=".")

    # Compatibilidade com a versão 0.1: sem subcomando = relatório
    a = ap.parse_args(argv if argv is not None else (sys.argv[1:] or ["relatorio"]))
    if a.cmd is None:
        a = ap.parse_args(["relatorio"])
    try:
        if a.cmd == "verificar":
            from safrix_instalacao import verificar as verificar_instalacao
            r = verificar_instalacao()
            print(f"{r['total'] - len(r['faltam'])} de {r['total']} arquivos necessários presentes.")
            for f in r["faltam"]:
                print(f"  FALTA: {f}")
            for av in r["avisos"]:
                print(f"  aviso: {av}")
            return 0 if r["ok"] else 1
        if a.cmd == "saude":
            from dataclasses import replace as _r
            from safrix_saude import diagnosticar, estressar, grupo_demo, trajetoria
            g = grupo_demo()
            g = _r(g, selic=a.selic if a.selic is not None else g.selic,
                   divida_liquida_mi=a.divida if a.divida is not None else g.divida_liquida_mi)
            d = diagnosticar(g)
            for gg in d["gargalos"]:
                print(f"[{gg['gravidade'].upper()}] {gg['tema']}: {gg['texto']}\n    -> {gg['acao']}")
            e = estressar(g)
            print(f"\nChance de passar do limite em 12 meses: {e['prob_rompe_limite']:.0%}")
            print("\nAlavancagem no fim de cada ano:\n" + trajetoria(g).round(2).to_string())
            return 0
        if a.cmd == "estruturacao":
            from safrix_estruturacao import PerfilUsina, diagnosticar as dg, plano_12_meses, prontidao_credito, respostas_demo, resumo
            resp = json.load(open(a.respostas, encoding="utf-8")) if a.respostas else respostas_demo()
            d = dg(resp)
            print(d[["nome", "nivel", "nivel_nome", "proximo_passo"]].to_string(index=False))
            print("\n" + prontidao_credito(d)["mensagem"])
            p = plano_12_meses(d, PerfilUsina(receita_mi=a.receita, divida_mi=a.divida))
            print("\n" + p[["mes_inicio", "mes_fim", "acao", "custo_mil", "valor_ano_mil"]].round(0).to_string(index=False))
            r = resumo(p)
            print(f"\n{r['acoes']} ações em 12 meses: custo R$ {r['custo_mil']:.0f} mil, valor estimado R$ {r['valor_ano_mil']:.0f} mil por ano")
            return 0
        if a.cmd == "premissas":
            from safrix_premissas import markdown, tabela, verificar
            if a.md:
                open(a.md, "w", encoding="utf-8").write(markdown()); print(f"Salvo em {a.md}")
            df = tabela(a.prioridade)
            print(df[["prioridade", "tema", "nome", "situacao", "acao"]].to_string(index=False))
            av = verificar()
            print("\nAvisos:" if av else "\nSem avisos.")
            for x in av:
                print("  -", x)
            return 0
        if a.cmd in ("previsao", "biodigestor", "medicao", "monitor", "certificacao"):
            return _comandos_v07(a)
        if a.cmd == "piloto":
            from safrix_conectores import ConectorArquivo, carregar_mapeamento, juntar
            from safrix_piloto import avaliar_piloto, gerar_exportacoes_demo, montar_semanas
            pasta = a.pasta
            if not pasta:
                pasta = "exportacoes_demo"
                gerar_exportacoes_demo(pasta)
                print("Sem --pasta: exportações fictícias geradas em", pasta)
            ext = juntar(*[ConectorArquivo(carregar_mapeamento(m), pasta).extrair() for m in a.mapeamentos])
            print(f"Qualidade dos dados: {100 * ext.qualidade():.1f}% ({len(ext.graves)} problemas graves)")
            for pr in ext.graves[:10]:
                print("  -", pr.entidade, pr.linha, pr.campo or "", pr.mensagem)
            res = avaliar_piloto(montar_semanas(ext, a.unidade))
            res.tabela.to_csv(a.saida, index=False)
            r = res.resumo()
            print(f"Semanas: {r['semanas']} | ganho medido: R$ {r['ganho_medido']:,.0f} ({r['ganho_pct']:.2f}% da receita) | "
                  f"IC 90%: R$ {r['ic90'][0]:,.0f} a R$ {r['ic90'][1]:,.0f} | teto com preço perfeito: R$ {r['teto_informacao_perfeita']:,.0f}")
            print("Tabela semanal salva em", a.saida)
            return 0
        if a.cmd == "lastro":
            from safrix_lastro import (calcular_lastro, fator_historico, limite_credito, nota_risco, simular_lastro,
                                 testes_de_estresse)
            u, p, c, t = _config(a)
            sim = simular_lastro(u, p, c, n=a.cenarios)
            L = calcular_lastro(sim)
            nota = nota_risco(a.qualidade, L, u.neea_hidratado, True)
            lim = limite_credito(L, fator_historico([{"erro": 0.0}] * a.historico), nota)
            est = testes_de_estresse(sim, lim["limite"])
            print(f"Lastro (P10 da carteira, com descontos): R$ {L.total:,.0f}  |  mediana com descontos: R$ {L.total_p50:,.0f}")
            for at, d in L.por_ativo.items():
                print(f"  {at:15s} R$ {d['lastro']:>16,.0f}  ({100 * L.participacao()[at]:.1f}%)")
            print(f"Nota de risco: {nota:.0f}  |  limite: R$ {lim['limite']:,.0f}  (histórico {lim['f_hist']:.2f}, nota {lim['f_nota']:.2f})")
            for k, v in est["choques"].items():
                print(f"  estresse {k:24s} R$ {v['lastro']:>16,.0f}  {'cobre' if v['cobre'] else 'NÃO cobre'}")
            return 0
        if a.cmd == "rotas":
            from safrix_rotas import BaseUsina, comparar, radar
            df = comparar(BaseUsina(cana_t_safra=a.cana, etanol_m3_ano=a.etanol))
            df.to_csv(a.saida, index=False)
            for _, r in df.iterrows():
                if not r["elegivel"]:
                    print(f"  {r['rota']:11s} {r['mercado']:13s} NÃO ELEGÍVEL")
                    continue
                print(f"  {r['rota']:11s} {r['mercado']:13s} VPL R$ {r['vpl'] / 1e6:8,.0f} mi | "
                      f"P(VPL>0) {100 * r['prob_vpl_positivo']:3.0f}% | R$ {r['r_por_t_cana']:6.2f}/t de cana | "
                      f"preço atual {r['preco_atual']:,.0f} x equilíbrio {r['preco_equilibrio']:,.0f}")
            rv = radar()
            for _, r in rv[rv["revisar"]].iterrows():
                print(f"  revisar: {r['mercado']} (informação de {r['atualizado']})")
            print("Tabela completa em", a.saida)
            return 0
        if a.cmd == "modelo":
            from pathlib import Path
            from safrix_modelo import documentacao_markdown, json_schema
            d = Path(a.pasta); d.mkdir(parents=True, exist_ok=True)
            (d / "modelo_dados_usina.md").write_text(documentacao_markdown(), encoding="utf-8")
            (d / "modelo_dados_usina.schema.json").write_text(json.dumps(json_schema(), ensure_ascii=False, indent=2), encoding="utf-8")
            print("Documentação do modelo salva em", d)
            return 0
        if a.cmd == "relatorio":
            from safrix_relatorio import gerar
            u, p, c, t = _config(a)
            cand = pd.read_csv(a.candidatos) if a.candidatos else None
            ps = _precos_semanais(a.precos_semanais, p) if a.precos_semanais else None
            print("Relatório salvo em", gerar(a.saida, u, p, c, cand, a.cenarios, t, ps))
        elif a.cmd == "mix":
            u, p, c, t = _config(a)
            regras, versao = carregar_regras()
            res = otimizar_mix(u, p, c, regras)
            print(json.dumps({"status": res.status, "receita_semana": res.receita, "quantidades": res.quantidades,
                              "sinais_de_investimento": res.sinais, "alertas": res.alertas,
                              "auditoria": metadados(versao, u, p, c)}, ensure_ascii=False, indent=2))
        elif a.cmd == "safra":
            u, p, c, t = _config(a)
            ps = _precos_semanais(a.precos_semanais, p) if a.precos_semanais else precos_sazonais(p, a.semanas)
            res = planejar_horizonte(u, ps, c, tanques=t)
            if res["status"] != "otimo":
                sys.exit(f"Plano inviável: {res.get('mensagem')}")
            res["plano"].round(2).to_csv(a.saida, index=False)
            print("Receita da safra: R$ " + f"{res['receita']:,.0f}".replace(",", ".") + f". Plano salvo em {a.saida}")
        elif a.cmd == "expansao":
            cand = pd.read_csv(a.candidatos) if a.candidatos else candidatos_demo()
            pl = planejar(cand)
            pl.to_csv(a.saida, index=False)
            print(json.dumps(resumo_nacional(pl), ensure_ascii=False, indent=2)); print("Ranking salvo em", a.saida)
        elif a.cmd == "regras":
            regras, versao = carregar_regras()
            for rota, reg in situacao_rotas(regras, a.uf).items():
                print(f"{NOMES_ROTAS[rota]:45s} {reg.status:13s} {reg.norma} (verificado em {reg.verificado_em})")
            print(f"Base de regras: versão {versao}")
        elif a.cmd == "banco":
            pj = Projeto()
            if a.capex: pj.capex = a.capex
            if a.nm3_dia: pj.nm3_dia = a.nm3_dia
            d = Divida()
            if a.fracao_divida: d.fracao = a.fracao_divida
            res = analisar(pj, d)
            print(json.dumps({k: v for k, v in res.items() if isinstance(v, float)}, ensure_ascii=False, indent=2))
        elif a.cmd == "paises":
            comp = comparar_paises(ProjetoReferencia(substrato=a.substrato, nm3_dia=a.nm3_dia))
            comp.round(3).to_csv(a.saida, index=False)
            print(comp[["nome", "gas_hoje_usd_mmbtu", "gas_equilibrio_usd_mmbtu", "vpl_brl", "prontidao"]].round(2).to_string(index=False))
            print("Comparação salva em", a.saida)
        elif a.cmd == "polos":
            prod, locs = produtores_demo()
            if a.produtores: prod = pd.read_csv(a.produtores)
            if a.locais: locs = pd.read_csv(a.locais)
            pr = PremissasPolo()
            if a.pagamento is not None: pr.pagamento_produtor_nm3 = a.pagamento
            if a.km_max: pr.km_max = a.km_max
            res = otimizar_polos(prod, locs, a.pais.upper(), pr)
            if res["status"] not in ("otimo", "limite de tempo"):
                sys.exit(f"Sem solução: {res.get('mensagem')}")
            res["polos"].to_csv(a.saida + "_centrais.csv", index=False)
            res["ligacoes"].to_csv(a.saida + "_ligacoes.csv", index=False)
            lig = res["ligacoes"].merge(prod[["nome", "lat", "lon"]], left_on="produtor", right_on="nome")
            salvar_geojson(geojson_pontos(lig, ["produtor", "polo", "nm3_dia", "km"]), a.saida + "_produtores.geojson")
            salvar_geojson(geojson_pontos(res["polos"], ["polo", "porte_nm3_dia", "produtores"]), a.saida + "_centrais.geojson")
            print(json.dumps({k: v for k, v in res.items() if isinstance(v, (int, float, str))}, ensure_ascii=False, indent=2))
            print(f"Arquivos salvos com o prefixo '{a.saida}' (CSV e GeoJSON).")
        elif a.cmd == "carteira":
            if a.projetos:
                proj = pd.read_csv(a.projetos)
            else:
                proj = montar_projetos(planejar(candidatos_demo()), otimizar_polos(*produtores_demo()), comparar_paises())
            res = otimizar_carteira(proj, [a.orcamento] * a.anos, teto_pais=a.teto_pais)
            res["plano"].to_csv(a.saida, index=False)
            print(res["plano"][["id", "pais", "ano_inicio"]].to_string(index=False))
            print("VPL total descontado: R$ " + f"{res.get('vpl_total', 0):,.0f}".replace(",", ".") + f". Plano salvo em {a.saida}")
    except ConfigInvalida as erro:
        sys.exit(str(erro))


def _comandos_v07(a):
    import numpy as np
    if a.cmd == "previsao":
        from safrix_previsao import PRODUTOS_PRECO, ModeloPreco, backtest, cenarios_previstos, gerar_historico, plano_robusto
        h = pd.read_csv(a.historico) if a.historico else gerar_historico()
        for k in PRODUTOS_PRECO:
            b = backtest(h[k].to_numpy(), inicio=max(52, len(h) - 40), h=a.semanas)
            q = ModeloPreco().ajustar(h[k].to_numpy()).prever(a.semanas).iloc[-1]
            print(f"{k:14s} P10 {q['q10']:9.1f}  P50 {q['q50']:9.1f}  P90 {q['q90']:9.1f}  | erro {b['mape_modelo'].mean():.1%} "
                  f"x ingênuo {b['mape_ingenuo'].mean():.1%}  cobertura 80%: {b['cobertura_80']:.0%}"
                  + ("" if b["ganha_do_ingenuo"] else "  -> use o ingênuo"))
        r = plano_robusto(Usina(), cenarios_previstos(h, h=a.semanas), aversao=a.aversao)
        print(r["tabela"].head(5).round({"media": 0, "cvar": 0, "p10": 0, "objetivo": 0, "mix_acucar": 2}).to_string(index=False))
    elif a.cmd == "biodigestor":
        from safrix_biodigestor import Planta, calibrar, medicoes_demo, prever, volume_garantido
        med = pd.read_csv(a.medicoes) if a.medicoes else medicoes_demo()[0]
        p, info = calibrar(med, Planta())
        print(json.dumps(info, ensure_ascii=False, indent=2))
        pv = prever(p, Planta(), med["vazao_m3"].to_numpy(), np.full(a.dias, a.vazao), sigma_obs_rel=info["sigma_rel"], n=40)
        print(json.dumps(volume_garantido(pv), indent=2))
    elif a.cmd == "medicao":
        from safrix_medicao import agregar_leituras, demo, intensidade_carbono, verificar
        if a.leituras:
            d = json.load(open(a.leituras, encoding="utf-8")); leit, chaves = d["leituras"], d["chaves_publicas"]
        else:
            leit, chaves = demo()
        v = verificar(leit, chaves, passo_horas=24)
        print(f"Leituras válidas: {v['n_validas']}/{v['n_total']}. Problemas: {len(v['problemas'])}")
        for pb in v["problemas"][:20]:
            print("  ", pb)
        print(intensidade_carbono(agregar_leituras(v["validas"]))[["ic_gco2e_mj", "reducao_vs_diesel", "tco2e_evitadas"]].round(2).to_string())
    elif a.cmd == "monitor":
        from safrix_monitor_regras import TEXTOS_DEMO, triar
        textos = [t.strip() for t in open(a.textos, encoding="utf-8").read().split("\n\n") if t.strip()] if a.textos else TEXTOS_DEMO
        for al in triar(textos):
            print(f"[{al.prioridade.upper()}] {al.titulo}: {al.motivo}")
    elif a.cmd == "certificacao":
        from safrix_certificacao import backtest_simulado, relatorio
        res, _, _ = backtest_simulado(safras=a.safras)
        open(a.saida, "w", encoding="utf-8").write(relatorio(res))
        print(relatorio(res))


if __name__ == "__main__":
    main()
