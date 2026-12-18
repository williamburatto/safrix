# Imagem única do Safrix: o mesmo código roda o app (Streamlit) ou a API (gunicorn).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/safrix
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn
COPY . .
RUN useradd -m safrix && mkdir -p /dados && chown safrix /dados
USER safrix
EXPOSE 8501 8080
# Padrão: app. Para a API: ver docker-compose.yml (gunicorn safrix_wsgi:application)
CMD ["streamlit", "run", "streamlit_app.py", "--server.port=8501", "--server.address=0.0.0.0"]
