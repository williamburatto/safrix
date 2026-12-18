"""Leitura e validação da configuração de uma usina (arquivo JSON).

Formato:
{
  "usina":  {"nome": "...", "uf": "SP", "cana_t": 120000, ...},
  "precos": {"acucar_t": 1750, ...},
  "custos": {"upgrading": 0.35, ...},
  "tanques": {"cap_anidro_m3": 15000, ...}
}
Qualquer chave omitida usa o valor padrão. Chave desconhecida ou valor
fora da faixa gera erro com a lista de problemas, para que dados errados
não produzam um plano silenciosamente errado.
"""
from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path

from safrix_parametros import Usina, Precos, Custos
from safrix_horizonte import Tancagem

UFS = {"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR",
       "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"}
FRACOES = {"frota_convertivel", "fracao_elegivel", "eficiencia_motor"}


class ConfigInvalida(ValueError):
    pass


def _montar(cls, dados: dict, secao: str, problemas: list[str]):
    validos = {f.name for f in fields(cls)}
    for k in dados:
        if k not in validos:
            problemas.append(f"[{secao}] chave desconhecida: '{k}'")
    obj = cls(**{k: v for k, v in dados.items() if k in validos})
    for f in fields(cls):
        val = getattr(obj, f.name)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        if val < 0:
            problemas.append(f"[{secao}] '{f.name}' não pode ser negativo ({val})")
        if f.name in FRACOES and val > 1:
            problemas.append(f"[{secao}] '{f.name}' deve estar entre 0 e 1 ({val})")
    return obj


def validar(usina: Usina, precos: Precos, tanques: Tancagem, problemas: list[str]) -> None:
    if usina.uf.upper() not in UFS:
        problemas.append(f"[usina] UF inválida: '{usina.uf}'")
    if usina.acucar_min_t > usina.cap_acucar_t:
        problemas.append("[usina] açúcar contratado maior que a capacidade da fábrica")
    if usina.cap_anidro_m3 > usina.cap_destilaria_m3:
        problemas.append("[usina] desidratação maior que a destilaria: confira as unidades (m3 por semana)")
    if not 80 <= usina.atr_kg_t <= 180:
        problemas.append(f"[usina] ATR de {usina.atr_kg_t} kg/t fora da faixa usual (80–180): confira")
    if not 40 <= usina.neea_anidro <= 90 or not 40 <= usina.neea_hidratado <= 90:
        problemas.append("[usina] nota de eficiência fora da faixa usual (40–90 g CO2e/MJ): confira")
    if tanques.estoque_inicial_anidro > tanques.cap_anidro_m3 or tanques.estoque_inicial_hidratado > tanques.cap_hidratado_m3:
        problemas.append("[tanques] estoque inicial maior que a capacidade do tanque")
    for rota, cap in usina.cap_rota_nm3.items():
        if cap < 0:
            problemas.append(f"[usina] capacidade negativa na rota '{rota}'")


def carregar(caminho: str | Path) -> tuple[Usina, Precos, Custos, Tancagem]:
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    problemas: list[str] = []
    for secao in dados:
        if secao not in {"usina", "precos", "custos", "tanques"}:
            problemas.append(f"seção desconhecida: '{secao}'")
    u = _montar(Usina, dados.get("usina", {}), "usina", problemas)
    u.uf = u.uf.upper()
    p = _montar(Precos, dados.get("precos", {}), "precos", problemas)
    c = _montar(Custos, dados.get("custos", {}), "custos", problemas)
    t = _montar(Tancagem, dados.get("tanques", {}), "tanques", problemas)
    validar(u, p, t, problemas)
    if problemas:
        raise ConfigInvalida("Configuração com problemas:\n- " + "\n- ".join(problemas))
    return u, p, c, t
