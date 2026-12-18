"""Pacote para a certificadora: o P10 do lastro acerta o que promete?

O lastro é o P10 do valor da carteira: em 9 de cada 10 safras o valor
realizado deve ficar acima dele. A certificadora não precisa acreditar no
modelo; precisa ver o teste:

* `backtest_cobertura`: para cada safra passada (ou simulada fora da
  amostra), compara o realizado com o P10 previsto antes da safra.
  Taxa de "furos" esperada: 10%. Teste binomial e intervalo de confiança.
* `teste_kupiec`: razão de verossimilhança clássica de cobertura (usada em
  VaR bancário). Rejeitar = o modelo erra a frequência de furos.
* `relatorio`: texto em Markdown pronto para anexar ao dossiê.
"""
from __future__ import annotations

import numpy as np
from scipy import stats

from safrix_lastro import calcular_lastro, simular_lastro
from safrix_parametros import Precos, Usina


def teste_kupiec(furos: int, n: int, p: float = 0.10) -> dict:
    if n == 0:
        return {"lr": float("nan"), "p_valor": float("nan")}
    x = furos
    phat = min(max(x / n, 1e-12), 1 - 1e-12)
    lr = -2 * ((n - x) * np.log(1 - p) + x * np.log(p) - (n - x) * np.log(1 - phat) - x * np.log(phat))
    return {"lr": float(lr), "p_valor": float(1 - stats.chi2.cdf(lr, 1))}


def backtest_cobertura(previsto_p10: list[float], realizado: list[float], p: float = 0.10) -> dict:
    prev, real = np.asarray(previsto_p10, float), np.asarray(realizado, float)
    furos = real < prev
    n, x = len(prev), int(furos.sum())
    ic = stats.binomtest(x, n, p).proportion_ci(0.9) if n else None
    k = teste_kupiec(x, n, p)
    return {"n": n, "furos": x, "taxa": x / n if n else float("nan"), "esperada": p,
            "ic90": (float(ic.low), float(ic.high)) if ic else None, **k,
            "aprovado": bool(n and k["p_valor"] > 0.05),
            "folga_media": float(np.mean(real / prev - 1)) if n else float("nan")}


def backtest_simulado(usina: Usina | None = None, precos: Precos | None = None, safras: int = 200,
                      n_cenarios: int = 300, seed: int = 100) -> tuple[dict, list[float], list[float]]:
    """Fora da amostra: P10 calculado com uma semente, safras 'reais' sorteadas com outras.

    Valor realizado = soma dos ativos da safra sorteada aos seus preços, com os mesmos descontos.
    """
    usina, precos = usina or Usina(), precos or Precos()
    lastro = calcular_lastro(simular_lastro(usina, precos, n=n_cenarios, seed=seed))
    reais = simular_lastro(usina, precos, n=safras, seed=seed + 1)
    from safrix_lastro import DESCONTOS
    valores = np.zeros(len(next(iter(reais.quantidades.values()))))
    for a, d in DESCONTOS.items():
        if a == "cgob":      # fora do lastro padrão
            continue
        valores += reais.quantidades[a] * reais.precos[a] * (1 - d)
    prev = [lastro.total] * len(valores)
    return backtest_cobertura(prev, list(valores)), prev, list(valores)


def relatorio(res: dict, titulo: str = "Teste de cobertura do lastro (P10)") -> str:
    ic = res["ic90"]
    veredito = ("O modelo NÃO foi rejeitado: a frequência de safras abaixo do lastro é compatível com 10%."
                if res["aprovado"] else
                "O modelo FOI rejeitado: a frequência de safras abaixo do lastro difere de 10%; recalibrar.")
    return "\n".join([
        f"# {titulo}", "",
        f"- Safras testadas: {res['n']}",
        f"- Safras com valor abaixo do lastro (furos): {res['furos']} ({res['taxa']:.0%}; esperado {res['esperada']:.0%})",
        f"- Intervalo de 90% da taxa de furos: {ic[0]:.0%} a {ic[1]:.0%}" if ic else "- Intervalo: n/d",
        f"- Teste de Kupiec: LR = {res['lr']:.2f}, p-valor = {res['p_valor']:.2f}",
        f"- Folga média do realizado sobre o lastro: {res['folga_media']:.0%}", "",
        veredito, "",
        "Método: o lastro de cada safra foi fixado antes de a safra acontecer; o realizado vem de dados medidos "
        "(ou, neste teste, de safras simuladas com sementes independentes). Com histórico real, a mesma rotina "
        "roda sobre RegistroLastro.historico().",
    ])
