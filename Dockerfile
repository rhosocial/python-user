# Dockerfile
#
# The default python-user application (rhosocial.user_app) as a service image.
# The identity stack in python-agentplane references it as USER_APP_IMAGE; the
# application serves the REST shell plus the Keycloak login/session pages on
# port 8000.
#
# Build from the python-user repository root:
#
#   docker build -t rhosocial/user-app:dev .
#
# Development: the application is a second, in-repo distribution (apps/user_app,
# not published). It names rhosocial-agentplane by bare name and that package is
# not published to an index either. Install the local siblings from their paths
# before building/serving in dev (`pip install -e ../python-agentplane
# -e . -e apps/user_app`), or bake them into a derived image. Only a deployment
# build pulls every dependency from an index.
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

# The siblings are local sources, not index packages: core, its Postgres
# backend, the agentplane shell and the shared web design system ride in as
# named build contexts (see docker-bake.hcl and images.yml). Core and Postgres
# use the feature pair (both backend-suggestions): the core renamed its DDL
# mixins and split the ALTER answer per operation, and the backend branch is
# kept in step with that API.
COPY --from=activerecord . /build/activerecord
COPY --from=activerecord-postgres . /build/activerecord-postgres
RUN pip install /build/activerecord /build/activerecord-postgres

COPY --from=agentplane . /build/agentplane
RUN pip install /build/agentplane

# Tokens.css / base.css are mounted at /static/webui by the web shell; the
# package is a sibling source, so it is installed from its context.
COPY --from=webui . /build/webui
RUN pip install /build/webui

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
# The application is its own distribution in this repository. Both are copied
# and installed, because the published library no longer contains user_app.
COPY apps ./apps
# Install the two local distributions without resolving their direct-URL
# siblings: the local checkouts above are already installed, and a direct URL
# would otherwise pull the release branch over the newest core line. The runtime
# dependencies are listed explicitly so the image stays reproducible.
RUN pip install "pydantic>=2.12.0" "typing-extensions>=4.12.0" \
    "babel>=2.12" fastapi httpx jinja2 python-multipart \
    "pyjwt[crypto]>=2.10.1" starlette uvicorn \
    && pip install --no-deps . apps/user_app

# Unprivileged: the app writes nothing to its own filesystem.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000

# The web app serves the REST shell and the Keycloak login/session pages on one
# ASGI app. `--factory` calls from_environment(), which reads the USER_*
# variables the stack maps. The container is stateless: state lives in
# PostgreSQL and logs go to stdout/stderr, so there is no volume.
#
#     uvicorn rhosocial.user_app.web:from_environment --factory \
#         --host 0.0.0.0 --port 8000
CMD ["uvicorn", "rhosocial.user_app.web:from_environment", "--factory", \
     "--host", "0.0.0.0", "--port", "8000"]
