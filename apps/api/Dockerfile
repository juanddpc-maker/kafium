# Kafium API image. Build context is the repository root:
#   docker compose --profile containers up -d --build
# Also the basis for the production image (Render) in a later phase.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    KAFIUM_ROOT=/repo

WORKDIR /repo/apps/api
COPY apps/api/pyproject.toml ./
COPY apps/api/app ./app
RUN pip install --quiet . && useradd --system --uid 10001 kafium
COPY supabase/migrations /repo/supabase/migrations

USER kafium
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
