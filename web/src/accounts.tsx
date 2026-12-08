import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError, type Identity } from "./api";

const roleNames: Record<string, string> = {
  support: "客服",
  supervisor: "主管",
  auditor: "审计",
};
type LoginIds = { tenant_id: string; user_id: string };
type Member = {
  user_id: string;
  display_name: string;
  management: string;
  roles: string[];
  state: string;
  enabled: boolean;
};
type InviteResult = { user_id: string; activation_token?: string };
function data(form: HTMLFormElement) {
  return new FormData(form);
}

function Password({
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
function RoleFields({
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
function Copy({ value, label }: { value: string; label: string }) {
  const [feedback, setFeedback] = useState("");
  return (
    <>
      <button
        type="button"
        className="secondary"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            setFeedback("已复制");
          } catch {
            setFeedback("请选中上方内容复制");
          }
        }}
      >
        {label}
      </button>{" "}
      <small role="status">{feedback}</small>
    </>
  );
}
export function Accounts({ enter }: { enter: (v: Identity) => void }) {
  const [token] = useState(
    () => new URLSearchParams(location.hash.slice(1)).get("activate") || "",
  );
  const [mode, setMode] = useState<
    "login" | "register" | "activate" | "success"
  >(token ? "activate" : "login");
  const [ids, setIds] = useState<LoginIds | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [tenantName, setTenantName] = useState(""),
    [person, setPerson] = useState(""),
    [preview, setPreview] = useState<LoginIds | null>(null);
  useEffect(() => {
    let live = true;
    setPreview(null);
    if (mode !== "register" || !tenantName.trim() || !person.trim()) return;
    const timer = setTimeout(
      () =>
        api<LoginIds>("/tenants/preview", {
          tenant_name: tenantName,
          name: person,
        })
          .then((v) => {
            if (live) setPreview(v);
          })
          .catch(() => {}),
      350,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [mode, tenantName, person]);
  const [key, setKey] = useState(
    () => sessionStorage.getItem("registration-key") || crypto.randomUUID(),
  );
  function switchMode(next: "login" | "register") {
    setError("");
    setMode(next);
  }
  async function signIn(ids: LoginIds, password: string) {
    const result = await api<{ csrf_token: string }>("/auth/login", {
      ...ids,
      password,
    });
    sessionStorage.setItem("csrf", result.csrf_token);
    return api<Identity>("/auth/me");
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const values = data(e.currentTarget),
      password = String(values.get("password"));
    setError("");
    if (mode !== "login" && password !== values.get("repeat")) {
      setError("两次输入的密码不一致。");
      return;
    }
    setBusy(true);
    try {
      if (mode === "login") {
        enter(
          await signIn(
            {
              tenant_id: String(values.get("tenant_id")).trim(),
              user_id: String(values.get("user_id")).trim(),
            },
            password,
          ),
        );
      } else if (mode === "register") {
        sessionStorage.setItem("registration-key", key);
        const created = await api<LoginIds>(
          "/tenants",
          {
            tenant_name: values.get("tenant_name"),
            name: values.get("name"),
            password,
            roles: values.getAll("roles"),
          },
          { "Idempotency-Key": key },
        );
        setIds(created);
        setMode("success");
        sessionStorage.removeItem("registration-key");
        setKey(crypto.randomUUID());
        setIdentity(await signIn(created, password));
      } else {
        const activated = await api<LoginIds>("/auth/activate", {
          token,
          password,
        });
        setIds(activated);
        history.replaceState(null, "", location.pathname);
        setMode("login");
        enter(await signIn(activated, password));
      }
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "服务暂时不可用，请稍后重试。",
      );
    } finally {
      setBusy(false);
    }
  }
  const titles = {
    login: "登录退款工作台",
    register: "注册新租户",
    activate: "激活成员账号",
    success: "租户已创建",
  };
  return (
    <main className="account">
      <section className="account-card">
        <h1>{titles[mode]}</h1>
        {mode === "success" && ids ? (
          <>
            <dl>
              <div>
                <dt>租户 ID</dt>
                <dd>
                  {ids.tenant_id}{" "}
                  <Copy value={ids.tenant_id} label="复制租户 ID" />
                </dd>
              </div>
              <div>
                <dt>用户 ID</dt>
                <dd>
                  {ids.user_id} <Copy value={ids.user_id} label="复制用户 ID" />
                </dd>
              </div>
            </dl>
            <Copy
              value={"租户 ID " + ids.tenant_id + "\n用户 ID " + ids.user_id}
              label="复制登录信息"
            />
            {error && <p role="alert">{error}</p>}
            <button
              className="primary wide"
              disabled={busy}
              onClick={() => (identity ? enter(identity) : switchMode("login"))}
            >
              {identity ? "进入租户管理" : "前往登录"}
            </button>
          </>
        ) : (
          <form key={mode} onSubmit={submit}>
            {mode === "login" && (
              <>
                <label>
                  租户 ID
                  <input
                    required
                    autoFocus
                    name="tenant_id"
                    maxLength={128}
                    defaultValue={ids?.tenant_id}
                  />
                </label>
                <label>
                  用户 ID
                  <input
                    required
                    name="user_id"
                    maxLength={128}
                    autoComplete="username"
                    defaultValue={ids?.user_id}
                  />
                </label>
              </>
            )}
            {mode === "register" && (
              <>
                <label>
                  租户名称
                  <input
                    required
                    autoFocus
                    name="tenant_name"
                    maxLength={128}
                    value={tenantName}
                    onChange={(e) => setTenantName(e.target.value)}
                  />
                </label>
                <label>
                  创建人姓名
                  <input
                    required
                    name="name"
                    maxLength={128}
                    autoComplete="name"
                    value={person}
                    onChange={(e) => setPerson(e.target.value)}
                  />
                </label>
                <p className="hint">
                  {preview
                    ? "预计租户 ID " +
                      preview.tenant_id +
                      " · 用户 ID " +
                      preview.user_id +
                      "，以注册结果为准。"
                    : "系统将根据租户名称和姓名生成登录 ID。"}
                </p>
              </>
            )}
            {mode === "activate" && <p>为管理员邀请的账号设置登录密码。</p>}
            <Password
              name="password"
              label={mode === "login" ? "密码" : "设置密码（12 至 128 个字符）"}
              current={mode === "login"}
              show
            />
            {mode !== "login" && <Password name="repeat" label="确认密码" />}
            {mode === "register" && (
              <details>
                <summary>为创建人选择退款业务角色（可选）</summary>
                <RoleFields />
              </details>
            )}
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <button className="wide" disabled={busy}>
              {busy
                ? "正在提交…"
                : mode === "login"
                  ? "登录"
                  : mode === "register"
                    ? "创建租户"
                    : "激活并登录"}
            </button>
            {mode !== "activate" && (
              <button
                type="button"
                className="link wide"
                onClick={() =>
                  switchMode(mode === "login" ? "register" : "login")
                }
              >
                {mode === "login" ? "注册新租户" : "返回登录"}
              </button>
            )}
            {mode === "activate" && (
              <button
                type="button"
                className="link wide"
                onClick={() => {
                  history.replaceState(null, "", location.pathname);
                  switchMode("login");
                }}
              >
                返回登录
              </button>
            )}
          </form>
        )}
      </section>
    </main>
  );
}

export function Members({
  me,
  open,
}: {
  me: Identity;
  open?: (id: string) => void;
}) {
  const [rows, setRows] = useState<Member[]>([]),
    [name, setName] = useState(""),
    [offset, page] = useState(0),
    [rev, reload] = useState(0);
  const [edit, setEdit] = useState<Member | "new" | null>(null),
    [remove, setRemove] = useState<Member | null>(null);
  const [selectedRoles, setSelectedRoles] = useState<string[]>([]),
    [admin, setAdmin] = useState(false);
  const [result, setResult] = useState<InviteResult | null>(null),
    [error, setError] = useState(""),
    [blocked, setBlocked] = useState<string[]>([]),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    api<{ name: string; items: Member[] }>(
      "/tenant/members?limit=30&offset=" + offset,
    )
      .then((v) => {
        if (live) {
          setRows(v.items);
          setName(v.name);
        }
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [offset, rev]);
  function reset() {
    setError("");
    setBlocked([]);
    setResult(null);
    setRemove(null);
    setEdit(null);
  }
  function begin(member: Member | "new") {
    reset();
    setSelectedRoles(member === "new" ? [] : member.roles);
    setAdmin(member !== "new" && member.management === "admin");
    setEdit(member);
  }
  async function mutate(path: string, body: unknown) {
    if (busy) return;
    setBusy(true);
    setError("");
    setBlocked([]);
    try {
      const v = await api<InviteResult>("/tenant/members" + path, body);
      reset();
      setResult(v);
      reload((n) => n + 1);
    } catch (e) {
      if (e instanceof ApiError) setBlocked(e.blocking);
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  const link = result?.activation_token
    ? location.origin +
      location.pathname +
      "#activate=" +
      encodeURIComponent(result.activation_token)
    : "";
  return (
    <>
      <div className="toolbar">
        <div>
          <h1>租户管理</h1>
          <p>
            {name} · {me.tenant_id}{" "}
            <Copy value={me.tenant_id} label="复制租户 ID" />
          </p>
        </div>
        <button onClick={() => begin("new")}>添加成员</button>
      </div>
      <section className="panel">
        <h2>成员列表</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {[
                  "姓名 / 用户 ID",
                  "管理身份",
                  "退款业务角色",
                  "状态",
                  "操作",
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.user_id}>
                  <td>
                    <strong>{m.display_name}</strong>
                    <br />
                    <small>{m.user_id}</small>
                  </td>
                  <td>
                    {
                      { owner: "创建人", admin: "管理员", member: "成员" }[
                        m.management
                      ]
                    }
                  </td>
                  <td>{m.roles.map((r) => roleNames[r]).join("、") || "—"}</td>
                  <td>
                    {!m.enabled
                      ? "已停用"
                      : m.state === "invited"
                        ? "待激活"
                        : "已激活"}
                  </td>
                  <td>
                    {m.user_id !== me.user_id && (
                      <>
                        <button className="link" onClick={() => begin(m)}>
                          设置角色
                        </button>
                        {m.state === "invited" && (
                          <button
                            className="link"
                            disabled={busy}
                            onClick={() =>
                              mutate(
                                "/" +
                                  encodeURIComponent(m.user_id) +
                                  "/reinvite",
                                {},
                              )
                            }
                          >
                            重新生成链接
                          </button>
                        )}
                        {m.management !== "owner" && (
                          <button
                            className="link danger"
                            onClick={() => {
                              reset();
                              setRemove(m);
                            }}
                          >
                            移除
                          </button>
                        )}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="pager">
          <button disabled={!offset} onClick={() => page(offset - 30)}>
            上一页
          </button>
          <button disabled={rows.length < 30} onClick={() => page(offset + 30)}>
            下一页
          </button>
        </div>
      </section>
      {edit && (
        <form
          key={edit === "new" ? "new" : edit.user_id}
          onSubmit={(e) => {
            e.preventDefault();
            const v = data(e.currentTarget);
            void mutate(
              edit === "new"
                ? ""
                : "/" + encodeURIComponent(edit.user_id) + "/roles",
              {
                admin,
                roles: selectedRoles,
                ...(edit === "new" ? { name: v.get("name") } : {}),
              },
            );
          }}
        >
          <h2>
            {edit === "new" ? "添加成员" : "设置角色 · " + edit.display_name}
          </h2>
          {edit === "new" && (
            <label>
              姓名
              <input required autoFocus maxLength={128} name="name" />
            </label>
          )}
          <fieldset>
            <legend>租户管理权限</legend>
            <label className="choice">
              <input
                type="checkbox"
                disabled={edit !== "new" && edit.management === "owner"}
                checked={admin}
                onChange={(e) => setAdmin(e.target.checked)}
              />
              管理员
            </label>
          </fieldset>
          <RoleFields
            initial={edit === "new" ? [] : edit.roles}
            onChange={setSelectedRoles}
          />
          {edit !== "new" && (
            <p>
              变更前：
              {[
                ...(edit.management === "admin" ? ["管理员"] : []),
                ...edit.roles.map((r) => roleNames[r]),
              ].join("、")}{" "}
              → 变更后：
              {[
                ...(admin ? ["管理员"] : []),
                ...selectedRoles.map((r) => roleNames[r]),
              ].join("、") || "未选择"}
            </p>
          )}
          <button
            disabled={
              busy ||
              (!admin &&
                !selectedRoles.length &&
                (edit === "new" || edit.management !== "owner"))
            }
          >
            {edit === "new" ? "创建成员" : "保存变更"}
          </button>{" "}
          <button type="button" className="secondary" onClick={reset}>
            取消
          </button>
        </form>
      )}
      {remove && (
        <article>
          <h2>移除成员</h2>
          <p>
            将 {remove.display_name}（{remove.user_id}）移出 {name}{" "}
            后，该成员将失去本租户访问权限，历史操作记录保留。
          </p>
          <button
            disabled={busy}
            onClick={() =>
              mutate("/" + encodeURIComponent(remove.user_id) + "/remove", {})
            }
          >
            确认移除
          </button>{" "}
          <button className="secondary" onClick={reset}>
            取消
          </button>
        </article>
      )}
      {error && (
        <article role="alert" className="error">
          {error}
          {blocked.map((id) => (
            <div key={id}>
              {open ? (
                <button className="link" onClick={() => open(id)}>
                  {id} · 查看申请
                </button>
              ) : (
                id
              )}
            </div>
          ))}
        </article>
      )}
      {link ? (
        <article>
          <h2>成员激活链接</h2>
          <p>{result?.user_id} · 有效期 24 小时，请单独交给该成员。</p>
          <input readOnly aria-label="激活链接" value={link} />
          <Copy value={link} label="复制激活链接" />
        </article>
      ) : (
        result && <p role="status">已保存对 {result.user_id} 的变更。</p>
      )}
    </>
  );
}
