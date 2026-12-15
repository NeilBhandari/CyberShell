FROM node:24-bookworm-slim
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY runner/web/check.cjs /app/runner/web/check.cjs
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["sh","-c","mkdir src && cd src && tar -xf - && timeout 65 node --max-old-space-size=400 /app/runner/web/check.cjs \"$1\"","check"]
