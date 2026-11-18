FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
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
# BACKEND_URL se lee al iniciar: apunta a la API (por ejemplo http://api:8000).
CMD ["npm", "start"]
