FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Моноширинный шрифт с кириллицей для рендера PNG
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN mkdir -p /out && chmod 777 /out

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Копируем только исходники: экспорты и картинки монтируются с хоста
COPY stats.py topics.py stopwords.txt docker-entrypoint.sh ./
RUN chmod +x docker-entrypoint.sh

ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["--help"]
