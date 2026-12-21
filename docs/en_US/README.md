# rhosocial-user Documentation

Identity and RBAC authorization for
[rhosocial-activerecord](https://github.com/rhosocial/python-activerecord).

> **AI learning assistant**: ask your AI assistant to explain any concept you
> find unclear. This documentation is written to be read together with the
> source; every statement maps to a real API.

## Table of contents

1. **[Introduction](introduction/README.md)**
   * **[Architecture](introduction/architecture.md)**: modules, table
     registry, transaction boundaries.
2. **[Getting Started](getting_started/README.md)**
   * **[Installation](getting_started/installation.md)**
   * **[Quick Start](getting_started/quick_start.md)**
   * **[Troubleshooting](getting_started/troubleshooting.md)**
3. **[Identity](identity/README.md)**
   * **[The reference application profile](identity/profile.md)**: replace `user_infos`
     with your own 1:1 model.
   * **[Credentials and federation](identity/credentials.md)**: password
     rotation and external identity links.
   * **[Sample organisation](identity/sample-organization.md)**: the demo
     users, nested groups and scoped administrators.
4. **[RBAC](rbac/README.md)**
   * **[Decision engine](rbac/README.md)**: roles, permissions, deny
     precedence, instance tier, cache.
   * **[Advanced features](rbac/features.md)**: group inheritance (RBAC1),
     ReBAC tuples, ABAC conditions, decision audit.
   * **[Policy import/export](rbac/policy_io.md)**
5. **[Audit log](audit/README.md)**
6. **[CLI](cli/README.md)**
7. **[Backends](backends/README.md)**
8. **[Testing](testing/README.md)**
9. **[Keycloak integration SOP (agentplane identity system)](operations/keycloak-sop.md)**: local
   end-to-end login, acceptance checks and troubleshooting.
