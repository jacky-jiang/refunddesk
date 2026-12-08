import { useEffect, useState } from "react";
import type { Identity, Notice } from "../../shared/types";
import type { Step } from "./types";
import { fields } from "../../shared/lib/forms";
import { Facts, names } from "./Facts";
import * as refundService from "./service";
export function Chat({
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
        const data = await refundService.events(run, after);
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
      await refundService.confirm(run);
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
      await refundService.discard(run);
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
                const res = await refundService.start({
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
