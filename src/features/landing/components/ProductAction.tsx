"use client";

import { useViewer } from "../services/account";

/**
 * The product page's main button. Visitors are asked to log in first; someone signed in is sent to
 * their workspace. Adding straight from the public Catalogue is not built yet, so the button says
 * where to go rather than pretending to add anything.
 */
export default function ProductAction({ comingSoon }: { comingSoon: boolean }) {
  const viewer = useViewer();
  if (comingSoon) {
    return <button type="button" className="product-action" disabled>Coming soon</button>;
  }
  if (viewer.state === "checking") return <div className="product-action-placeholder" aria-hidden="true" />;
  if (viewer.state === "signed-out") {
    return <div className="product-action-group">
      <a className="product-action" href="/login">Log in to add</a>
      <a className="product-action-secondary" href="/register">New to Mula? Create an account</a>
    </div>;
  }
  return <div className="product-action-group">
    <a className="product-action" href="/workspace">Open your workspace</a>
    <p className="product-action-note">Adding from the Catalogue is coming soon.</p>
  </div>;
}
