# Kline 管理端单点登录（OIDC）

Kline 的本地实现，默认关闭。仅供管理控制台使用，不接入对话端，不依赖厂商扩展。当前支持单一受信任的 OIDC 身份提供方（IdP）和一个**公共客户端**，使用授权码及 PKCE S256。已有本地登录保持可用。控制台中的第三方配置草稿不参与启用或选取身份来源。

## 启用前

- 在 IdP 注册支持 PKCE 的公共客户端，启用授权码流程，回调地址精确匹配下方 `redirect_uri`。不使用客户端密钥、隐式流程、密码授权或自动发现。仅支持 HTTPS，发行方、授权、令牌和公钥端点必须同源，端点不能带预置查询参数。
- 由管理员**预先**建立来源为 `OIDC`、状态启用且角色合适的用户。只将受信任发行方的稳定 `sub` 绑定到该用户的 UUID，一人一项。用户未绑定、停用或锁定时不给会话；不通过邮箱或昵称合并账号，不自动注册，不从 IdP 覆盖角色。换发行方时必须重新核对全部映射。
- IdP 使用 RS256，提供带 `kid`、不少于 2048 位的 RSA 验签公钥。支持单一客户端受众的 ID Token。后端校验签名、发行方、受众、时间和 nonce；采用标准 Bearer 令牌响应。部署节点需有准确时钟、受信任的 TLS 证书链、到令牌与公钥端点的直连，以及所有 Web 实例可用的共享 Redis。不要将本地内存缓存用于多进程生产部署。

## 配置示例

以下域名、客户端和 UUID 均为不可用于上线的示例。按实际部署替换，确认映射无误后再将 `enabled` 设置为布尔值 `true`。如果更改了管理端前缀，回调地址须同步更改。文件模式将以下配置加入当前加载的 YAML；`KLINE_CONFIG_TYPE=ENV` 模式用 `KLINE_OIDC` 传入同一内层对象的 JSON 字符串，无需外层 `OIDC` 键。

```yaml
OIDC:
  enabled: false
  issuer: "https://id.example.invalid"
  authorization_endpoint: "https://id.example.invalid/authorize"
  token_endpoint: "https://id.example.invalid/token"
  jwks_uri: "https://id.example.invalid/keys"
  client_id: "kline-console-example"
  redirect_uri: "https://app.example.invalid/admin/login/oidc/callback"
  bindings:
    "example-subject": "00000000-0000-4000-8000-000000000001"
```

配置需由运维控制且不可公开。更改后按部署流程更新全部实例。配置不完整或存在其他接管登录的认证提供方时，Kline 不展示此入口。入口可见代表本地配置通过检查，不代表与 IdP 的网络连接或信任配置已验收。

## 登录和退出

1. 控制台读取 `GET /admin/api/login/auth/setting` 的 `login_methods`，仅在包含 `OIDC` 时提供入口。受权限限制的 `GET /admin/api/auth/setting` 仅对该集成显示 `oidc_enabled` 状态。
2. 浏览器访问 `GET /admin/api/login/oidc/start`。服务端创建 5 分钟有效的一次性事务，浏览器用限定路径的 HttpOnly、SameSite=Lax Cookie 关联本次登录。多窗口同时开始登录时，以当前浏览器最后一次开始的流程为准。
3. IdP 返回管理端回调页，页面移除授权参数并同源 POST 到 `/admin/api/login/oidc/callback`。Kline 服务端换取并验证身份后，复用原有会话和权限体系。取消、禁用或未分配时返回 403，不创建账号或发放会话。
4. 退出只注销 Kline 应用会话，不注销 IdP。若企业会话仍有效，再次选择企业登录时可能无须重新输入凭据。要立即禁止某人继续使用系统，应停用对应的 Kline 用户并按运维策略撤销现有会话；仅删除绑定只会阻止新的映射登录。

反向代理应保留准确的 HTTPS 协议、外部路径和多个 Set-Cookie 响应头。不得缓存回调页，不记录回调查询串、请求正文、Cookie 或授权头。回调页使用 `Referrer-Policy: no-referrer` 和 `Cache-Control: no-store`，应用审计只保留登录结果及成功用户标识，不保存授权码或身份令牌。

## 隔离验证

在项目根目录使用项目虚拟环境，先完成管理端构建。以下命令分别启动独立进程，不连接生产数据库或真实 IdP。

```powershell
.\.venv\Scripts\python.exe -B scripts/verify_system_admin.py
.\.venv\Scripts\python.exe -B scripts/test_http_admin.py
.\.venv\Scripts\python.exe -B scripts/test_http_sso.py
```

30 人虚拟公司用例使用内存数据库、回环代理与临时身份服务。HTTP 回环例外仅供测试进程显式设置，不能通过该 YAML 或普通部署环境开启。HTTP 用例模拟浏览器提交回调，不等于真实浏览器、企业 IdP、TLS 代理、高可用 Redis 或多进程验收。上线前仍需在隔离预生产环境核对这些方面。本实现不含 SAML、用户目录同步或全局单点退出。

参考：[OpenID Connect Core ID Token 校验](https://openid.net/specs/openid-connect-core-1_0.html#IDTokenValidation)、[RFC 7636：PKCE](https://www.rfc-editor.org/rfc/rfc7636.html)、[RFC 9700：OAuth 2.0 安全实践](https://www.rfc-editor.org/rfc/rfc9700.html)、[PyJWT API](https://pyjwt.readthedocs.io/en/stable/api.html)。
