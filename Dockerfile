FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN pip install --no-cache-dir .

ENV LOCAI_GATEWAY_DB=/data/locai_gateway.db
VOLUME ["/data"]

EXPOSE 8787
ENTRYPOINT ["locai-gateway", "serve"]
