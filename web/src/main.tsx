import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, type Identity, type Row, type Step } from "./api";
import { Facts, names } from "./facts";
import "./style.css";

type Notice = (s: string) => void;
type Detail = { request: Row; timeline: Row[]; payment: Row | null };
function fields(form: HTMLFormElement) {
  return Object.fromEntries(new FormData(form)) as Record<string, string>;
}
function Login({
  enter,
  notify,
}: {
  enter: (v: Identity) => void;
  notify: Notice;
}) {
  return (
    <main className="login">
      <h1>登录退款工作台</h1>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            const res = await api<{ csrf_token: string }>(
              "/auth/login",
              fields(e.currentTarget),
            );
            sessionStorage.setItem("csrf", res.csrf_token);
            enter(await api<Identity>("/auth/me"));
            notify("");
          } catch (err) {
            notify(String(err));
          }
        }}
      >
        <label>
          租户
          <input required name="tenant_id" />
        </label>
        <label>
          用户 ID
          <input required name="user_id" autoComplete="username" />
        </label>
        <label>
          密码
          <input
            required
            name="password"
            type="password"
            autoComplete="current-password"
          />
        </label>
        <button>登录</button>
      </form>
    </main>
  );
}
function Chat({
  me,
  notify,
  open,
}: {
  me: Identity;
  notify: Notice;
  open: (id: string) => void;
}) {
  const key = JSON.stringify(["run", me.tenant_id, me.user_id]);
  const [run, setRun] = useState(sessionStorage.getItem(key) || ""),
    [steps, setSteps] = useState<Step[]>([]);
  const [state, setState] = useState(""),
    [busy, setBusy] = useState(false),
    [revision, refresh] = useState(0);
  useEffect(() => {
    let active = true,
      timer: ReturnType<typeof setTimeout>,
      after = 0;
    setSteps([]);
    setState("");
    async function poll() {
      try {
        const data = await api<{ state: string; events: Step[] }>(
          "/agent/runs/" + encodeURIComponent(run) + "?after=" + after,
        );
        if (!active) return;
        setState(data.state);
        setSteps((old) => [...old, ...data.events]);
        after = data.events.at(-1)?.seq ?? after;
        if (data.state === "running") timer = setTimeout(poll, 650);
      } catch (err) {
        if (active) {
          notify(String(err));
          timer = setTimeout(poll, 3000);
        }
      }
    }
    if (run) void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [run, revision]);
  async function confirm() {
    setBusy(true);
    try {
      await api("/agent/runs/" + encodeURIComponent(run) + "/confirm", {});
      refresh((v) => v + 1);
    } catch (err) {
      notify(String(err));
      refresh((v) => v + 1);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <h1>客服工作台</h1>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          setBusy(true);
          notify("");
          try {
            const res = await api<{ id: string }>("/agent/runs", {
              ...fields(form),
              ...(state === "clarification" ? { parent_run_id: run } : {}),
            });
            sessionStorage.setItem(key, res.id);
            setRun(res.id);
            form.reset();
          } catch (err) {
            notify(String(err));
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          客服消息
          <textarea
            required
            name="message"
            maxLength={2000}
            placeholder="查看订单 DEMO-1001 是否能退款，原因是重复购买。"
          />
        </label>
        <button disabled={busy || state === "running"}>发送</button>
      </form>
      <div aria-live="polite">
        {steps
          .filter((s) => s.kind !== "finished")
          .map((s) => (
            <article key={s.seq}>
              {s.kind === "tool" ? (
                <small>
                  调用工具 · {names[String(s.data.name)] || String(s.data.name)}
                </small>
              ) : (
                <>
                  <h3>{names[s.kind] || s.kind}</h3>
                  <Facts row={s.data} />
                </>
              )}
              {s.kind === "proposal" &&
                ["confirmation", "unknown", "submitting"].includes(state) && (
                  <button disabled={busy} onClick={confirm}>
                    {state === "confirmation"
                      ? "核对并确认提交"
                      : "使用原操作重试"}
                  </button>
                )}
              {s.kind === "submitted" &&
                typeof s.data.request_id === "string" && (
                  <button onClick={() => open(String(s.data.request_id))}>
                    查看退款详情
                  </button>
                )}
            </article>
          ))}
      </div>
    </>
  );
}

function DetailView({ id, notify }: { id: string; notify: Notice }) {
  const [target, setTarget] = useState(id),
    [detail, setDetail] = useState<Detail | null>(null),
    [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    setDetail(null);
    if (target)
      api<Detail>("/refunds/" + encodeURIComponent(target))
        .then((v) => {
          if (active) setDetail(v);
        })
        .catch((e) => {
          if (active) notify(String(e));
        });
    return () => {
      active = false;
    };
  }, [target, refresh]);
  return (
    <>
      <h1>退款详情</h1>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setTarget(fields(e.currentTarget).id.trim());
          setRefresh((v) => v + 1);
        }}
      >
        <label>
          申请编号
          <input name="id" defaultValue={id} required />
        </label>
        <button>查询最新状态</button>
      </form>
      {detail && (
        <>
          <article>
            <h2>
              {names[String(detail.request.state)] ||
                String(detail.request.state)}
            </h2>
            <Facts row={detail.request} />
          </article>
          {detail.payment && (
            <article>
              <h3>支付进度</h3>
              <Facts row={detail.payment} scope="payment" />
            </article>
          )}
          <article>
            <h3>业务时间线</h3>
            {detail.timeline.map((e) => (
              <Facts key={String(e.id)} row={e} />
            ))}
          </article>
        </>
      )}
    </>
  );
}
function Queue({
  audit,
  notify,
  open,
}: {
  audit: boolean;
  notify: Notice;
  open: (id: string) => void;
}) {
  const [rows, setRows] = useState<Row[]>([]),
    [offset, page] = useState(0),
    [query, filter] = useState(""),
    [rev, reload] = useState(0);
  const [selected, select] = useState(""),
    [detail, setDetail] = useState<Detail | null>(null),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    setRows([]);
    api<{ items: Row[] }>(
      (audit ? "/audit-events" : "/approvals") +
        "?limit=20&offset=" +
        offset +
        "&" +
        query,
    )
      .then((v) => {
        if (active) setRows(v.items);
      })
      .catch((e) => {
        if (active) notify(String(e));
      });
    return () => {
      active = false;
    };
  }, [audit, offset, query, rev]);
  useEffect(() => {
    let active = true;
    setDetail(null);
    if (selected)
      api<Detail>("/refunds/" + encodeURIComponent(selected))
        .then((v) => {
          if (active) setDetail(v);
        })
        .catch((e) => {
          if (active) notify(String(e));
        });
    return () => {
      active = false;
    };
  }, [selected, rev]);
  return (
    <>
      <h1>{audit ? "审计查询" : "主管审批"}</h1>
      {audit && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const params = new URLSearchParams();
            for (const [k, v] of Object.entries(fields(e.currentTarget)))
              if (v.trim())
                params.set(
                  k,
                  ["since", "until"].includes(k)
                    ? new Date(v).toISOString()
                    : v.trim(),
                );
            filter(params.toString());
            page(0);
            reload((n) => n + 1);
          }}
        >
          <div className="grid">
            {Object.entries({
              user_id: "用户",
              order_no: "订单号",
              request_id: "申请编号",
              since: "开始时间",
              until: "结束时间",
            }).map(([k, v]) => (
              <label key={k}>
                {v}
                <input
                  name={k}
                  type={
                    ["since", "until"].includes(k) ? "datetime-local" : "text"
                  }
                />
              </label>
            ))}
          </div>
          <button>查询</button>
        </form>
      )}
      {rows.length === 0 && <p>当前没有记录</p>}
      {rows.map((r) => (
        <article key={String(r.id)}>
          <strong>{audit ? String(r.action) : String(r.order_no)}</strong>
          <Facts
            row={
              audit
                ? {
                    actor: r.actor,
                    occurred_at: r.occurred_at,
                    details: r.details,
                  }
                : {
                    amount_minor: r.amount_minor,
                    reason: r.reason,
                    approve_by: r.approve_by,
                  }
            }
          />
          <button
            onClick={() =>
              audit ? open(String(r.request_id)) : select(String(r.id))
            }
          >
            {audit ? "查看申请" : "查看并审批"}
          </button>
        </article>
      ))}
      <div className="pager">
        <button disabled={!offset} onClick={() => page(offset - 20)}>
          上一页
        </button>
        <button disabled={rows.length < 20} onClick={() => page(offset + 20)}>
          下一页
        </button>
      </div>
      {detail && (
        <article>
          <h2>申请详情</h2>
          <Facts row={detail.request} />
          {detail.request.state === "pending" && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const body = fields(e.currentTarget);
                setBusy(true);
                try {
                  await api(
                    "/approvals/" + encodeURIComponent(selected) + "/decision",
                    body,
                  );
                  notify("审批决定已保存");
                } catch (err) {
                  notify("审批未提交，已重新读取申请。" + String(err));
                } finally {
                  reload((n) => n + 1);
                  setBusy(false);
                }
              }}
            >
              <label>
                审批决定
                <select name="decision">
                  <option value="approve">批准</option>
                  <option value="reject">拒绝</option>
                </select>
              </label>
              <label>
                审批意见
                <input required name="note" maxLength={2000} />
              </label>
              <button disabled={busy}>提交决定</button>
            </form>
          )}
        </article>
      )}
    </>
  );
}
function App() {
  const [me, enter] = useState<Identity | null>(null),
    [notice, notify] = useState(""),
    [tab, setTab] = useState(""),
    [id, setId] = useState("");
  useEffect(() => {
    if (sessionStorage.getItem("csrf"))
      api<Identity>("/auth/me")
        .then(enter)
        .catch(() => sessionStorage.removeItem("csrf"));
  }, []);
  const tabs = me
    ? [
        ...(me.roles.includes("support") ? ["客服工作台"] : []),
        ...(me.roles.includes("supervisor") ? ["主管审批"] : []),
        "退款详情",
        "审计查询",
      ]
    : [];
  const current = tabs.includes(tab) ? tab : tabs[0];
  function open(value: string) {
    setId(value);
    setTab("退款详情");
    notify("");
  }
  return (
    <>
      <header>
        <b>RefundDesk</b>
        {me && (
          <>
            <span>
              {me.tenant_id} / {me.user_id}
            </span>
            <button
              onClick={async () => {
                try {
                  await api("/auth/logout", {});
                  sessionStorage.removeItem("csrf");
                  enter(null);
                  setTab("");
                  setId("");
                  notify("");
                } catch (err) {
                  notify(String(err));
                }
              }}
            >
              退出
            </button>
          </>
        )}
      </header>
      {notice && <aside role="status">{notice}</aside>}
      {!me ? (
        <Login enter={enter} notify={notify} />
      ) : (
        <div className="layout">
          <nav>
            {tabs.map((t) => (
              <button
                key={t}
                aria-current={t === current ? "page" : undefined}
                onClick={() => {
                  setTab(t);
                  notify("");
                }}
              >
                {t}
              </button>
            ))}
          </nav>
          <main>
            {current === "客服工作台" ? (
              <Chat me={me} notify={notify} open={open} />
            ) : current === "退款详情" ? (
              <DetailView id={id} notify={notify} />
            ) : (
              <Queue
                key={current}
                audit={current === "审计查询"}
                notify={notify}
                open={open}
              />
            )}
          </main>
        </div>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
