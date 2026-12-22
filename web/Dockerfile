# syntax=docker/dockerfile:1
# knowledge-web — multi-stage image for the Next.js standalone app behind the
# server's edge (P14.S3). Built on the server; reached by the edge
# over its network (EDGE_NETWORK, compose.prod.yml) as `knowledge-web:3000` — NO public host port.
# Replaces the retired mkdocs `knowledge-site` as the `/` web UI. No
# sharp/@img block — this app has no
# next/image, so no native image codec closure to stage. See compose.prod.yml +
# deploy/knowledge.conf + (at commit ee61f98c) archive/workspace/works/phases/archived/
# 20260721_124533_P14_landing_page_product_webpage_via_claude_design_gate/phase.md.
#
# ---------- build ----------
FROM node:22-slim AS build
ENV NEXT_TELEMETRY_DISABLED=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0
# Do NOT set NODE_ENV=production here — pnpm would skip devDependencies
# (typescript, tailwindcss, @tailwindcss/postcss, eslint-config-next) and the
# build fails. NODE_ENV=production is set only in the runtime stage below.
WORKDIR /app
RUN corepack enable && corepack prepare pnpm@10.28.2 --activate
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
# Public app origin, baked at build time: src/content/site.ts reads
# NEXT_PUBLIC_APP_URL for the canonical URL / OG / sitemap / robots. Required —
# assert non-empty so a mis-invoked build fails loud instead of shipping the
# http://127.0.0.1:3030 dev fallback.
ARG NEXT_PUBLIC_APP_URL
RUN test -n "$NEXT_PUBLIC_APP_URL" || { echo "ERROR: NEXT_PUBLIC_APP_URL build arg required" >&2; exit 1; }
ENV NEXT_PUBLIC_APP_URL=$NEXT_PUBLIC_APP_URL
RUN pnpm build         # next.config.ts sets output:'standalone'

# ---------- runtime ----------
FROM node:22-slim AS runtime
ENV NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0 NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
# The lean traced standalone server + its node_modules closure, the static assets,
# and public/. server.js lands at the app root (web/ is a self-contained project,
# not a workspace, so there is no nested standalone path).
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
# Run unprivileged; the copied tree is world-readable and the app writes nothing to
# disk at runtime (no next/image cache, no uploads — it is a stateless BFF + SSR).
USER node
EXPOSE 3000
# Same fetch-based probe compose uses; node 22 has global fetch. HOSTNAME=0.0.0.0
# above makes server.js bind all interfaces so the edge (and this probe) can reach it.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node","server.js"]
