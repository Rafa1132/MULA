"use client";

import { useEffect, useRef, useState } from "react";
import { MulaLogo } from "@/common/components";
import { signOut, useViewer } from "../services/account";
import type { Viewer } from "../services/account";

type Section = "download" | "pricing";

// The public pages' top bar: the logo and the section links on the left, and on the right a Log in
// button for visitors or a profile menu for someone signed in. The current page's link is highlighted.
// `viewer` is what the server already knows (getViewer), so the right button is there from the
// first paint; without it the browser checks.
export default function LandingNav({ current, viewer: initialViewer }: { current?: Section; viewer?: Viewer }) {
  const viewer = useViewer(initialViewer);
  return <header className="landing-nav">
    <a href="/" className="landing-home" aria-label="Mula home"><MulaLogo /></a>
    <nav className="landing-nav-links" aria-label="Mula">
      <NavLink href="/download" label="Download" current={current === "download"} />
      {/* The Catalogue is a separate page with no top bar, so it is never the current page here. */}
      <NavLink href="/mula-catalogue" label="Catalogue" current={false} newTab />
      <NavLink href="/pricing" label="Pricing" current={current === "pricing"} />
    </nav>
    <div className="landing-nav-account"><AccountArea viewer={viewer} /></div>
  </header>;
}

type NavLinkProps = { href: string; label: string; current: boolean; newTab?: boolean };

// `newTab` opens the page in a new tab (the Catalogue, so browsing it keeps the page you came
// from). A current page's own link never does: it would only open a copy of what is on screen.
function NavLink({ href, label, current, newTab = false }: NavLinkProps) {
  if (current) {
    return <a href={href} className="landing-nav-current" aria-current="page">{label}</a>;
  }
  if (newTab) {
    return <a href={href} target="_blank" rel="noopener noreferrer">
      {label}<span className="sr-only"> (opens in a new tab)</span>
    </a>;
  }
  return <a href={href}>{label}</a>;
}

function AccountArea({ viewer }: { viewer: Viewer }) {
  // Nothing while checking, so a signed-in visitor never sees Log in flash first.
  if (viewer.state === "checking") return null;
  if (viewer.state === "signed-out") return <a className="landing-login" href="/login">Log in</a>;
  return <ProfileMenu username={viewer.username} />;
}

// The signed-in visitor's initial in a circle; it opens a small menu with the workspace and sign out.
function ProfileMenu({ username }: { username: string }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const menu = useRef<HTMLDivElement>(null);

  // Close on a click outside the menu or on Escape.
  useEffect(() => {
    if (!open) return;
    function onPointer(event: PointerEvent) {
      if (menu.current && !menu.current.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  async function onSignOut() {
    setBusy(true);
    setError("");
    try {
      await signOut();
    } catch (failure) {
      if (failure instanceof Error) setError(failure.message);
      setBusy(false);
    }
  }

  return <div className="profile" ref={menu}>
    <button type="button" className="profile-button" aria-expanded={open} aria-haspopup="true" aria-label={`Account: ${username}`} onClick={() => setOpen(!open)}>
      <span className="profile-avatar" aria-hidden="true">{username.slice(0, 1).toUpperCase()}</span>
    </button>
    {open && <div className="profile-menu">
      <p className="profile-name">Signed in as <strong>{username}</strong></p>
      <a href="/workspace">Open workspace</a>
      <button type="button" onClick={onSignOut} disabled={busy}>Sign out</button>
      {error && <p className="profile-error" role="alert">{error}</p>}
    </div>}
  </div>;
}
