# Dockerfile
#
# The default python-user application (rhosocial.user_app) as a service image.
# The identity stack in python-agentplane references it as USER_APP_IMAGE; the
# application serves the agentplane REST shell on port 8000.
#
# Build from the python-user repository root:
#
#   docker build -t rhosocial/user-app:dev .
#
# Development: the [app] extra names rhosocial-agentplane by bare name and it
# is not published to an index. Install the local siblings from their paths
# before building/serving in dev (a venv: `pip install -e ../python-agentplane
# -e .[app]`), or bake them into a derived image. Only a deployment build pulls
# every dependency from an index.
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
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install ".[app]"

# Unprivileged: the app writes nothing to its own filesystem.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000

# from_environment is the zero-argument factory agentplane-admin needs; it maps
# the stack's USER_* variables onto the application's Settings.
ENTRYPOINT ["agentplane-admin"]
CMD ["--app", "rhosocial.user_app.serve:from_environment", "runserver", \
     "--host", "0.0.0.0", "--port", "8000"]
