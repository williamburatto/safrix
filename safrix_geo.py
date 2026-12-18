"""Funções geográficas: distâncias, infraestrutura mais próxima e GeoJSON.

As distâncias são em linha reta (fórmula de haversine) multiplicadas por
um fator de sinuosidade da estrada (padrão 1,3). Com o mapa real de
gasodutos e redes de distribuição (dados públicos da ANP e da EPE), os
pontos de infraestrutura passam a vir desse mapa.
"""
from __future__ import annotations

import json
import math

import pandas as pd

RAIO_TERRA_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * RAIO_TERRA_KM * math.asin(math.sqrt(a))


def km_estrada(lat1, lon1, lat2, lon2, sinuosidade: float = 1.3) -> float:
    return haversine_km(lat1, lon1, lat2, lon2) * sinuosidade


def mais_proximo(lat: float, lon: float, pontos: pd.DataFrame, sinuosidade: float = 1.3) -> tuple[str, float]:
    """Nome e distância (km por estrada) do ponto mais próximo."""
    melhor, dist = None, float("inf")
    for _, p in pontos.iterrows():
        d = km_estrada(lat, lon, p["lat"], p["lon"], sinuosidade)
        if d < dist:
            melhor, dist = p["nome"], d
    return melhor, dist


def preencher_distancias(candidatos: pd.DataFrame, infra: pd.DataFrame, sinuosidade: float = 1.3) -> pd.DataFrame:
    """Calcula km_gasoduto e km_rede_distribuicao a partir de coordenadas.

    infra: colunas nome, tipo ("gasoduto" ou "distribuicao"), lat, lon.
    Só preenche quando o candidato tem lat e lon.
    """
    out = candidatos.copy()
    for tipo, col in [("gasoduto", "km_gasoduto"), ("distribuicao", "km_rede_distribuicao")]:
        pts = infra[infra["tipo"] == tipo]
        if pts.empty or not {"lat", "lon"} <= set(out.columns):
            continue
        out[col] = [mais_proximo(r.lat, r.lon, pts, sinuosidade)[1] for r in out.itertuples()]
    return out


def geojson_pontos(df: pd.DataFrame, propriedades: list[str]) -> dict:
    """FeatureCollection de pontos, para abrir em QGIS, Kepler ou qualquer mapa web."""
    feats = []
    for _, r in df.iterrows():
        props = {k: (None if pd.isna(r[k]) else (r[k].item() if hasattr(r[k], "item") else r[k])) for k in propriedades if k in r}
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [float(r["lon"]), float(r["lat"])]},
                      "properties": props})
    return {"type": "FeatureCollection", "features": feats}


def salvar_geojson(obj: dict, caminho: str) -> str:
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    return caminho
