FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Next fija el destino de los rewrites al construir: BACKEND_URL debe estar aqui, no solo al iniciar.
ARG BACKEND_URL=http://api:8000
ENV BACKEND_URL=$BACKEND_URL
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app/package.json /app/package-lock.json ./
RUN npm ci --omit=dev
COPY --from=build /app/.next ./.next
COPY --from=build /app/next.config.mjs ./
RUN useradd -m orbit && chown -R orbit /app
USER orbit
EXPOSE 3000
# Detras de Caddy, /api/* va directo a la API; el rewrite de Next solo se usa sin proxy (docker build --build-arg BACKEND_URL=...).
CMD ["npm", "start"]
