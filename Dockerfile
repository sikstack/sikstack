# kb-api — DB-backed document API for the knowledge base (Track 2).
# Packaging only: no server logic lives here. The repo is bind-mounted at /repo
# at runtime (see compose.yml), so this image ships only the interpreter, git,
# tzdata, and the pinned Python deps — never the application code or docs/.
#
# Three targets: `api` (the default, the last stage below: the api and every
# other service that runs this image), `review-frame` (a node stage that builds
# the design review frame's static export, web/review) and `design` (the api
# image plus that export at /opt/design-frame, for knowledge-design only, so the
# api image does not grow). The export sits outside /repo: the bind mount would
# shadow anything the image put there. BuildKit builds only the stages a target
# needs, so the default build never runs the node stage.

# ---------- the review frame's export (P121) ----------
FROM node:22-slim AS review-frame
ENV NEXT_TELEMETRY_DISABLED=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0
WORKDIR /web
RUN corepack enable && corepack prepare pnpm@10.28.2 --activate
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
# Only what the frame's build reads: web's own src/, public/ (the fonts), configs,
# and review/. The root .dockerignore keeps node_modules, .next, out and design/ out.
COPY web/ ./
RUN pnpm exec next build review && test -f review/out/index.html

# ---------- the api (and the base of every python service) ----------
FROM python:3.12-slim AS api

# git: for the deploy, not the API. deploy/deploy.sh reconciles the box's checkout
# (fetch over https, then fast-forward or rebase) in a one-shot container of this
# image. No ssh client: the repository is public, so the fetch needs no credential.
# tzdata: NOT present in python:*-slim; without it TZ=Asia/Seoul silently falls
# back to UTC and datetime.date.today() computes UTC dates — wrong file dates
# around midnight KST.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git tzdata \
    && rm -rf /var/lib/apt/lists/*

# uv binary (used only to resolve+install the locked deps into the system env).
# Pinned (P7.S1) to the locally-proven uv version — the host uv that produced
# uv.lock — so the build is reproducible and this Dockerfile can ship byte-identical
# in the plugin template class. Bumps are deliberate and diff-visible.
COPY --from=ghcr.io/astral-sh/uv:0.8.14 /uv /usr/local/bin/uv

# Install runtime deps from the frozen lock into the system interpreter. A /repo
# venv would be shadowed by the runtime bind mount, so deps go system-wide.
# Copy only the dependency manifests — the app arrives via the bind mount.
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-emit-project -o /tmp/req.txt \
    && uv pip install --system -r /tmp/req.txt \
    && rm -f /tmp/req.txt

# System-level git config for the deploy's reconcile step (deploy/deploy.sh), so the
# /repo bind mount cannot shadow it:
#  - safe.directory: the container root differs from the mounted repo's owner.
#  - identity: its rebase of an unpushed local commit needs a committer name/email.
RUN git config --system safe.directory /repo \
    && git config --system user.name "kb-api" \
    && git config --system user.email "kb-api@localhost"

WORKDIR /repo

# One uvicorn worker per container, never `--workers`: rate windows, caches and the
# publish worker are per process. A rolling deploy runs two copies side by side for
# about a minute; the write lock (`server/write_lock.py`) is a file lock beside the
# SQLite index, so their writes still serialize.
CMD ["uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8000"]

# ---------- the design origin: the api image plus the review frame ----------
# server/design_serve.py serves it under /_review/ on every build's host
# (KB_DESIGN_FRAME_DIR, set by compose.prod.yml).
FROM api AS design
COPY --from=review-frame /web/review/out /opt/design-frame

# The default target stays the api image.
FROM api
