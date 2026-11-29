FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    SYNC_MODE=true \
    GENERATE_COVERS=true \
    PORT=8000

WORKDIR /app

# Install crisp serif/sans fonts for Pillow EPUB covers plus Python & Playwright Chromium deps
COPY requirements.txt ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-liberation fonts-dejavu-core libatomic1 \
    && pip install --upgrade pip \
    && pip install -r requirements.txt \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

# Copy application source
COPY app ./app

# Run as a non-root user while preserving access to Playwright browsers
RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app /ms-playwright
USER appuser

EXPOSE 8000

# Bind Cloud Run's dynamic PORT (defaults to 8000 locally)
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
