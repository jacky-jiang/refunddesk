import type { Row } from "../../shared/types";
export const names: Record<string, string> = {
  ORDER_UNPAID: "订单尚未支付",
  PAYMENT_TIME_INVALID: "支付时间异常",
  REFUND_WINDOW_EXPIRED: "已超过退款申请时限",
  ORDER_SHIPPED: "订单已发货",
  ORDER_ALREADY_REFUNDED: "订单已完成退款",
  REFUND_RESERVED: "订单已有退款预留",
  EXISTING_REFUND_REQUEST: "已有生效中的退款申请",
  AMOUNT_INVALID: "订单金额或币种不符合政策",
  APPROVAL_EXPIRED: "审批已过期",
  EXECUTION_EXPIRED: "执行期限已过",
  REJECTED: "主管已拒绝",
  CANCELLED: "客服已取消",
  TOOL_OUTCOME_UNKNOWN: "提交结果待核实，可使用原操作重试",
  WAIT_APPROVAL: "等待主管审批",
  WAIT_EXECUTION: "等待系统执行",
  WAIT_RESULT: "等待支付结果",
  WAIT_RECONCILIATION: "等待支付核实",
  CONTACT_SUPERVISOR: "联系主管核实",
  CONTACT_SUPPORT: "联系售后客服",
  NONE: "已结束",
  discarded: "已放弃本次操作",
  policy: "政策依据",
  read_policy: "读取政策版本",
  version: "版本",
  rules: "规则",
  apply_hours: "申请时限（小时）",
  approval_hours: "审批时限（小时）",
  execution_start_minutes: "执行时限（分钟）",
  full_refund_only: "仅全额退款",
  unshipped_only: "限未发货",
  supervisor_required: "主管审批",
  order_no: "订单号",
  request_id: "申请编号",
  id: "编号",
  state: "当前状态",
  amount_minor: "金额",
  currency: "币种",
  reason: "原因",
  policy_version: "政策版本",
  paid_at: "支付时间",
  shipped_at: "发货时间",
  refund_state: "订单退款状态",
  refundable_amount_minor: "可退款金额",
  eligible: "退款资格",
  reason_codes: "资格依据",
  evaluated_at: "评估时间",
  target: "确认对象",
  action: "操作",
  close_reason: "关闭原因",
  created_at: "创建时间",
  approve_by: "审批期限",
  start_by: "执行期限",
  occurred_at: "操作时间",
  actor: "操作人",
  applicant_id: "申请人",
  payment: "支付进度",
  request: "退款申请",
  timeline: "业务时间线",
  job_state: "任务状态",
  channel_ref: "渠道流水号",
  details: "详情",
  reconcile_attempts: "核实次数",
  next_action: "后续操作",
  run_at: "执行时间",
  note: "审批意见",
  decision: "决定",
  create: "创建申请",
  cancel: "取消申请",
  pending: "待主管审批",
  approved: "审批已通过",
  executing: "执行中",
  reconciling: "结果未知，核实中",
  manual: "待人工核实",
  succeeded: "退款成功",
  failed: "失败",
  closed: "已关闭",
  none: "无退款",
  reserved: "已预留",
  refunded: "已退款",
  unknown: "结果未知",
  get_order: "查询订单",
  evaluate_refund: "评估资格",
  get_refund_status: "查询退款进度",
  proposal: "操作确认",
  submitted: "提交结果",
  error: "处理异常",
  code: "错误代码",
  text: "客服消息",
  clarify: "需补充信息",
  message: "消息",
  approve: "批准",
  reject: "拒绝",
  tenant_id: "租户",
  applicant_role: "申请角色",
  support: "客服",
  supervisor: "主管",
  auditor: "审计",
  trace_id: "跟踪编号",
  payment_key: "支付操作标识",
};
export function Facts({ row, scope }: { row: Row; scope?: string }) {
  return (
    <dl>
      {Object.entries(row)
        .filter(([k]) => !["limit", "offset", "missing"].includes(k))
        .map(([key, value]) => (
          <div key={key}>
            <dt>{names[key] || key}</dt>
            <dd>{render(key, value, scope)}</dd>
          </div>
        ))}
    </dl>
  );
}
function render(key: string, value: unknown, scope?: string): React.ReactNode {
  if (value == null) return "—";
  if (Array.isArray(value))
    return value.length
      ? value.map((v, i) => <section key={i}>{render(key, v, scope)}</section>)
      : "—";
  if (typeof value === "object")
    return <Facts row={value as Row} scope={key} />;
  if (key.endsWith("_minor") && typeof value === "number")
    return (value / 100).toLocaleString("zh-CN", {
      style: "currency",
      currency: "CNY",
    });
  if (key === "state" && scope === "payment" && value === "pending")
    return "等待渠道处理";
  if (typeof value === "boolean") {
    if (key === "eligible") return value ? "符合" : "不符合";
    return value ? "是" : "否";
  }
  if (typeof value === "string" && /^\d{4}-\d\d-\d\dT/.test(value))
    return new Date(value).toLocaleString();
  return [
    "action",
    "state",
    "refund_state",
    "job_state",
    "decision",
    "reason_codes",
    "close_reason",
    "next_action",
    "code",
    "applicant_role",
  ].includes(key)
    ? names[String(value)] || String(value)
    : String(value);
}
