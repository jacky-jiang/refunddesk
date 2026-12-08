import { useEffect, useState } from "react";
import { ApiError } from "../../shared/api/client";
import type { Identity } from "../../shared/types";
import { data } from "../../shared/lib/forms";
import { Copy } from "../../shared/ui/Copy";
import { RoleFields, roleNames } from "./RoleFields";
import type { Member, InviteResult } from "./types";
import * as accountService from "./service";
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
    accountService
      .listMembers(offset)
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
      const v = await accountService.changeMember(path, body);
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
