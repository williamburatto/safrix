"""Login integrado (single sign-on) por OpenID Connect (OIDC).

A usina entra com a conta corporativa que já usa (Microsoft Entra ID,
Google Workspace ou outro provedor OIDC da empresa). O Safrix não guarda
senha: recebe um token assinado pelo provedor, confere a assinatura, o
emissor, o público e a validade, e só então abre a sessão do cliente.

Dois caminhos:
  - No app Streamlit, o próprio Streamlit faz o fluxo OIDC (`st.login`,
    configurado em .streamlit/secrets.toml) e entrega o e-mail do usuário;
    o Safrix usa `sessao_por_email`.
  - Numa API (por exemplo, chamada de dentro do ERP), o token chega no
    cabeçalho Authorization e é conferido por `ValidadorOIDC`.

Se a Senior oferecer login próprio compatível com OIDC, entra como mais um
provedor na configuração, sem mudar o código (a confirmar com a Senior).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

import jwt
from jwt.algorithms import RSAAlgorithm

from safrix_plataforma import AcessoNegado, Plataforma, Sessao


@dataclass
class ProvedorOIDC:
    nome: str
    emissor: str                 # "iss" esperado
    publico: str                 # "aud" esperado (client_id do Safrix no provedor)
    jwks_url: str | None = None  # https://.../keys
    jwks: dict | None = None     # chaves já carregadas (testes ou cache)
    algoritmos: tuple[str, ...] = ("RS256",)


class ValidadorOIDC:
    def __init__(self, provedores: list[ProvedorOIDC], sessao_http=None, cache_segundos: int = 3600):
        self.provedores = {p.emissor: p for p in provedores}
        self._http = sessao_http
        self._cache: dict[str, tuple[float, dict]] = {}
        self.cache_segundos = cache_segundos

    def _chaves(self, prov: ProvedorOIDC) -> dict:
        if prov.jwks is not None:
            return prov.jwks
        agora = time.time()
        if prov.emissor in self._cache and agora - self._cache[prov.emissor][0] < self.cache_segundos:
            return self._cache[prov.emissor][1]
        if self._http is None:
            import requests
            self._http = requests.Session()
        r = self._http.get(prov.jwks_url, timeout=10)
        r.raise_for_status()
        jwks = r.json()
        self._cache[prov.emissor] = (agora, jwks)
        return jwks

    def validar(self, token: str) -> dict:
        """Devolve as declarações (claims) do token, ou levanta AcessoNegado."""
        try:
            nao_verificado = jwt.decode(token, options={"verify_signature": False})
            cab = jwt.get_unverified_header(token)
        except jwt.PyJWTError as e:
            raise AcessoNegado(f"token ilegível: {e}") from None
        prov = self.provedores.get(nao_verificado.get("iss"))
        if prov is None:
            raise AcessoNegado("emissor do token não está configurado")
        if cab.get("alg") not in prov.algoritmos:
            raise AcessoNegado(f"algoritmo não aceito: {cab.get('alg')}")
        chave = None
        for k in self._chaves(prov).get("keys", []):
            if k.get("kid") == cab.get("kid"):
                chave = RSAAlgorithm.from_jwk(json.dumps(k))
                break
        if chave is None:
            raise AcessoNegado("chave do token não encontrada no provedor")
        try:
            return jwt.decode(token, chave, algorithms=list(prov.algoritmos), audience=prov.publico,
                              issuer=prov.emissor, options={"require": ["exp", "iat", "iss", "aud"]},
                              leeway=30)
        except jwt.PyJWTError as e:
            raise AcessoNegado(f"token recusado: {e}") from None


def sessao_por_email(plat: Plataforma, email: str, cliente_id: str | None = None,
                     email_verificado: bool = True) -> Sessao:
    """Abre a sessão depois do login. Sem cliente indicado, usa o único
    vínculo do usuário ou o domínio do e-mail."""
    if not email_verificado:
        raise AcessoNegado("e-mail não verificado pelo provedor")
    if cliente_id is None:
        vinc = plat.clientes_do_usuario(email)
        if len(vinc) == 1:
            cliente_id = vinc[0]["id"]
        elif len(vinc) > 1:
            raise AcessoNegado("usuário ligado a mais de um cliente: escolha o cliente")
        else:
            cliente_id = plat.cliente_por_dominio(email)
            if cliente_id is None:
                raise AcessoNegado("usuário sem vínculo com nenhum cliente")
    return plat.abrir_sessao(email, cliente_id)


def sessao_por_token(plat: Plataforma, validador: ValidadorOIDC, token: str,
                     cliente_id: str | None = None) -> Sessao:
    claims = validador.validar(token)
    email = claims.get("email") or claims.get("preferred_username") or claims.get("upn")
    if not email:
        raise AcessoNegado("token sem e-mail")
    return sessao_por_email(plat, email, cliente_id, bool(claims.get("email_verified", True)))
