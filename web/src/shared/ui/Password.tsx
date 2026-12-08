import { useState } from "react";
export function Password({
  name,
  label,
  current = false,
  show = false,
}: {
  name: string;
  label: string;
  current?: boolean;
  show?: boolean;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <label>
      {label}
      <span className="password">
        <input
          name={name}
          aria-label={label}
          required
          minLength={current ? 1 : 12}
          maxLength={128}
          autoComplete={current ? "current-password" : "new-password"}
          type={visible ? "text" : "password"}
        />
        {show && (
          <button
            type="button"
            className="plain"
            aria-label={visible ? "隐藏密码" : "显示密码"}
            aria-pressed={visible}
            onClick={() => setVisible(!visible)}
          >
            {visible ? "隐藏" : "显示"}
          </button>
        )}
      </span>
    </label>
  );
}
