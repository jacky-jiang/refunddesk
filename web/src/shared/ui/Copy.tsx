import { useState } from "react";
export function Copy({ value, label }: { value: string; label: string }) {
  const [feedback, setFeedback] = useState("");
  return (
    <>
      <button
        type="button"
        className="secondary"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            setFeedback("已复制");
          } catch {
            setFeedback("请选中上方内容复制");
          }
        }}
      >
        {label}
      </button>{" "}
      <small role="status">{feedback}</small>
    </>
  );
}
