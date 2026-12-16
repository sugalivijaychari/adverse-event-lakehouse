# ---- Stage 1: build the static bundle ----
FROM node:22-alpine AS build
WORKDIR /app

# Install dependencies first so this layer is cached until package*.json changes
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# ---- Stage 2: serve it with nginx (no Node.js in the runtime image) ----
FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
