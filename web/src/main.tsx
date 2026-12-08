import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, type Identity, type Row, type Step } from "./api";
import { Facts, names } from "./facts";
import { Accounts, Members } from "./accounts";
import "./style.css";

function money(value: unknown) {
  return (Number(value) / 100).toLocaleString("zh-CN", {
    style: "currency",
    currency: "CNY",
  });
}
type Notice = (s: string) => void;
type Detail = { request: Row; timeline: Row[]; payment: Row | null };
function fields(form: HTMLFormElement) {
  return Object.fromEntries(new FormData(form)) as Record<string, string>;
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
  const order = steps.find((s) => s.kind === "get_order")?.data;
  const policy = steps.find((s) => s.kind === "policy")?.data;
  const tools = steps.filter((s) => s.kind === "tool");
  async function discard() {
    setBusy(true);
    try {
      await api("/agent/runs/" + encodeURIComponent(run) + "/discard", {});
    } catch (err) {
      notify(String(err));
    } finally {
      refresh((v) => v + 1);
      setBusy(false);
    }
  }
  return (
    <>
      <h1>客服工作台</h1>
      <div className="chat-columns">
        <section className="chat panel">
          <div aria-live="polite" className="stream">
            {steps
              .filter(
                (s) =>
                  !["finished", "get_order", "policy", "tool"].includes(s.kind),
              )
              .map((s) => (
                <section className={"bubble " + s.kind} key={s.seq}>
                  <h3>
                    {s.kind === "proposal"
                      ? s.data.action === "cancel"
                        ? "取消退款申请"
                        : "创建退款申请"
                      : names[s.kind] || s.kind}
                  </h3>
                  <Facts row={s.data} />
                  {s.kind === "message" && tools.length > 0 && (
                    <details>
                      <summary>
                        {state === "running" ? "正在查询" : "查询步骤"} ·{" "}
                        {tools.length} 项
                      </summary>
                      {tools.map((t) => (
                        <p key={t.seq}>
                          {names[String(t.data.name)] || String(t.data.name)}
                        </p>
                      ))}
                    </details>
                  )}
                  {s.kind === "proposal" &&
                    ["confirmation", "unknown", "submitting"].includes(
                      state,
                    ) && (
                      <>
                        <p>
                          {s.data.action === "create"
                            ? "提交后进入主管审批。"
                            : "确认后关闭这笔待审批申请。"}
                        </p>
                        <button disabled={busy} onClick={confirm}>
                          {state === "confirmation"
                            ? s.data.action === "create"
                              ? "确认提交申请"
                              : "确认取消申请"
                            : "使用原操作重试"}
                        </button>
                        {state === "confirmation" && (
                          <button
                            className="secondary"
                            onClick={discard}
                            disabled={busy}
                          >
                            放弃
                          </button>
                        )}
                      </>
                    )}
                  {s.kind === "submitted" &&
                    typeof s.data.request_id === "string" && (
                      <button onClick={() => open(String(s.data.request_id))}>
                        查看退款详情
                      </button>
                    )}
                </section>
              ))}
          </div>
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
        </section>
        <section className="panel order-panel">
          <h2>订单详情</h2>
          {order ? <Facts row={order} /> : <p>查询订单后显示订单信息。</p>}
          {policy && (
            <>
              <h3>政策依据</h3>
              <Facts row={policy} />
            </>
          )}
        </section>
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
          <article className="refund-summary">
            <div>
              <small>退款状态</small>
              <h2>
                {names[String(detail.request.state)] ||
                  String(detail.request.state)}
              </h2>
            </div>
            <div>
              <small>退款金额</small>
              <h2>{money(detail.request.amount_minor)}</h2>
            </div>
            <div>
              <small>订单编号</small>
              <strong>{String(detail.request.order_no)}</strong>
            </div>
          </article>
          {["manual", "reconciling"].includes(String(detail.request.state)) && (
            <p className="warning">
              {detail.request.state === "manual"
                ? "支付结果仍待核实，请联系主管。"
                : "支付渠道尚未确认最终结果，系统将继续核实。"}
            </p>
          )}
          <div className="detail-columns">
            <article>
              <h2>业务时间线</h2>
              <ol className="timeline">
                {detail.timeline.map((e) => (
                  <li key={String(e.id)}>
                    <small>
                      {new Date(String(e.occurred_at)).toLocaleString()}
                    </small>{" "}
                    <strong>
                      {names[String(e.action)] || String(e.action)}
                    </strong>
                    <div>{String(e.actor)}</div>
                    <Facts row={(e.details || {}) as Row} />
                  </li>
                ))}
              </ol>
            </article>
            <section>
              <article>
                <h3>申请信息</h3>
                <Facts row={detail.request} />
              </article>
              {detail.payment && (
                <article>
                  <h3>支付进度</h3>
                  <Facts row={detail.payment} scope="payment" />
                </article>
              )}
            </section>
          </div>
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
  const [decision, setDecision] = useState(""),
    [note, setNote] = useState("");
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
    setDecision("");
    setNote("");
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
          <button>查询</button>{" "}
          <button
            type="reset"
            className="secondary"
            onClick={() => {
              filter("");
              page(0);
              reload((n) => n + 1);
            }}
          >
            重置
          </button>
        </form>
      )}
      <div className={audit ? "" : "approval-columns"}>
        <section className="panel">
          <h2>{audit ? "操作记录" : "待审批"}</h2>
          {audit ? (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    {["时间", "操作人", "业务动作", "申请编号", "详情"].map(
                      (v) => (
                        <th key={v}>{v}</th>
                      ),
                    )}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={String(r.id)}>
                      <td>
                        {new Date(String(r.occurred_at)).toLocaleString()}
                      </td>
                      <td>{String(r.actor)}</td>
                      <td>{names[String(r.action)] || String(r.action)}</td>
                      <td>{String(r.request_id)}</td>
                      <td>
                        <button
                          className="link"
                          onClick={() => open(String(r.request_id))}
                        >
                          查看申请
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            rows.map((r) => (
              <button
                key={String(r.id)}
                className={"ticket " + (selected === r.id ? "chosen" : "")}
                onClick={() => select(String(r.id))}
              >
                <strong>
                  {String(r.order_no)}　{money(r.amount_minor)}
                </strong>
                <small>
                  {String(r.applicant_id)} · {String(r.reason)}
                </small>
                <small>
                  截止 {new Date(String(r.approve_by)).toLocaleString()}
                </small>
              </button>
            ))
          )}
          {rows.length === 0 && <p>当前没有记录</p>}
          <div className="pager">
            <button disabled={!offset} onClick={() => page(offset - 20)}>
              上一页
            </button>
            <button
              disabled={rows.length < 20}
              onClick={() => page(offset + 20)}
            >
              下一页
            </button>
          </div>
        </section>
        {!audit && !detail && (
          <section className="panel">
            <h2>申请详情</h2>
            <p>从待审批队列选择申请。</p>
          </section>
        )}
        {detail && (
          <article className="approval-detail">
            <h2>申请详情</h2>
            <Facts row={detail.request} />
            {detail.request.state !== "pending" && (
              <Facts
                row={{
                  timeline: detail.timeline.filter((e) =>
                    ["approve", "reject"].includes(String(e.action)),
                  ),
                }}
              />
            )}
            {detail.request.state === "pending" && (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const body = fields(e.currentTarget);
                  setBusy(true);
                  try {
                    await api(
                      "/approvals/" +
                        encodeURIComponent(selected) +
                        "/decision",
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
                <fieldset>
                  <legend>审批决定</legend>
                  {[
                    ["approve", "批准"],
                    ["reject", "拒绝"],
                  ].map(([value, label]) => (
                    <label key={value} className="choice">
                      <input
                        type="radio"
                        required
                        name="decision"
                        value={value}
                        checked={decision === value}
                        onChange={() => setDecision(value)}
                      />
                      {label}
                    </label>
                  ))}
                </fieldset>
                <label>
                  审批意见
                  <textarea
                    required
                    name="note"
                    maxLength={2000}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                  />
                </label>
                <button disabled={busy || !decision || !note.trim()}>
                  提交决定
                </button>
              </form>
            )}
          </article>
        )}
      </div>
    </>
  );
}
function App() {
  const [accountPage, resetAccountPage] = useState(0);
  useEffect(() => {
    function openInvite() {
      if (new URLSearchParams(location.hash.slice(1)).has("activate")) {
        enter(null);
        setTab("");
        notify("");
        resetAccountPage((n) => n + 1);
      }
    }
    window.addEventListener("hashchange", openInvite);
    return () => window.removeEventListener("hashchange", openInvite);
  }, []);
  const [me, enter] = useState<Identity | null>(null),
    [notice, notify] = useState(""),
    [tab, setTab] = useState(""),
    [id, setId] = useState("");
  useEffect(() => {
    if (
      !location.hash.startsWith("#activate=") &&
      sessionStorage.getItem("csrf")
    )
      api<Identity>("/auth/me")
        .then(enter)
        .catch(() => sessionStorage.removeItem("csrf"));
  }, []);
  useEffect(() => {
    function ended() {
      sessionStorage.removeItem("csrf");
      enter(null);
      setTab("");
      setId("");
      notify("登录已失效，请重新登录。");
    }
    function refresh() {
      if (me)
        api<Identity>("/auth/me")
          .then(enter)
          .catch(() => {});
    }
    window.addEventListener("rd-session-ended", ended);
    window.addEventListener("rd-permissions-changed", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      window.removeEventListener("rd-session-ended", ended);
      window.removeEventListener("rd-permissions-changed", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [me]);
  const tabs = me
    ? [
        ...(me.roles.includes("support") ? ["客服工作台"] : []),
        ...(me.roles.includes("supervisor") ? ["主管审批"] : []),
        ...(me.roles.some((r) =>
          ["support", "supervisor", "auditor"].includes(r),
        )
          ? ["退款详情", "审计查询"]
          : []),
        ...(me.roles.some((r) => ["owner", "admin"].includes(r))
          ? ["租户管理"]
          : []),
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
        <Accounts
          key={accountPage}
          enter={(v) => {
            enter(v);
            notify("");
            if (v.roles.some((r) => ["admin", "owner"].includes(r)))
              setTab("租户管理");
          }}
        />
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
            {current === "租户管理" ? (
              <Members
                me={me}
                open={tabs.includes("退款详情") ? open : undefined}
              />
            ) : current === "客服工作台" ? (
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
