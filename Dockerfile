FROM python:3.12-slim@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN addgroup --system microclimate && adduser --system --ingroup microclimate microclimate

COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m pip install --no-cache-dir '.[service]'

RUN mkdir -p /app/runs && chown -R microclimate:microclimate /app
USER microclimate

EXPOSE 8000
VOLUME ["/app/runs"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["urban-microclimate", "serve", "--host", "0.0.0.0", "--port", "8000", "--output-dir", "/app/runs"]
