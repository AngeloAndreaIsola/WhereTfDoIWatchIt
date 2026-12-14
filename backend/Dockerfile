FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt requirements-notte.txt .
# Default image installs requirements.txt only. The optional Notte adapter
# dependencies live in requirements-notte.txt and are never installed here;
# build a separate licence-gated image/profile to enable that route.
ARG INSTALL_NOTTE_DEPS=false
RUN pip install --no-cache-dir -r requirements.txt \
    && if [ "$INSTALL_NOTTE_DEPS" = "true" ]; then pip install --no-cache-dir -r requirements-notte.txt; fi

COPY . .

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

COPY worker-entrypoint.sh /worker-entrypoint.sh
RUN chmod +x /worker-entrypoint.sh

COPY guarded-migrate-entrypoint.sh /guarded-migrate-entrypoint.sh
RUN chmod +x /guarded-migrate-entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/entrypoint.sh"]
