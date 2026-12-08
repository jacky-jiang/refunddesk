export function fields(form: HTMLFormElement) {
  return Object.fromEntries(new FormData(form)) as Record<string, string>;
}
export function data(form: HTMLFormElement) {
  return new FormData(form);
}
export function money(value: unknown) {
  return (Number(value) / 100).toLocaleString("zh-CN", {
    style: "currency",
    currency: "CNY",
  });
}
