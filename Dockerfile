# Dockerfile
#
# The bundled local identity application (rhosocial.user.app.local) as a
# service image. It serves password sign-in, session and token self-service and
# the administration pages on port 8000; the web stack is the `[local]` extra
# of the same distribution.
#
# Build from the python-user repository root:
#
#   docker build -t rhosocial/user-app:dev .
#
# The activation core and its PostgreSQL backend are local sources, not index
# packages, so they ride in as named build contexts (see docker-bake.hcl and
# images.yml).
#
# The container is stateless: state lives in PostgreSQL and logs go to
# stdout/stderr, so there is no volume and nothing to write as root.

ARG PYTHON_IMAGE=python:3.15-slim
FROM ${PYTHON_IMAGE}

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

# Core and Postgres use the feature pair (both backend-suggestions): the core
# renamed its DDL mixins and split the ALTER answer per operation, and the
# backend branch is kept in step with that API.
COPY --from=activerecord . /build/activerecord
COPY --from=activerecord-postgres . /build/activerecord-postgres
RUN pip install /build/activerecord /build/activerecord-postgres

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
# Install the distribution without resolving its direct-URL sibling: the local
# checkouts above are already installed, and a direct URL would otherwise pull
# the release branch over the newest core line. The `[local]` web stack and the
# runtime dependencies are listed explicitly so the image stays reproducible.
RUN pip install "pydantic>=2.12.0" "typing-extensions>=4.12.0" tzdata \
    "babel>=2.12" fastapi jinja2 python-multipart uvicorn \
    && pip install --no-deps ".[local]"

# Unprivileged: the app writes nothing to its own filesystem.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000

# `--factory` calls from_environment(), which reads the USER_* variables the
# deployment maps. The identity system is fixed there, never per request.
#
#     uvicorn rhosocial.user.app.local.web:from_environment --factory \
#         --host 0.0.0.0 --port 8000
CMD ["uvicorn", "rhosocial.user.app.local.web:from_environment", "--factory", \
     "--host", "0.0.0.0", "--port", "8000"]
