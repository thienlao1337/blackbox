# UI build
FROM node:22-alpine AS ui
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build

# Collector
FROM python:3.12-slim
RUN useradd --create-home --uid 10001 blackbox
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[server]"
COPY --from=ui /web/dist ./web/dist
# the database lives in /data; the unprivileged user must own it to create the file
RUN mkdir -p /data && chown blackbox:blackbox /data
USER blackbox
VOLUME ["/data"]
EXPOSE 7700
CMD ["blackbox-server", "--host", "0.0.0.0", "--db", "/data/blackbox.db", "--ui", "/app/web/dist"]
