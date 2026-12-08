# RefundDesk Web 工作台

运行 I3 的应用 API、MCP Server、Worker 与模拟支付服务，使用已配置密码的演示租户成员登录。开发环境在 web 目录执行以下命令。

```sh
npm ci
REFUNDDESK_API=http://127.0.0.1:8000 npm run dev -- --host 127.0.0.1
```

将 API 进程的 PUBLIC_ORIGIN 设为浏览器访问的完整来源，例如 http://127.0.0.1:5173。API 后端的 MCP_BASE_URL 指向实际 MCP 服务。浏览器只访问同源 /api。发布构建使用 npm run build，将 dist 与 /api 反向代理配置在同一来源。

默认 MODEL_PROVIDER=demo，在本地解析演示语句。示例为“查看订单 DEMO-1001 是否能退款，原因是重复购买。”和“取消申请 <申请编号>，原因是客户要求。”。接入兼容 Chat Completions 的模型时，仅在 API 后端配置 MODEL_PROVIDER=openai-compatible、MODEL_BASE_URL（HTTPS 接口前缀）、MODEL_NAME、MODEL_API_KEY。远端模型接收客服输入的消息，工具结果和内部凭据保留在工作台后端。

客服检查订单、政策与资格后点击确认。主管登录审批，审计人员可在退款详情查询最新结果并按订单回查时间线。在提交结果未知时，可用同一运行的“使用原操作重试”查询或重试。浏览器刷新后可继续查看同一运行。后端重启时，未结束的只读运行在预算到期后显示中断。

## 分层

依赖方向为 `app → pages → features → shared`，上层可直接依赖更底层；全局样式由应用入口引入。

- `src/app`：React 启动、会话生命周期和页面导航。
- `src/pages`：页面组合，通过 feature 的 `index.ts` 公开入口组合账号、成员管理及退款功能。
- `src/features/accounts`：登录、租户注册、激活、成员管理。`service.ts` 负责请求、注册幂等键生命周期、登录会话流程和角色导航规则。
- `src/features/refunds`：客服会话、退款详情、主管审批及审计。`service.ts` 负责业务请求和审计筛选转换；`types.ts` 保存退款业务类型。
- `src/shared`：HTTP 客户端、通用类型、表单/金额工具，以及密码输入、复制等纯展示组件。
- `src/styles`：全局样式。

功能容器负责 React 状态、生命周期和交互，通过服务调用 API。纯展示组件不得直接请求 API。业务权限与退款状态以服务端为准。shared 不得依赖 features/pages/app；features 不得依赖 pages/app；跨 feature 使用公开入口。

本次重构沿用现有页面、HTTP 接口、会话存储键和全局 CSS，不引入路由或状态管理依赖。入口由 `src/main.tsx` 移至 `src/app/main.tsx`，`index.html` 已同步；Vite 的类型声明仍位于 `src/vite-env.d.ts`。

## 验证

在 web 目录运行：

```sh
npm test
npm run build
```

测试使用现有 TypeScript 编译器和 Node 内置测试运行器，将服务临时编译到系统临时目录，结束后清理，不新增测试依赖。服务测试覆盖登录/退出、注册幂等重试、权限导航、筛选时间转换及错误传播；架构测试检查静态导入/导出方向、feature 公开入口和组件直接请求 API。新增业务规则应补充服务单元测试。
