import { data } from "../../shared/lib/forms";
export const roleNames: Record<string, string> = {
  support: "客服",
  supervisor: "主管",
  auditor: "审计",
};
export function RoleFields({
  initial = [],
  onChange,
}: {
  initial?: string[];
  onChange?: (roles: string[]) => void;
}) {
  return (
    <fieldset>
      <legend>退款业务角色</legend>
      {Object.entries(roleNames).map(([role, label]) => (
        <label key={role} className="choice">
          <input
            type="checkbox"
            name="roles"
            value={role}
            defaultChecked={initial.includes(role)}
            onChange={(e) => {
              const f = e.currentTarget.form;
              if (f) onChange?.(data(f).getAll("roles").map(String));
            }}
          />
          {label}
        </label>
      ))}
    </fieldset>
  );
}
