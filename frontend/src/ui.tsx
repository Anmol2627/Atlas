import { useEffect, useRef, type ReactNode } from "react";
import { LoaderCircle, X, Inbox } from "lucide-react";
import { errorText } from "./api";
export function Busy({ label = "Loading…" }: { label?: string }) {
  return (
    <div role="status" className="row muted py-5 justify-center">
      <LoaderCircle size={17} className="animate-spin" />
      {label}
    </div>
  );
}
export function ErrorBox({ error }: { error: unknown }) {
  return error ? (
    <div className="alert" role="alert">
      {errorText(error)}
    </div>
  ) : null;
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <Inbox size={23} />
      {children}
    </div>
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={close}>
      <div className="between mb-5">
        <h2>{title}</h2>
        <button className="icon" aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Badge({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className={"badge " + (ok ? "good" : "")}>
      <i />
      {label}
    </span>
  );
}
export function Heading({
  title,
  sub,
  children,
}: {
  title: string;
  sub: string;
  children?: ReactNode;
}) {
  return (
    <header className="between flex-wrap gap-3">
      <div>
        <h1>{title}</h1>
        <p className="mt-1">{sub}</p>
      </div>
      {children}
    </header>
  );
}
