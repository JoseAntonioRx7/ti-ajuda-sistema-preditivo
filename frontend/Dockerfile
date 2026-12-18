# Imagem "web": compila a interface e a serve pelo Caddy, que também faz o HTTPS
# (certificado automático) e repassa /api para a API. Configuração: deploy/Caddyfile.
FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM caddy:2.10-alpine
COPY --from=build /src/dist /srv
