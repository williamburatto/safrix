# Imagem única do BioPlan: o mesmo código roda o app (Streamlit) ou a API (gunicorn).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/bioplan
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn
COPY . .
RUN pip install --no-cache-dir --no-deps . && useradd -m bioplan && mkdir -p /dados && chown bioplan /dados
USER bioplan
EXPOSE 8501 8080
# Padrão: app. Para a API: docker run ... bioplan-api (ver docker-compose.yml)
CMD ["streamlit", "run", "streamlit_app.py", "--server.port=8501", "--server.address=0.0.0.0"]
