# RefundDesk Web 工作台

运行 I3 的应用 API、MCP Server、Worker 与模拟支付服务，使用已配置密码的演示租户成员登录。开发环境在 web 目录执行以下命令。

```sh
npm ci
REFUNDDESK_API=http://127.0.0.1:8000 npm run dev -- --host 127.0.0.1
```

将 API 进程的 PUBLIC_ORIGIN 设为浏览器访问的完整来源，例如 http://127.0.0.1:5173。API 后端的 MCP_BASE_URL 指向实际 MCP 服务。浏览器只访问同源 /api。发布构建使用 npm run build，将 dist 与 /api 反向代理配置在同一来源。

默认 MODEL_PROVIDER=demo，在本地解析演示语句。示例为“查看订单 DEMO-1001 是否能退款，原因是重复购买。”和“取消申请 <申请编号>，原因是客户要求。”。接入兼容 Chat Completions 的模型时，仅在 API 后端配置 MODEL_PROVIDER=openai-compatible、MODEL_BASE_URL（HTTPS 接口前缀）、MODEL_NAME、MODEL_API_KEY。远端模型接收客服输入的消息，工具结果和内部凭据保留在工作台后端。

客服检查订单、政策与资格后点击确认。主管登录审批，审计人员可在退款详情查询最新结果并按订单回查时间线。在提交结果未知时，可用同一运行的“使用原操作重试”查询或重试。浏览器刷新后可继续查看同一运行。后端重启时，未结束的只读运行在预算到期后显示中断。
