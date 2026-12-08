import { api } from "../../shared/api/client";
import type { Identity } from "../../shared/types";
import type { LoginIds, Member, InviteResult } from "./types";

export function me() {
  return api<Identity>("/auth/me");
}
export async function signIn(ids: LoginIds, password: string) {
  const result = await api<{ csrf_token: string }>("/auth/login", {
    ...ids,
    password,
  });
  sessionStorage.setItem("csrf", result.csrf_token);
  return me();
}
export async function logout() {
  await api("/auth/logout", {});
  sessionStorage.removeItem("csrf");
}
export function preview(body: { tenant_name: string; name: string }) {
  return api<LoginIds>("/tenants/preview", body);
}
export type Registration = {
  tenant_name: string;
  name: string;
  password: string;
  roles: string[];
};
export function registrationKey() {
  return sessionStorage.getItem("registration-key") || crypto.randomUUID();
}
export async function register(body: Registration, key: string) {
  sessionStorage.setItem("registration-key", key);
  const result = await api<LoginIds>("/tenants", body, {
    "Idempotency-Key": key,
  });
  sessionStorage.removeItem("registration-key");
  return result;
}
export function passwordsMatch(
  password: string,
  repeat: FormDataEntryValue | null,
) {
  return password === repeat;
}
export function availableTabs(roles: string[]) {
  return [
    ...(roles.includes("support") ? ["客服工作台"] : []),
    ...(roles.includes("supervisor") ? ["主管审批"] : []),
    ...(roles.some((r) => ["support", "supervisor", "auditor"].includes(r))
      ? ["退款详情", "审计查询"]
      : []),
    ...(roles.some((r) => ["owner", "admin"].includes(r)) ? ["租户管理"] : []),
  ];
}
export function activate(body: { token: string; password: string }) {
  return api<LoginIds>("/auth/activate", body);
}
export function listMembers(offset: number) {
  return api<{ name: string; items: Member[] }>(
    "/tenant/members?limit=30&offset=" + offset,
  );
}
export function changeMember(path: string, body: unknown) {
  return api<InviteResult>("/tenant/members" + path, body);
}
