import { useEffect, useState } from "react";
import type { Row, Notice } from "../../shared/types";
import type { Detail } from "./types";
import { fields, money } from "../../shared/lib/forms";
import { Facts, names } from "./Facts";
import * as refundService from "./service";
export function DetailView({ id, notify }: { id: string; notify: Notice }) {
  const [target, setTarget] = useState(id),
    [detail, setDetail] = useState<Detail | null>(null),
    [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    setDetail(null);
    if (target)
      refundService
        .detail(target)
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
