import { type ReactNode, useEffect, useId, useRef, useState } from "react";

/** The dashboard's own dialog, to confirm an action that changes the agent or a
 * setting. It stays open with the reason if the action is refused. */
export function ConfirmDialog({
  title,
  confirmLabel,
  onConfirm,
  onClose,
  canConfirm = true,
  children,
}: Readonly<{
  title: string;
  confirmLabel: string;
  onConfirm: () => Promise<unknown>;
  onClose: () => void;
  canConfirm?: boolean;
  children: ReactNode;
}>) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  const confirm = () => {
    setBusy(true);
    setError("");
    onConfirm().then(
      () => dialog.current?.close(),
      (reason: unknown) => {
        setError(
          reason instanceof Error && reason.message
            ? reason.message
            : "That didn't work. Please try again.",
        );
        setBusy(false);
      },
    );
  };

  return (
    <dialog
      ref={dialog}
      className="dialog"
      aria-labelledby={titleId}
      onClose={onClose}
    >
      <h2 id={titleId}>{title}</h2>
      <div className="dialog-body">{children}</div>
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
      <div className="dialog-actions">
        <button
          type="button"
          className="secondary"
          onClick={() => dialog.current?.close()}
        >
          Cancel
        </button>
        <button
          type="button"
          className="primary"
          disabled={busy || !canConfirm}
          onClick={confirm}
        >
          {confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
