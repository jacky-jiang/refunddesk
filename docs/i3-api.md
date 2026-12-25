# I3 MCP内部协议与运行契约

基线方案已于2026-11-25确认。本迭代提供受控内部Host接入，不宣称第三方OAuth互操作。
实现决定见ADR 0002；不暴露审批、发货、支付执行或任意SQL/HTTP工具。

## 身份与令牌

使用已有POST /api/auth/login登录，Cookie保持HttpOnly，写请求带X-CSRF-Token。
新增POST /api/auth/mcp-token，无业务请求体或query，返回：

```json
{"access_token":"<仅内存使用>","token_type":"Bearer","expires_at":"2026-11-25T00:05:00Z","scope":"refund:cancel refund:create refund:read"}
```

令牌32随机字节，存SHA-256摘要；默认300秒（配置允许1至300），不超过来源session有效期。
每次请求检查audience=refunddesk-mcp、expires_at、revoked_at、来源session有效性、身份绑定一致、
用户enabled和当前租户成员角色。有效scope取签发scope与当前角色权限交集。退出、密码重置删除session时级联删除令牌。
user_id/tenant_id保留为签发绑定字段，不独立授予权限。

support/supervisor/auditor均可读取；仅support可创建及取消本人pending申请。
凭据不得出现在工具schema、模型上下文、命令行参数或日志。没有令牌401，scope不足403，依赖不可用503。
认证拒绝的HTTP JSON-RPC错误码分别为-32040/-32043/-32053，id可为null；业务错误使用工具结果。

## 传输与SDK

锁定mcp 2.3.0、httpx2 2.16.0。Server使用官方lowlevel类型化回调与显式Request上下文，
Streamable HTTP、stateless、JSON响应；端点/mcp，单请求最大64KiB。没有全局可变用户身份。
默认Client initialize协商2025-11-25；2026-07-28现代请求路径也纳入协议测试。
业务代码不能假设协议必须有某个握手；协商与报文头由SDK处理。

健康接口/health/live不连接数据库，/health/ready校验revision=0005。
发现、工具调用、资源读取均需认证。MCP session ID和请求参数不能作为身份。
Host/Origin白名单开启，无Origin的合法非浏览器Client可调用。不启用任意来源CORS。

## 工具

| 工具 | 输入 | 输出及约束 |
| --- | --- | --- |
| get_order | order_no | 订单金额、币种、支付/发货时间、退款状态、可退金额；不输出tenant_id |
| evaluate_refund | order_no | eligible、reason_codes、金额、政策版本、评估时间；不符合资格是成功评估 |
| create_refund_request | order_no、reason | request_id、state、金额、币种、政策版本、审批/执行截止、关闭原因 |
| get_refund_status | request_id、limit默认20、offset默认0 | 申请摘要、分页时间线、支付状态、next_action |
| cancel_refund_request | request_id、reason | 同创建结果；只允许本人pending，成功closed/CANCELLED |

输入对象extra=forbid，字符串严格类型；标识去首尾空白后1至128字符，原因1至2000字符。
limit整数1至100，offset整数0至100000，拒绝布尔或字符串代替整数。
金额整数分、CNY、时间UTC带时区。完整input/outputSchema由tools/list返回，结果有structuredContent和同源JSON文本。
不输出内部支付键、租约字段、申请人内部信息或原始audit.details。

next_action：pending→WAIT_APPROVAL；approved→WAIT_EXECUTION；executing→WAIT_RESULT；
reconciling→WAIT_RECONCILIATION；manual→CONTACT_SUPERVISOR；failed→CONTACT_SUPPORT；
succeeded/closed→NONE。查询不推进业务状态，不把unknown视为退款失败或成功。

## 政策资源

resources/list包含refund-policy://current；resources/templates/list包含refund-policy://versions/{version}。
resources/read返回application/json：version、effective_at、rules。
URI不带租户，按已验证身份查询；版本需URL编码，未知/跨租户不可见版本统一NOT_FOUND。
无跨租户共享缓存。历史政策内容继续由现有不可变版本机制保存。

## 确认与幂等

人工经已有POST /api/action-confirmations确认具体动作，不能由Agent自动取得确认。
MCP工具arguments只有业务参数，Host附加可信执行元数据：

```json
{
  "name":"create_refund_request",
  "arguments":{"order_no":"DEMO-1001","reason":"重复购买"},
  "_meta":{"refunddesk/operation":{"confirmation_id":"<真实确认>","idempotency_key":"<同一操作稳定键>"}}
}
```

Server仍验证_meta类型、主体、动作、金额及政策摘要、期限和消费状态；只读工具拒绝写操作元数据。
同主体/动作/键/参数返回原申请当前状态，不重复消费确认；同键异参IDEMPOTENCY_CONFLICT；
新键重放已消费确认CONFIRMATION_INVALID。写失败时确认、幂等和业务状态一起回滚。
不同键新提交时若已有有效申请，沿用业务服务返回已有申请的行为；成功退款不能再次退款。
确认不是主管审批，创建返回pending不是退款成功。

## 错误及恢复

无效协议/Schema使用SDK协议错误（INVALID_INPUT），不泄露原参数。
业务拒绝返回isError=true及{code,message,retryable,trace_id}，包括NOT_FOUND、FORBIDDEN、
ORDER_NOT_ELIGIBLE、POLICY_UNSUPPORTED、CONFIRMATION_INVALID、OPERATION_METADATA_REQUIRED、
IDEMPOTENCY_CONFLICT、STATE_CONFLICT、REQUEST_EXPIRED。服务不可用返回安全SERVICE_UNAVAILABLE。
资源错误通过SDK资源错误返回。禁止异常堆栈、令牌或数据库连接串进入响应。

Client连接超时默认3秒，单次调用10秒，均限0至60秒。只读暂时失败最多重试1次；业务拒绝和授权错误不重试。
写操作不自动重试、不生成新键；超时/断流/无法解释响应标记TOOL_OUTCOME_UNKNOWN。
该错误表示工具结果未知，不表示支付结果未知或业务未提交；保留同一操作恢复。
SDK异常组在Client连接边界转换为安全错误；调用方仍需保留确认与幂等上下文。

## 配置和演示

MCP服务沿用业务DB_*与DB_SCHEMA。新增MCP_TOKEN_TTL_SECONDS、MCP_ALLOWED_HOSTS、
MCP_ALLOWED_ORIGINS；Client使用API_BASE_URL、MCP_BASE_URL、MCP_CONNECT_TIMEOUT_SECONDS、MCP_CALL_TIMEOUT_SECONDS。
Compose只给MCP分配业务数据库配置，依赖迁移完成，并检查ready；不注入支付凭证。

```bash
uv run --locked python -m refunddesk.entrypoints.mcp_client
```

交互CLI输入用户、租户及隐藏密码，列工具/资源/模板，查询订单/政策/资格，输入原因和YES确认，
取得确认快照后再次核对YES执行；查询最终落库状态。取消路径输入申请ID。
CLI无模型、无自动确认、无默认账号密码。写超时可选择原操作重试；退出后注销来源session。
不得将关闭Client或取消网络等待理解为撤销已提交业务操作。

## 数据升级与回退

新迁移0005增加mcp_access_tokens与来源session、过期时间索引。历史迁移与schema.sql不改。
先核对实际目标/revision/结构、备份，再upgrade head；既有数据不重新seed。
过期记录可按expires_at分批维护清理；安全失效判断不依赖清理调度。
旧0004应用严格检查revision，不能直接回退；保留新增表并回退到兼容0005的构建，或经评审恢复备份。
