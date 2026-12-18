"""API v1 do Safrix: o contrato estável para parceiros (ex.: ERP Senior).

Um servidor WSGI simples, sem dependências além da biblioteca padrão, para
que o ERP chame o Safrix por HTTP:

    POST /v1/plano-semana      plano de mix de uma semana
    POST /v1/piloto            ganho medido (piloto sombra) de um conjunto gravado
    POST /v1/lastro            dossiê de lastro para CPR
    POST /v1/exportar-plano    plano no formato de colunas do ERP
    GET  /v1/contrato          descrição desta API (versão, rotas, campos)

Autenticação: token OIDC no cabeçalho Authorization (Bearer), conferido por
`ValidadorOIDC`; o cliente e o papel vêm do vínculo do usuário. A versão do
contrato só muda de forma compatível dentro do v1: campos novos podem
aparecer, nenhum some.

Rodar localmente (teste): python safrix_api.py  (porta 8080)
Em produção: atrás de um servidor WSGI (gunicorn, uwsgi) e de HTTPS.
"""
from __future__ import annotations

import json
import traceback

from safrix import __version__
from safrix_acesso import ValidadorOIDC, sessao_por_token
from safrix_lastro import dossie_lastro
from safrix_otimizador import otimizar_mix
from safrix_parametros import Precos, Usina
from safrix_parceiros import exportar_plano_erp
from safrix_piloto import avaliar_piloto, montar_semanas
from safrix_plataforma import AcessoNegado, Plataforma

VERSAO_API = "1.0"

CONTRATO = {
    "versao": VERSAO_API,
    "rotas": {
        "POST /v1/plano-semana": {"entrada": {"usina": "campos de Usina (opcional)", "precos": "campos de Precos (opcional)"},
                                  "saida": ["status", "receita", "quantidades", "sinais", "alertas"]},
        "POST /v1/piloto": {"entrada": {"conjunto_id": "int", "unidade_id": "str"},
                            "saida": ["semanas", "ganho_medido", "ganho_pct", "ic90", "teto_informacao_perfeita"]},
        "POST /v1/lastro": {"entrada": {"usina_nome": "str", "safra": "str", "usina": "campos de Usina",
                                        "precos": "campos de Precos", "qualidade_dados": "0 a 1"},
                            "saida": ["lastro", "limite", "nota_risco", "estresse", "participacao"]},
        "POST /v1/exportar-plano": {"entrada": {"plano": "quantidades", "unidade_id": "str", "semana": "AAAA-Www",
                                                "mapeamento": "nome do mapeamento do ERP"},
                                    "saida": ["linhas"]},
        "GET /v1/contrato": {"saida": ["versao", "rotas"]},
    },
}


def _dc(cls, d: dict | None):
    d = d or {}
    validos = set(cls().dict())
    desconhecidos = set(d) - validos
    if desconhecidos:
        raise ValueError(f"campos desconhecidos em {cls.__name__}: {sorted(desconhecidos)}")
    return cls(**d)


def _json(obj):
    import numpy as np

    def conv(o):
        if isinstance(o, (np.floating, np.integer)):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
        if hasattr(o, "to_dict"):
            return o.to_dict("records")
        return str(o)
    return json.dumps(obj, ensure_ascii=False, default=conv).encode("utf-8")


