import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../../shared/api/client";
import type { Identity } from "../../shared/types";
import { data } from "../../shared/lib/forms";
import { Copy } from "../../shared/ui/Copy";
import { Password } from "../../shared/ui/Password";
import { RoleFields } from "./RoleFields";
import type { LoginIds } from "./types";
import * as accountService from "./service";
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
        accountService
          .preview({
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
  const [key, setKey] = useState(accountService.registrationKey);
  function switchMode(next: "login" | "register") {
    setError("");
    setMode(next);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const values = data(e.currentTarget),
      password = String(values.get("password"));
    setError("");
    if (
      mode !== "login" &&
      !accountService.passwordsMatch(password, values.get("repeat"))
    ) {
      setError("两次输入的密码不一致。");
      return;
    }
    setBusy(true);
    try {
      if (mode === "login") {
        enter(
          await accountService.signIn(
            {
              tenant_id: String(values.get("tenant_id")).trim(),
              user_id: String(values.get("user_id")).trim(),
            },
            password,
          ),
        );
      } else if (mode === "register") {
        const created = await accountService.register(
          {
            tenant_name: String(values.get("tenant_name")),
            name: String(values.get("name")),
            password,
            roles: values.getAll("roles").map(String),
          },
          key,
        );
        setIds(created);
        setMode("success");
        setKey(accountService.registrationKey());
        setIdentity(await accountService.signIn(created, password));
      } else {
        const activated = await accountService.activate({
          token,
          password,
        });
        setIds(activated);
        history.replaceState(null, "", location.pathname);
        setMode("login");
        enter(await accountService.signIn(activated, password));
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
