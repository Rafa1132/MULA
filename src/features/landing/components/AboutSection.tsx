// What Mula is, below the sign-in card on the landing page. Drawn from MULA-summary.md; each
// product carries its current status.
const PRODUCTS = [
  { name: "Mula Workspace", status: "In development", text: "One place to talk with Mula's Operator, organise projects, follow your agents and use the tools your business runs on, on your own or with your team." },
  { name: "Mula Agents", status: "In progress", text: "Agents that take on parts of the work, such as sales, support, inventory and finance, right inside your workspace." },
  { name: "Mula Catalogue", status: "TBD", text: "Where owners find and add agents, integrations, plugins and small business apps, so the workspace grows as the business does." },
];

export default function AboutSection() {
  return <section id="about" className="about" aria-labelledby="about-title">
    <p className="about-eyebrow">About us</p>
    <h2 id="about-title" className="about-title">Software that small businesses can actually use.</h2>
    <p className="about-lede">
      Mula is a business workspace for solo founders and small businesses, including people without
      a technical team. It brings your work, your tools and your AI agents together in one place.
    </p>

    <div className="about-block">
      <h3>Why we exist</h3>
      <p>
        Small business owners juggle disconnected tools, and adding software or AI support often means
        technical setup, several services and costs that are hard to manage. Most of them have no
        technical team to do that work for them.
      </p>
    </div>

    <div className="about-block">
      <h3>What we are building</h3>
      <div className="about-products">
        {PRODUCTS.map((product) => <article className="about-product" key={product.name}>
          <p className="about-status">{product.status}</p>
          <h4>{product.name}</h4>
          <p>{product.text}</p>
        </article>)}
      </div>
    </div>

    <div className="about-block">
      <h3>What we believe</h3>
      <p>
        Every business deserves software that is approachable to use and easy to extend, without
        needing a technical team. Mula should grow with the business, not the other way around.
      </p>
    </div>
  </section>;
}
