# I3 验证记录

日期：2026-11-25。分支：feat/i3；开发基线5ce4f82。
实现范围与决定见ADR 0002；工具契约见i3-api.md及i3-tools.json。

## 环境与数据边界

使用Python 3.12、锁定mcp 2.3.0、httpx2 2.16.0、独立PostgreSQL 17测试容器。
业务测试数据库refunddesk_i3_test、支付测试数据库refunddesk_payment_test；每个业务fixture使用独立临时schema。
CI种子验证另用该测试容器中的新建refunddesk_dev。未连接或迁移远程业务数据库，未重新导入用户已有演示数据。
测试fixture从tests/i1/conftest.py提升到tests/conftest.py，I1/I2/I3复用同一套隔离数据。

## 结果

| 检查 | 实际结果 |
| --- | --- |
| uv sync --locked | 通过；原锁定包版本未升级，只登记httpx2为直接依赖 |
| uv run --locked ruff check . | 通过 |
| uv run --locked mypy src | 45个源文件通过严格类型检查 |
| uv run --locked python scripts/check_architecture.py | 45个Python文件，0个问题 |
| uv run --locked python scripts/render_ai_rules.py --check | 规则同步通过；规则源和检查器未放宽 |
| uv run --locked pytest -q | 105 passed，5 subtests passed，无skip；约19秒 |
| uv run --locked pytest tests/i3 -q | 14 passed；真实TCP/Uvicorn、官方SDK及PostgreSQL，约10秒 |
| bash scripts/smoke.sh | API/MCP ready、支付live、匿名MCP 401及Worker --check通过 |
| 新库upgrade、seed两次、verify_seed、expiry --once、再次upgrade | 全部通过，限定独立测试容器内refunddesk_dev |
| docker compose config --quiet | 通过，使用仅用于解析的占位变量 |
| git diff --check | 通过 |

以上命令在明确指向临时测试库的环境变量下运行。机器上的uv缓存设置为可写的UV_CACHE_DIR；不使用系统Python的MCP 1.x。

## 关键证据

- 真实协议：官方Client默认initialize协商2025-11-25；现代2026-07-28报文同样验证发现、工具调用、鉴权与错误。_meta和Request上下文经真实TCP探针及正式测试确认。
- 五工具与资源：严格inputSchema、outputSchema、current资源、版本模板、历史版本及未知URI；查询、评估、确认后创建、进度与取消闭环。
- 身份：随机无效令牌、到期、撤销、来源会话退出或到期、用户禁用、成员移除、角色收缩、身份冗余字段不一致均被拒绝；签发接口拒绝CSRF缺失与身份字段注入。
- 并发隔离：同一MCP进程交错处理两租户，分别读取不同金额/政策；错误或调用取消后下一请求不受旧上下文影响。
- 确认：跨用户/跨租户、原因篡改、到期、同键异参、已消费确认换键重放均被拒绝；并发消费只产生一个新申请。
- 事务：审计写入故障导致申请、确认消费和幂等记录一起回滚。
- 响应丢失：业务提交后丢弃真实HTTP响应，Client报告结果未知；原键重试返回唯一原申请，不重复审计。
- 超时：服务提交后延迟响应，Client不自动重发写请求；以原键恢复。只读暂时故障最多重试一次。
- 结果真实性：reconciling保持WAIT_RECONCILIATION；MCP不提供审批或支付工具，缺失确认的注入式原因不能触发申请。
- 日志：trace_id关联业务审计，tool_call_id和受限agent_run_id可追踪；原始令牌、确认凭据与私有原因文本不写入MCP日志。
- 迁移：0004升级0005并重复upgrade，来源session保持；受众及scope约束、session/expiry索引和退出级联删除通过。既有完整演示批次迁移保留测试继续通过。

## I2分层修复回归

基线Worker直接导入数据库驱动，架构门禁报告5项历史问题。本次将原子SQL和支付适配迁入基础设施，
执行协调放应用服务，Worker只调度，经应用端口调用。未修改架构检查规则。
对原Executor与新SqlExecution的__init__、claim、prepare、heartbeat、payment、finish六个方法执行AST比较，方法内容一致。
原I2测试保留业务断言，验证响应丢失、进程重启、租约接管、迟到结果、人工核实与发货竞争仍通过。

## 复现与运行限制

按README配置一次性PostgreSQL数据库，在运行集成测试前确认DATABASE_URL和PAYMENT_TEST_DATABASE_URL均指向可丢弃的测试库。
先执行alembic upgrade head，再执行pytest和上述静态门禁。不要把测试环境指向业务数据库。
迁移前应核对实际schema和revision；源码及本报告不证明用户远程数据库版本。

I4的真实模型、浏览器确认卡片和工作台端到端流程未实现；本轮提供交互式Python Client。
未执行20并发P95性能验收或生产部署，不能把本地正确性测试视为性能或生产可用性证明。
交互CLI的业务协议经集成测试覆盖，尚未进行真实用户手动输入演练。
