import type { Row } from "../../shared/types";
export type Step = { seq: number; kind: string; data: Row };
export type Detail = { request: Row; timeline: Row[]; payment: Row | null };
