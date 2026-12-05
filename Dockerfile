FROM python:3.12-slim

# Everything Maitre stores (settings, keys, reviews) lives in /data. Mount a volume there.
ENV MAITRE_HOME=/data \
    MAITRE_HOST=0.0.0.0 \
    MAITRE_NO_BROWSER=1 \
    PYTHONUNBUFFERED=1

WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY maitre ./maitre
RUN pip install --no-cache-dir . && rm -rf /src

VOLUME /data
EXPOSE 8080
# Listening on the network requires DASHBOARD_PASSWORD; Maitre refuses to start without it.
CMD ["maitre"]
