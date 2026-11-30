import "../landing.css";

/**
 * The public front page, kept bare for the demo: "MULA Demo" in the middle of a black page and the
 * three ways in. It needs no JavaScript and no sign-in check: /workspace asks for a sign-in itself.
 */
export default function Landing() {
  return <main className="landing">
    <h1 className="landing-title">MULA Demo</h1>
    <nav className="landing-actions" aria-label="Get into Mula">
      <a className="landing-link" href="/login">Log in</a>
      <a className="landing-link landing-link-primary" href="/register">Get started</a>
      <a className="landing-link" href="/workspace">Go to Mula Workspace</a>
    </nav>
  </main>;
}
