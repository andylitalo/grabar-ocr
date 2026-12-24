# The labeler's container (docs/phase_12_hosted_labeler.md, "Deploy"). Built by Cloud Build
# from the folder `python -m labeler_app.deploy.deploy app` writes: `git archive` of the
# commit (root pyproject.toml and uv.lock, grabar_shared/, labeler_app/pyproject.toml,
# labeler_app/src/, data/audit/, docs/labeler/ and books/books.toml), with this file at its
# root. Only the labeler and
# grabar_shared are installed: none of the repo's PDF, OpenCV or LLM packages.
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/venv
WORKDIR /src
COPY . .
# --package: the labeler and what it needs from the workspace lock; --no-editable: the
# workspace members are installed as wheels, so /venv doesn't need /src.
RUN uv sync --frozen --package grabar-labeler --no-dev --no-editable \
    --python /usr/local/bin/python3.12

FROM python:3.12-slim
COPY --from=build /venv /venv
# The audit plans, which the accuracy panel reads (labeler.accuracy; maintainer,
# 2026-12-08): public, read only.
COPY --from=build /src/data/audit /plans
# The contributor agreement and privacy note shown at sign-in (labeler.agreement;
# maintainer, 2026-12-15): public, read only. The contact address they name comes from
# LABELER_CONTACT_EMAIL at deploy, not from these files.
COPY --from=build /src/docs/labeler /texts
# The book registry: each book's id prefix, layout, status and catalogue fields
# (grabar_shared.catalogue; docs/backlog/book_catalogue.md). A change to it reaches the
# labeler with a deploy.
COPY --from=build /src/books/books.toml /books/books.toml
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 LABELER_AUDIT_PLANS=/plans LABELER_TEXTS=/texts \
    GRABAR_BOOKS_REGISTRY=/books/books.toml
USER 65534
# Cloud Run logs every request itself; uvicorn's access log would repeat it.
CMD exec uvicorn labeler.app:create_app --factory --host 0.0.0.0 --port "${PORT:-8080}" \
    --no-access-log
