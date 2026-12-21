"use client";

import {
  useEffect,
  useId,
  useRef,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
} from "react";
import { errorMessage, AccountError } from "@/lib/api/account";

export function Field({
  label,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  const id = useId();
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <input {...props} id={id} className="field" />
    </div>
  );
}

export function PasswordField({
  label = "Password",
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label?: string }) {
  const id = useId();
  const [visible, setVisible] = useState(false);
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <div className="flex flex-wrap gap-2">
        <input
          {...props}
          id={id}
          type={visible ? "text" : "password"}
          className="field min-w-[9rem] flex-1"
          required
          maxLength={256}
        />
        <button
          className="control"
          type="button"
          aria-controls={id}
          onClick={() => setVisible(!visible)}
        >
          {visible ? "Hide" : "Show"} {label.toLowerCase()}
        </button>
      </div>
    </div>
  );
}

export function Feedback({
  error,
  children,
}: {
  error?: boolean;
  children: ReactNode;
}) {
  const message = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (error && children) message.current?.focus();
  }, [error, children]);
  if (!children) return null;
  return (
    <p
      ref={message}
      tabIndex={error ? -1 : undefined}
      role={error ? "alert" : "status"}
      className={`rounded-lg p-3 text-sm wrap-anywhere ${error ? "bg-[var(--error-bg)] text-[var(--error)]" : "bg-[var(--info-bg)] text-[var(--info)]"}`}
    >
      {children}
    </p>
  );
}

export function Submit({
  children,
  busy,
  disabled,
}: {
  children: ReactNode;
  busy: boolean;
  disabled?: boolean;
}) {
  return (
    <button
      type="submit"
      className="control"
      data-variant="primary"
      disabled={busy || disabled}
    >
      {busy ? "Please wait…" : children}
    </button>
  );
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [retryUntil, setRetryUntil] = useState(0);
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!retryUntil) return;
    const timer = window.setInterval(() => {
      const remaining = Math.max(
        0,
        Math.ceil((retryUntil - Date.now()) / 1000),
      );
      setSeconds(remaining);
      if (!remaining) window.clearInterval(timer);
    }, 250);
    return () => window.clearInterval(timer);
  }, [retryUntil]);
  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (failure) {
      setError(errorMessage(failure));
      if (failure instanceof AccountError && failure.retryAfter > 0) {
        setRetryUntil(Date.now() + failure.retryAfter * 1000);
        setSeconds(failure.retryAfter);
      }
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, seconds, run };
}

export function Dialog({
  title,
  trigger,
  primary = false,
  disabled = false,
  triggerLabel,
  drawer = false,
  children,
}: {
  title: string;
  trigger: string;
  primary?: boolean;
  disabled?: boolean;
  triggerLabel?: string;
  drawer?: boolean;
  children: (close: () => void) => ReactNode;
}) {
  const label = useId();
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [open, setOpen] = useState(false);
  const dialogId = label + "-dialog";
  useEffect(() => {
    if (open && ref.current && !ref.current.open) {
      ref.current.showModal();
      heading.current?.focus();
    }
  }, [open]);
  return (
    <>
      <button
        type="button"
        className="control"
        data-variant={primary ? "primary" : undefined}
        disabled={disabled}
        aria-label={triggerLabel}
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        {trigger}
      </button>
      <dialog
        id={dialogId}
        ref={ref}
        className="shell-dialog"
        data-drawer={drawer ? "" : undefined}
        aria-labelledby={label}
        onClose={(event) => {
          if (event.target === event.currentTarget) setOpen(false);
        }}
        onKeyDown={(event) => event.stopPropagation()}
      >
        <h2 id={label} tabIndex={-1} ref={heading}>
          {title}
        </h2>
        {open && (
          <div className="mt-4 space-y-4">
            {children(() => {
              const dialog = document.getElementById(dialogId);
              if (dialog instanceof HTMLDialogElement) dialog.close();
            })}
          </div>
        )}
      </dialog>
    </>
  );
}
