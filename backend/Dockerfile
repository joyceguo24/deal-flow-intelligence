# API and worker image. The same image runs both; docker-compose.yml chooses the command.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --system app && useradd --system --gid app --home-dir /srv app \
    && mkdir -p /data/blobs /srv/backend \
    && chown -R app:app /data /srv

WORKDIR /srv/backend
COPY --chown=app:app pyproject.toml alembic.ini ./
COPY --chown=app:app app ./app
COPY --chown=app:app alembic ./alembic
COPY --chown=app:app config ./config
# Editable, so that paths computed from the source tree (prompts, config, ../fixtures) hold.
RUN pip install -e .

USER app
EXPOSE 8000
# nginx is the only client and replaces X-Forwarded-For with the caller's address. Do not
# publish this port: a client that reached it directly could claim any address.
# Forwarded client addresses are trusted from 127.0.0.1 only, unless FORWARDED_ALLOW_IPS
# names the proxy in front (docker-compose.yml passes nginx's fixed address).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
