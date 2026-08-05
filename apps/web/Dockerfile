FROM node:22-alpine AS build
WORKDIR /workspace
# Registry is overridable so builds behind a slow or blocked npmjs.org can use a mirror.
# COREPACK_NPM_REGISTRY covers corepack fetching pnpm itself. pnpm ignores
# npm_config_registry (verified on pnpm 11), so the mirror has to reach it through
# an .npmrc; without this, package tarballs still go to npmjs.org and time out.
ARG NPM_REGISTRY=https://registry.npmjs.org
ENV COREPACK_NPM_REGISTRY=$NPM_REGISTRY
RUN printf 'registry=%s\n' "$NPM_REGISTRY" > /root/.npmrc
RUN corepack enable
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/web/package.json apps/web/package.json
RUN pnpm install --frozen-lockfile --filter @atoms/web...
COPY apps/web apps/web
ARG VITE_API_URL=/api/v1
ENV VITE_API_URL=$VITE_API_URL
RUN pnpm --dir apps/web build

FROM nginx:1.27-alpine
COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /workspace/apps/web/dist /usr/share/nginx/html
EXPOSE 80
