"""Ponto de entrada WSGI da API (gunicorn safrix_wsgi:application)."""
from safrix_api import criar_app_do_ambiente

application = criar_app_do_ambiente()
