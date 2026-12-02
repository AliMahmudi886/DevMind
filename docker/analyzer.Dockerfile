FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json ./
COPY web/package.json web/package.json
COPY analyzer/package.json analyzer/package.json
RUN npm ci -w analyzer --include-workspace-root=false --omit=dev --no-audit --no-fund
COPY analyzer analyzer
COPY fixtures fixtures
USER 10001:10001
CMD ["node", "/app/analyzer/daemon.mjs"]
