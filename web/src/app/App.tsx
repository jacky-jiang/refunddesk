import { useEffect, useState } from "react";
import type { Identity } from "../shared/types";
import { AccountsPage, WorkbenchPage } from "../pages";
import { accountService } from "../features/accounts";
export function App() {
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
      accountService
        .me()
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
        accountService
          .me()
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
  const tabs = accountService.availableTabs(me?.roles || []);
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
                  await accountService.logout();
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
        <AccountsPage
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
          <WorkbenchPage
            current={current}
            me={me}
            id={id}
            notify={notify}
            open={open}
            canViewRefunds={tabs.includes("退款详情")}
          />
        </div>
      )}
    </>
  );
}
