import { Carousel, formatPrice, publisherFor } from "@/features/catalogue";
import type { CatalogueEntry } from "@/features/catalogue";
import type { Viewer } from "../services/account";
import ProductAction from "./ProductAction";
import "@/features/catalogue/detail.css";
import "../landing.css";

/**
 * One Catalogue agent's public page, like a shop's product page: previews on the left; the name,
 * publisher, price, the button to get it and the description on the right. Readable without
 * signing in. Like the shop, it has no top bar; the back link returns to the shop.
 */
export default function ProductPage({ entry, viewer }: { entry: CatalogueEntry; viewer?: Viewer }) {
  const publisher = publisherFor(entry);
  return <div className="landing">
    <main className="product-page">
      <a className="product-back" href="/mula-catalogue">&larr; All of the Catalogue</a>
      <div className="product-layout">
        <Carousel name={entry.name} type={entry.type} screenshots={entry.screenshots} />
        <div className="product-info">
          <p className="product-meta">Agent · by {publisher.name}{publisher.verified && <span className="product-verified"> · Official</span>}</p>
          <h1 className="product-title">{entry.name}</h1>
          <p className="product-summary">{entry.description}</p>
          <p className="product-page-price">{formatPrice(entry.price)}</p>
          <ProductAction comingSoon={entry.status === "coming_soon"} agentTemplate={entry.agentTemplate}
            pagePath={`/mula-catalogue/${encodeURIComponent(entry.id)}`} viewer={viewer} />
          <p className="product-long">{entry.longDescription}</p>
          {entry.placeholder && <p className="shop-preview-note">Preview: a sample listing while the Catalogue is built.</p>}
        </div>
      </div>
    </main>
  </div>;
}
