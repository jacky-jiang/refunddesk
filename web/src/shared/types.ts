export type Row = Record<string, unknown>;
export type Identity = { tenant_id: string; user_id: string; roles: string[] };

export type Notice = (message: string) => void;
