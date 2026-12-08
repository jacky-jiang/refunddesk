import { Members } from "../features/accounts";
import { Chat, DetailView, Queue } from "../features/refunds";
import type { Identity, Notice } from "../shared/types";

export function WorkbenchPage({
  current,
  me,
  id,
  notify,
  open,
  canViewRefunds,
}: {
  current: string | undefined;
  me: Identity;
  id: string;
  notify: Notice;
  open: (id: string) => void;
  canViewRefunds: boolean;
}) {
  return (
    <main>
      {current === "租户管理" ? (
        <Members me={me} open={canViewRefunds ? open : undefined} />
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
  );
}
