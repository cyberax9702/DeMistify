FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PORT=8080

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY public ./public
COPY data/manifests ./data/manifests

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir .

# Run as a non-root user for defense in depth
RUN useradd --create-home --shell /usr/sbin/nologin appuser && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

# No access log: it would add a second record of every visit
CMD ["uvicorn", "demistify.api.app:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
