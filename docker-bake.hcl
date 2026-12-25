# Multi-arch build definition for the python-user application image.
#
# The application is the `user_app` form of the identity library. It needs the
# agentplane shell, which is not published to an index, so the build mounts the
# sibling as a named context.

variable "TAG" {
  default = "user-app:local"
}

variable "REGISTRY" {
  default = ""
}

variable "AGENTPLANE_CONTEXT" {
  default = "../python-agentplane"
}

variable "WEBUI_CONTEXT" {
  default = "../agentplane-webui"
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
    agentplane            = AGENTPLANE_CONTEXT
    webui                 = WEBUI_CONTEXT
    activerecord          = ACTIVERECORD_CONTEXT
    activerecord-postgres = ACTIVERECORD_POSTGRES_CONTEXT
  }
  platforms  = ["linux/amd64", "linux/arm64/v8"]
  tags       = [tag("user-app")]
}
