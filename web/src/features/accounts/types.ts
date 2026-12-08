export type LoginIds = { tenant_id: string; user_id: string };
export type Member = {
  user_id: string;
  display_name: string;
  management: string;
  roles: string[];
  state: string;
  enabled: boolean;
};
export type InviteResult = { user_id: string; activation_token?: string };
