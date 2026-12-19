FROM node:24-bookworm-slim
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG PLATFORM_MODE=local
ENV PLATFORM_MODE=$PLATFORM_MODE
RUN if [ "$PLATFORM_MODE" = local ]; then export PLATFORM_API=http://api:8000; fi && npm run build
USER node
CMD ["node","node_modules/next/dist/bin/next","start","--hostname","0.0.0.0"]
