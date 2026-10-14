# syntax=docker/dockerfile:1.7
# Serves the SPA built on the host (`npm ci && npm run build` -> frontend/build/). No Node in the
# image and no build inside the builder: the image is nginx + static files only.
# nginx also proxies /api and /docs to the backend (same origin, so the httpOnly cookies work).

# ---- check: fail early with a clear message if the host build is missing ----
FROM busybox:1.37 AS check
COPY build/ /build/
RUN test -f /build/index.html || (echo "frontend/build is missing: run 'npm ci && npm run build' in frontend/ first" && exit 1)

# ---- runtime ----
FROM nginx:1.27-alpine AS runtime
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=check /build /usr/share/nginx/html
EXPOSE 80
