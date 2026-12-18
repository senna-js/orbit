FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 deck && mkdir /data && chown deck /data
COPY --chown=deck:deck app ./app
COPY --chown=deck:deck public ./public
COPY --chown=deck:deck tests ./tests
USER deck
EXPOSE 8000
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1","--no-access-log","--ws-max-size","65536"]
