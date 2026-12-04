import LandingNav from "./LandingNav";
import "../landing.css";

// What the Catalogue will hold. It has no entries yet (AGENT_TEMPLATES in features/catalogue is
// empty), so this page describes it instead of listing anything.
const KINDS = [
  { name: "Agents", text: "Ready-made agents that take on a part of the work, from answering customers to watching stock." },
  { name: "Integrations", text: "Connections to the tools and marketplaces your business already runs on." },
  { name: "Apps and plugins", text: "Small business apps, and plugins that add to them, installed straight into your workspace." },
];

/**
 * The public Catalogue page, reached from the top bar. The Catalogue itself lives inside each
 * project (/projects/<id>/catalogue) and needs a sign-in; this page tells visitors what it is.
 */
export default function CatalogueInfoPage() {
  return <div className="landing">
    <LandingNav current="catalogue" />
    <main className="download-main">
      <p className="catalogue-status">TBD</p>
      <h1 className="download-name catalogue-title">Mula Catalogue</h1>
      <p className="catalogue-lede">Find and add what your business needs, and let your workspace grow as the business does.</p>
      <a className="download-primary" href="/register">Get started</a>

      <section className="download-card" aria-labelledby="catalogue-kinds-title">
        <h2 id="catalogue-kinds-title">What you will find</h2>
        <dl className="download-list">
          {KINDS.map((kind) => <div className="download-row" key={kind.name}>
            <dt>{kind.name}</dt>
            <dd className="catalogue-kind-text">{kind.text}</dd>
          </div>)}
        </dl>
      </section>
    </main>
  </div>;
}
