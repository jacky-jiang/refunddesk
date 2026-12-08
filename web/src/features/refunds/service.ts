import { api } from "../../shared/api/client";
import type { Row } from "../../shared/types";
import type { Step, Detail } from "./types";

export function events(run: string, after: number) {
  return api<{ state: string; events: Step[] }>(
    "/agent/runs/" + encodeURIComponent(run) + "?after=" + after,
  );
}
export function start(body: unknown) {
  return api<{ id: string }>("/agent/runs", body);
}
export function confirm(run: string) {
  return api("/agent/runs/" + encodeURIComponent(run) + "/confirm", {});
}
export function discard(run: string) {
  return api("/agent/runs/" + encodeURIComponent(run) + "/discard", {});
}
export function detail(id: string) {
  return api<Detail>("/refunds/" + encodeURIComponent(id));
}
export function list(audit: boolean, offset: number, query: string) {
  return api<{ items: Row[] }>(
    (audit ? "/audit-events" : "/approvals") +
      "?limit=20&offset=" +
      offset +
      "&" +
      query,
  );
}
export function decide(id: string, body: Record<string, string>) {
  return api("/approvals/" + encodeURIComponent(id) + "/decision", body);
}

export function auditQuery(values: Record<string, string>) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value.trim())
      params.set(
        key,
        ["since", "until"].includes(key)
          ? new Date(value).toISOString()
          : value.trim(),
      );
  }
  return params.toString();
}
