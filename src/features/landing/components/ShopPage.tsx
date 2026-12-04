"use client";

import { useState } from "react";
import { CatalogueImage, filterEntries, formatPrice, publisherFor, resultCount } from "@/features/catalogue";
import type { CatalogueEntry } from "@/features/catalogue";
import { SHOP_ENTRIES } from "../services/shop";
import "../landing.css";

/**
 * The public Catalogue, browsable like a shop without signing in. It is its own page, opened in a
 * new tab from the top bar, so it has no top bar of its own: a search field and a grid of
 * product cards that open each entry's page. Agents only for now, without the built-in Operator
 * (services/shop.ts). They are sample entries from features/catalogue/data.ts (mock data), so the
 * page says they are previews.
 */
export default function ShopPage() {
  const [query, setQuery] = useState("");
  const matches = filterEntries(SHOP_ENTRIES, query);

  return <div className="landing">
    <main className="shop">
      <header className="shop-header">
        <h1 className="shop-title">Mula Catalogue</h1>
        <p className="shop-lede">Agents to add to your workspace.</p>
        <p className="shop-preview-note">Preview: these are sample listings while the Catalogue is built.</p>
      </header>

      <div className="shop-controls">
        <label className="shop-search">
          <span className="sr-only">Search the catalogue</span>
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search agents" />
        </label>
      </div>
      <p className="shop-count" aria-live="polite">{resultCount(matches.length)}</p>

      {matches.length === 0 && <p className="shop-empty">Nothing matches that search. Try a shorter word, such as &ldquo;sales&rdquo; or &ldquo;promo&rdquo;.</p>}
      <ul className="shop-grid">
        {matches.map((entry) => <li key={entry.id}><ProductCard entry={entry} /></li>)}
      </ul>
    </main>
  </div>;
}

// One product: the artwork, then the publisher, name, a short description and the price. The whole
// card is one link to the product's page.
function ProductCard({ entry }: { entry: CatalogueEntry }) {
  return <a className="product-card" href={`/mula-catalogue/${encodeURIComponent(entry.id)}`}>
    <div className="product-art">
      <CatalogueImage src={entry.image} alt={entry.imageAlt} name={entry.name} type="app" />
      {entry.status === "coming_soon" && <span className="product-badge">Coming soon</span>}
    </div>
    <div className="product-body">
      <p className="product-meta">Agent · by {publisherFor(entry).name}</p>
      <h2 className="product-name">{entry.name}</h2>
      <p className="product-description">{entry.description}</p>
      <p className="product-price">{formatPrice(entry.price)}</p>
    </div>
  </a>;
}
