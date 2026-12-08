import { useEffect, useState } from "react";
import type { Row, Notice } from "../../shared/types";
import type { Detail } from "./types";
import { fields, money } from "../../shared/lib/forms";
import { Facts, names } from "./Facts";
import * as refundService from "./service";
export function Queue({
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
    refundService
      .list(audit, offset, query)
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
      refundService
        .detail(selected)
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
            filter(refundService.auditQuery(fields(e.currentTarget)));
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
                    await refundService.decide(selected, body);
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