def criar_app(plataforma: Plataforma, validador: ValidadorOIDC):
    def rota(sessao, metodo, caminho, corpo):
        if metodo == "GET" and caminho == "/v1/contrato":
            return {**CONTRATO, "safrix": __version__}
        if metodo != "POST":
            raise LookupError
        if caminho == "/v1/plano-semana":
            r = otimizar_mix(_dc(Usina, corpo.get("usina")), _dc(Precos, corpo.get("precos")))
            sessao.registrar_execucao("plano_semana", None, {"receita": r.receita})
            return {"status": r.status, "receita": r.receita, "quantidades": r.quantidades,
                    "sinais": r.sinais, "alertas": r.alertas}
        if caminho == "/v1/piloto":
            ext = sessao.carregar_conjunto(int(corpo["conjunto_id"]))
            res = avaliar_piloto(montar_semanas(ext, corpo["unidade_id"]), n_boot=500)
            resumo = res.resumo()
            sessao.registrar_execucao("piloto_sombra", int(corpo["conjunto_id"]), resumo)
            return resumo
        if caminho == "/v1/lastro":
            d = dossie_lastro(sessao, corpo["usina_nome"], corpo["safra"], _dc(Usina, corpo.get("usina")),
                              _dc(Precos, corpo.get("precos")), float(corpo.get("qualidade_dados", 0.0)),
                              n=int(corpo.get("cenarios", 300)))
            return {k: d[k] for k in ("lastro", "limite", "nota_risco", "estresse", "participacao", "historico")}
        if caminho == "/v1/exportar-plano":
            sessao._exigir("ler")
            df = exportar_plano_erp(corpo["plano"], corpo["unidade_id"], corpo["semana"], corpo["mapeamento"])
            return {"linhas": df.to_dict("records")}
        raise LookupError

    def app(environ, start_response):
        def responder(codigo, corpo):
            dados = _json(corpo)
            start_response(codigo, [("Content-Type", "application/json; charset=utf-8"),
                                    ("Content-Length", str(len(dados))), ("X-Safrix-API", VERSAO_API)])
            return [dados]
        metodo = environ.get("REQUEST_METHOD", "GET")
        caminho = environ.get("PATH_INFO", "/")
        if metodo == "GET" and caminho == "/saude":      # para o balanceador; não exige token
            return responder("200 OK", {"status": "ok", "safrix": __version__, "api": VERSAO_API})
        auth = environ.get("HTTP_AUTHORIZATION", "")
        if not auth.startswith("Bearer "):
            return responder("401 Unauthorized", {"erro": "token ausente"})
        try:
            sessao = sessao_por_token(plataforma, validador, auth[7:], environ.get("HTTP_X_SAFRIX_CLIENTE"))
        except AcessoNegado as e:
            return responder("401 Unauthorized", {"erro": str(e)})
        try:
            tam = int(environ.get("CONTENT_LENGTH") or 0)
            if tam > 2_000_000:
                return responder("413 Payload Too Large", {"erro": "corpo maior que 2 MB"})
            corpo = json.loads(environ["wsgi.input"].read(tam) or b"{}") if tam else {}
            return responder("200 OK", rota(sessao, metodo, caminho, corpo))
        except LookupError:
            return responder("404 Not Found", {"erro": f"rota desconhecida: {metodo} {caminho}"})
        except AcessoNegado as e:
            return responder("403 Forbidden", {"erro": str(e)})
        except (KeyError, ValueError, TypeError) as e:
            return responder("400 Bad Request", {"erro": f"entrada inválida: {e}"})
        except Exception:
            traceback.print_exc()
            return responder("500 Internal Server Error", {"erro": "erro interno; ver registro do servidor"})
    return app


def criar_app_do_ambiente():
    """App WSGI configurado pelas variáveis SAFRIX_* (ver safrix_config). Usado por safrix_wsgi."""
    from safrix_acesso import ProvedorOIDC
    from safrix_config import carregar
    c = carregar()
    falta = [n for n, v in (("SAFRIX_OIDC_EMISSOR", c.oidc_emissor), ("SAFRIX_OIDC_PUBLICO", c.oidc_publico),
                            ("SAFRIX_OIDC_JWKS", c.oidc_jwks)) if not v]
    if falta:
        raise RuntimeError("API sem login configurado: defina " + ", ".join(falta))
    if c.problemas():
        raise RuntimeError("; ".join(c.problemas()))
    prov = ProvedorOIDC(c.oidc_nome, c.oidc_emissor, c.oidc_publico, jwks_url=c.oidc_jwks)
    return criar_app(Plataforma(c.banco), ValidadorOIDC([prov]))


if __name__ == "__main__":  # pragma: no cover - uso manual
    from wsgiref.simple_server import make_server
    app = criar_app_do_ambiente()
    print("Safrix API v1 em http://localhost:8080")
    make_server("", 8080, app).serve_forever()
