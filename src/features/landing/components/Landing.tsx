"use client";

import { AccountForm } from "@/features/auth";
import { useViewer } from "../services/account";
import type { Viewer } from "../services/account";
import AboutSection from "./AboutSection";
import LandingNav from "./LandingNav";
import "../landing.css";

// Signing in from the front page lands in the workspace, the same as /login.
function toWorkspace() {
  window.location.assign("/workspace");
}

/**
 * The public front page, laid out like a sign-in page: the top bar, then a headline and, for a
 * visitor, one centred card to log in or create an account, filling the first screen. Someone
 * already signed in gets a button to their workspace in its place. What Mula is follows below.
 */
export default function Landing({ viewer: initialViewer }: { viewer?: Viewer }) {
  const viewer = useViewer(initialViewer);
  return <div className="landing">
    <LandingNav viewer={initialViewer} />
    <main className="landing-main">
      <h1 className="landing-title">Run what&rsquo;s next</h1>
      <p className="landing-tagline">Your business, your agents, one ongoing conversation.</p>
      <EntryPoint viewer={viewer} />
    </main>
    <AboutSection />
  </div>;
}

function EntryPoint({ viewer }: { viewer: Viewer }) {
  // Keeps the card's place while checking, so the page does not jump when the answer comes.
  if (viewer.state === "checking") return <div className="landing-card-placeholder" aria-hidden="true" />;
  if (viewer.state === "signed-in") {
    return <div className="landing-signed-in">
      <a className="download-primary" href="/workspace">Go to workspace</a>
      <p className="landing-signed-in-note">Signed in as {viewer.username}</p>
    </div>;
  }
  return <section className="landing-card" aria-label="Log in or create an account">
    <a className="landing-button" href="/register">Get started</a>
    <p className="landing-divider" aria-hidden="true">or</p>
    <AccountForm mode="login" embedded onSignedIn={toWorkspace} />
  </section>;
}
