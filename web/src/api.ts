export type Row = Record<string, unknown>;
export type Step = { seq: number; kind: string; data: Row };
export type Identity = { tenant_id: string; user_id: string; roles: string[] };
export async function api<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch("/api" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Protection": "1",
      "X-CSRF-Token": sessionStorage.getItem("csrf") || "",
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error?.code || "请求失败 " + response.status);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
