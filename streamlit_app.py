"""Ponto de entrada para o Streamlit (local e Streamlit Community Cloud).

O app em si está em app/bioplan_app.py; este arquivo só o executa a partir
da raiz do repositório, que é onde o Streamlit Cloud procura requirements.txt.
"""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).parent / "app" / "bioplan_app.py"), run_name="__main__")
