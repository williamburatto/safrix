"""Safrix — decisão, prova e crédito para usinas de bioenergia (cana, milho, biogás e biometano).

Os módulos ficam todos na raiz do repositório, com o prefixo `safrix_`
(ex.: `safrix_milho.py`). Este arquivo guarda a versão e deixa importar
qualquer módulo pelo nome curto: `from safrix import milho` carrega
`safrix_milho.py` só quando é usado.
"""
import importlib

__version__ = "0.9.1"


def __getattr__(nome: str):
    if nome.startswith("__"):
        raise AttributeError(nome)
    try:
        return importlib.import_module(f"safrix_{nome}")
    except ModuleNotFoundError as e:
        if e.name == f"safrix_{nome}":
            raise AttributeError(f"o Safrix não tem o módulo '{nome}'") from None
        raise
