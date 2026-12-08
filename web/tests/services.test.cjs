const { test, beforeEach } = require("node:test");
const assert = require("node:assert/strict");
const { join } = require("node:path");
const accounts = require(
  join(process.env.WEB_TEST_BUILD, "features/accounts/service.js"),
);
const refunds = require(
  join(process.env.WEB_TEST_BUILD, "features/refunds/service.js"),
);
const { ApiError } = require(
  join(process.env.WEB_TEST_BUILD, "shared/api/client.js"),
);
let requests, replies, events;
beforeEach(() => {
  const storage = new Map();
  global.sessionStorage = {
    getItem: (k) => storage.get(k) ?? null,
    setItem: (k, v) => storage.set(k, v),
    removeItem: (k) => storage.delete(k),
  };
  events = [];
  global.window = { dispatchEvent: (e) => events.push(e.type) };
  requests = [];
  replies = [];
  global.fetch = async (url, options) => {
    requests.push({ url, ...options });
    const [status, body] = replies.shift();
    return new Response(status === 204 ? null : JSON.stringify(body), {
      status,
    });
  };
});
const identity = { tenant_id: "acme", user_id: "acme-lee", roles: ["support"] };
test("登录成功后使用新 CSRF 读取服务端身份", async () => {
  replies.push([200, { csrf_token: "test-token" }], [200, identity]);
  assert.deepEqual(await accounts.signIn(identity, "test-password"), identity);
  assert.equal(requests[1].url, "/api/auth/me");
  assert.equal(requests[1].headers["X-CSRF-Token"], "test-token");
});
test("登录失败不读取身份、不写入 CSRF", async () => {
  replies.push([401, { error: { code: "INVALID_CREDENTIALS" } }]);
  await assert.rejects(accounts.signIn(identity, "bad"), ApiError);
  assert.equal(requests.length, 1);
  assert.equal(sessionStorage.getItem("csrf"), null);
});
test("注册失败保留幂等键，重试成功后清除", async () => {
  const body = {
    tenant_name: "Acme",
    name: "Lee",
    password: "test-password",
    roles: [],
  };
  const key = accounts.registrationKey();
  replies.push(
    [503, { error: { code: "DATABASE_NOT_READY" } }],
    [200, identity],
  );
  await assert.rejects(accounts.register(body, key), ApiError);
  assert.equal(accounts.registrationKey(), key);
  await accounts.register(body, accounts.registrationKey());
  assert.equal(
    requests[0].headers["Idempotency-Key"],
    requests[1].headers["Idempotency-Key"],
  );
  assert.equal(requests[0].body, requests[1].body);
  assert.equal(sessionStorage.getItem("registration-key"), null);
});
test("管理角色不自动获得退款业务页面，多角色导航无重复", () => {
  assert.deepEqual(accounts.availableTabs(["owner"]), ["租户管理"]);
  assert.deepEqual(accounts.availableTabs(["admin"]), ["租户管理"]);
  assert.deepEqual(
    accounts.availableTabs(["support", "supervisor", "auditor", "admin"]),
    ["客服工作台", "主管审批", "退款详情", "审计查询", "租户管理"],
  );
  assert.deepEqual(accounts.availableTabs([]), []);
});
test("确认密码精确匹配，不修剪密码", () => {
  assert.equal(accounts.passwordsMatch(" abc ", " abc "), true);
  assert.equal(accounts.passwordsMatch(" abc ", "abc"), false);
  assert.equal(accounts.passwordsMatch("abc", null), false);
});
test("审计筛选跳过空值、修剪文本、时间转换 UTC", () => {
  const params = new URLSearchParams(
    refunds.auditQuery({
      user_id: " acme-lee ",
      order_no: " ",
      since: "2026-12-08T08:00:00+08:00",
      until: "",
    }),
  );
  assert.deepEqual(Object.fromEntries(params), {
    user_id: "acme-lee",
    since: "2026-12-08T00:00:00.000Z",
  });
});
test("运行确认重试沿用同一 ID，服务端冲突不吞掉", async () => {
  replies.push([409, { error: { code: "STATE_CONFLICT" } }], [204, null]);
  await assert.rejects(refunds.confirm("run/a?b"), ApiError);
  await refunds.confirm("run/a?b");
  assert.equal(requests[0].url, "/api/agent/runs/run%2Fa%3Fb/confirm");
  assert.equal(requests[0].url, requests[1].url);
  assert.equal(requests[0].body, "{}");
});
test("成员变更保留阻塞申请供界面提示", async () => {
  replies.push([
    409,
    { error: { code: "MEMBER_REQUIRED", blocking_requests: ["refund-1"] } },
  ]);
  await assert.rejects(
    accounts.changeMember("/acme-lee/remove", {}),
    (error) =>
      error.code === "MEMBER_REQUIRED" && error.blocking[0] === "refund-1",
  );
});
test("会话失效及权限变更分别通知应用刷新", async () => {
  replies.push(
    [401, { error: { code: "UNAUTHENTICATED" } }],
    [403, { error: { code: "FORBIDDEN" } }],
  );
  await assert.rejects(accounts.me());
  await assert.rejects(refunds.detail("refund-1"));
  assert.deepEqual(events, ["rd-session-ended", "rd-permissions-changed"]);
});
test("退出失败保留会话，成功后清除", async () => {
  sessionStorage.setItem("csrf", "test-token");
  replies.push([503, {}], [204, null]);
  await assert.rejects(accounts.logout());
  assert.equal(sessionStorage.getItem("csrf"), "test-token");
  await accounts.logout();
  assert.equal(sessionStorage.getItem("csrf"), null);
});
