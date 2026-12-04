"use client";

import { AccountForm } from "@/features/auth";
import AboutSection from "./AboutSection";
import LandingNav from "./LandingNav";
import "../landing.css";

// Signing in from the front page lands in the workspace, the same as /login.
function toWorkspace() {
  window.location.assign("/workspace");
}

/**
 * The public front page, laid out like a sign-in page: the top bar, then a headline and one
 * centred card to log in or create an account, filling the first screen. What Mula is follows
 * below it. It does no sign-in check of its own.
 */
export default function Landing() {
  return <div className="landing">
    <LandingNav />
    <main className="landing-main">
      <h1 className="landing-title">Run what&rsquo;s next</h1>
      <p className="landing-tagline">Your business, your agents, one ongoing conversation.</p>
      <section className="landing-card" aria-label="Log in or create an account">
        <a className="landing-button" href="/register">Get started</a>
        <p className="landing-divider" aria-hidden="true">or</p>
        <AccountForm mode="login" embedded onSignedIn={toWorkspace} />
      </section>
    </main>
    <AboutSection />
  </div>;
}
