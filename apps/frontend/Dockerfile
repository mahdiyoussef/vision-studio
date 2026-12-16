# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS builder
WORKDIR /app
COPY package.json package-lock.json ./
COPY apps/frontend/package.json apps/frontend/package.json
COPY packages/shared-types/package.json packages/shared-types/package.json
RUN --mount=type=cache,target=/root/.npm npm ci --workspace @vision-studio/frontend
COPY apps/frontend/ apps/frontend/
COPY packages/shared-types/ packages/shared-types/
RUN npm run build:frontend

FROM nginx:stable-alpine
COPY --from=builder /app/apps/frontend/dist /usr/share/nginx/html
COPY apps/frontend/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
