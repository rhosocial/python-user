# Multi-arch build definition for the python-user application image.
#
# The application is the bundled local identity system. The activation core
# and its PostgreSQL backend are not on an index, so the build mounts them as
# named contexts.

variable "TAG" {
  default = "user-app:local"
}

variable "REGISTRY" {
  default = ""
}

variable "ACTIVERECORD_CONTEXT" {
  default = "../python-activerecord"
}

variable "ACTIVERECORD_POSTGRES_CONTEXT" {
  default = "../python-activerecord-postgres"
}

group "default" {
  targets = ["user-app"]
}

function "tag" {
  params = [name]
  result = REGISTRY == "" ? "${name}:${TAG}" : "${REGISTRY}/${name}:${TAG}"
}

target "user-app" {
  dockerfile = "Dockerfile"
  contexts = {
    activerecord          = ACTIVERECORD_CONTEXT
    activerecord-postgres = ACTIVERECORD_POSTGRES_CONTEXT
  }
  platforms  = ["linux/amd64", "linux/arm64/v8"]
  tags       = [tag("user-app")]
}
