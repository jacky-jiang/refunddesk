export type Row = Record<string, unknown>;
export type Step = { seq: number; kind: string; data: Row };
export type Identity = { tenant_id: string; user_id: string; roles: string[] };
const messages: Record<string, string> = {
  INVALID_CREDENTIALS: "登录失败，请核对租户 ID、用户 ID 和密码。",
  UNAUTHENTICATED: "登录已失效，请重新登录。",
  FORBIDDEN: "当前身份无权执行此操作。",
  ACTIVATION_INVALID: "链接已失效或已使用，请联系管理员重新邀请。",
  MEMBER_PROTECTED: "创建人和自己的权限受保护。",
  MEMBER_REQUIRED: "变更会导致下列申请缺少合格主管，请先安排接手人。",
  INVALID_INPUT: "请检查输入内容和角色。",
  STATE_CONFLICT: "申请状态已更新。",
  DATABASE_NOT_READY: "服务暂时不可用，请稍后重试。",
};
export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly blocking: string[] = [],
  ) {
    super(messages[code] || code);
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  const response = await fetch("/api" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Protection": "1",
      "X-CSRF-Token": sessionStorage.getItem("csrf") || "",
      ...headers,
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    if (error.error?.code === "UNAUTHENTICATED")
      window.dispatchEvent(new Event("rd-session-ended"));
    if (error.error?.code === "FORBIDDEN")
      window.dispatchEvent(new Event("rd-permissions-changed"));
    throw new ApiError(
      error.error?.code || "请求失败 " + response.status,
      error.error?.blocking_requests,
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
