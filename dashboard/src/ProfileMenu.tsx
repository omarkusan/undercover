import { useEffect, useId, useRef, useState } from "react";
import type { SignedInHandler } from "./api";
import { signOut } from "./supabase";

export const SETTINGS = "#/settings";

export function SignOutButton({
  className = "secondary",
}: Readonly<{ className?: string }>) {
  return (
    <button
      type="button"
      className={className}
      onClick={() => {
        void signOut();
      }}
    >
      Sign out
    </button>
  );
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .map((part) => part.charAt(0))
    .join("")
    .slice(0, 2);
}

/** The signed-in handler's button, opening who they are, the settings and
 * signing out. It closes on Escape, a click outside or focus moving away. */
export function ProfileMenu({
  handler,
  current,
}: Readonly<{ handler: SignedInHandler; current: boolean }>) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      const inside =
        event.target instanceof Node && root.current?.contains(event.target);
      if (!inside) setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div
      className="profile"
      ref={root}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <button
        ref={button}
        type="button"
        className={current ? "profile-button current" : "profile-button"}
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => {
          setOpen(!open);
        }}
      >
        <span className="avatar" aria-hidden="true">
          {initials(handler.name)}
        </span>
        {handler.name}
        <span className="caret" aria-hidden="true" />
      </button>
      <div id={menuId} className="profile-menu" tabIndex={-1} hidden={!open}>
        <div className="profile-card">
          <span className="avatar" aria-hidden="true">
            {initials(handler.name)}
          </span>
          <div>
            <p className="profile-name">{handler.name}</p>
            <p className="muted">{handler.role}</p>
            <p className="muted">{handler.email}</p>
          </div>
          <p className="profile-authority">
            {handler.can_approve_over_limit
              ? "Can sign off payouts over the limit"
              : "Can't sign off payouts over the limit"}
          </p>
        </div>
        <a
          className="menu-item"
          href={SETTINGS}
          aria-current={current ? "page" : undefined}
          onClick={() => {
            setOpen(false);
          }}
        >
          Settings
        </a>
        <SignOutButton className="menu-item" />
      </div>
    </div>
  );
}
