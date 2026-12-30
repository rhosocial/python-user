# rhosocial-user 文档

面向 [rhosocial-activerecord](https://github.com/rhosocial/python-activerecord)
的身份与 RBAC 授权库。**单一用户命名空间**：没有租户、没有组织、没有 scope。

> **AI 学习助手**：遇到不清楚的概念，可以直接让 AI 助手解释。
> 本文档与源码一一对应，每条说明都对应真实 API。

## 目录

1. **[简介](introduction/README.md)**
   * **[架构](introduction/architecture.md)**：模块、表注册、事务边界。
2. **[快速上手](getting_started/README.md)**
   * **[安装](getting_started/installation.md)**
   * **[快速开始](getting_started/quick_start.md)**
   * **[故障排查](getting_started/troubleshooting.md)**
3. **[身份](identity/README.md)**
   * **[可选信息表](identity/profile.md)**：`user_infos` 与如何替换成自己的 1:1 模型。
   * **[凭据与外部身份](identity/credentials.md)**：密码轮换与外部身份链接。
   * **[示例组织架构](identity/sample-organization.md)**：演示用户、嵌套群组与有作用域的管理员。
4. **[RBAC](rbac/README.md)**
   * **[判定引擎](rbac/README.md)**：角色、权限、deny 优先、实例层、缓存。
   * **[进阶能力](rbac/features.md)**：组继承（RBAC1）、ReBAC 关系元组、ABAC 条件、决策审计。
   * **[策略导入导出](rbac/policy_io.md)**
5. **[审计日志](audit/README.md)**
6. **[命令行](cli/README.md)**
7. **[后端](backends/README.md)**
8. **[??????](extension/README.md)**??????????????????? CLI ???
9. **[??](testing/README.md)**
10. **[Keycloak ????????](operations/keycloak-sop.md)**???????????????????
