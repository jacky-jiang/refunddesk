# 工作台独立仓库

为支持前后端独立迭代，从 feat/i4 的 6d39d0d 提取 web/ 及相关提交到 [refunddesk-web](https://github.com/jacky-jiang/refunddesk-web)。前端在新仓库根目录安装依赖、测试和构建。

工作台继续通过同源 /api 访问后端，保留会话及 CSRF 校验。开发时由 Vite 代理，生产由反向代理托管静态资源并转发 API。Python 包和数据库结构不变。后续接口变更需在两个仓库验证兼容性。
