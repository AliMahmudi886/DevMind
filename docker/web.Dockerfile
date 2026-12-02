FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json ./
COPY web/package.json web/package.json
COPY analyzer/package.json analyzer/package.json
RUN npm ci --no-audit --no-fund
COPY web web
ARG DEVMIND_API_ORIGIN=http://api:8000
ENV DEVMIND_API_ORIGIN=$DEVMIND_API_ORIGIN NEXT_TELEMETRY_DISABLED=1 NODE_ENV=production
RUN npm run build
USER node
EXPOSE 3000
CMD ["npm", "run", "start", "-w", "web"]
