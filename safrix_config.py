"""Configuração de implantação, num lugar só.

Lida das variáveis de ambiente SAFRIX_*. No Streamlit, o app copia as
chaves de nível raiz de `st.secrets` para o ambiente antes de ler (ver
`aplicar_segredos`), então o mesmo código serve para:

* Streamlit Community Cloud (demonstração),
* contêiner próprio (piloto e versão comercial),
* testes.

Nenhum segredo tem valor padrão e o modo de demonstração só liga se pedido
(SAFRIX_MODO_DEMO=1 ou SAFRIX_AMBIENTE=demonstracao). Em modo de demonstração o app usa dados
fictícios e um banco temporário; fora dele, exige login e chave mestra.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


def _bool(v: str | None) -> bool:
    return str(v).strip().lower() in {"1", "true", "sim", "yes", "on"}


@dataclass(frozen=True)
class Config:
    ambiente: str              # demonstracao | piloto | producao
    modo_demo: bool
    banco: str                 # caminho do SQLite
    chave_mestra: str | None
    oidc_emissor: str | None
    oidc_publico: str | None
    oidc_jwks: str | None
    oidc_nome: str

    def problemas(self) -> list[str]:
        """O que impede subir fora do modo de demonstração."""
        p = []
        if self.modo_demo and self.ambiente == "producao":
            p.append("modo de demonstração ligado em produção")
        if not self.modo_demo and not self.chave_mestra:
            p.append("SAFRIX_CHAVE_MESTRA não definida: dados das usinas ficariam sem criptografia")
        return p


def carregar(env: Mapping[str, str] | None = None) -> Config:
    e = os.environ if env is None else env
    ambiente = e.get("SAFRIX_AMBIENTE", "piloto")        # seguro por padrão: sem demo implícita
    demo = _bool(e.get("SAFRIX_MODO_DEMO")) or ambiente == "demonstracao"
    return Config(ambiente=ambiente, modo_demo=demo,
                  banco=e.get("SAFRIX_DB", "/tmp/safrix_demo.db" if demo else "safrix.db"),
                  chave_mestra=e.get("SAFRIX_CHAVE_MESTRA"), oidc_emissor=e.get("SAFRIX_OIDC_EMISSOR"),
                  oidc_publico=e.get("SAFRIX_OIDC_PUBLICO"), oidc_jwks=e.get("SAFRIX_OIDC_JWKS"),
                  oidc_nome=e.get("SAFRIX_OIDC_NOME", "corporativo"))


def aplicar_segredos(segredos: Mapping) -> None:
    """Copia chaves SAFRIX_* de nível raiz (ex.: st.secrets) para o ambiente, sem sobrescrever."""
    for k, v in dict(segredos).items():
        if k.startswith("SAFRIX_") and isinstance(v, (str, int, float, bool)) and k not in os.environ:
            os.environ[k] = str(v)
