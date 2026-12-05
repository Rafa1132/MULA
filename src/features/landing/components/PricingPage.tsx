import type { Viewer } from "../services/account";
import LandingNav from "./LandingNav";
import "../landing.css";

type Tier = { name: string; price: string; period: string; summary: string; features: string[]; cta: string; href: string; featured: boolean };

// Placeholder: the prices are decided (Personal free, Team 50k per person per month) except
// Enterprise's. The tier names, Enterprise's price and the features are stand-ins until the plans
// are settled.
const TIERS: Tier[] = [
  {
    name: "Personal", price: "Free", period: "", summary: "For one owner running their own workspace.",
    features: ["Your own workspace", "Project chats", "Board and memory"],
    cta: "Get started", href: "/register", featured: false,
  },
  {
    name: "Team", price: "50k", period: "per person / month", summary: "For a business working together in Mula.",
    features: ["Everything in Personal", "Teammates with editor and member roles", "Live shared chats", "Each teammate's own Claude via Mula Connect"],
    cta: "Get started", href: "/register", featured: true,
  },
  {
    name: "Enterprise", price: "Custom", period: "", summary: "For larger organisations with their own needs.",
    features: ["Everything in Team", "Placeholder: details to come"],
    cta: "Contact us", href: "/register", featured: false,
  },
];

/**
 * The pricing page: the same top bar as the other public pages, a heading, and one card per tier.
 * A placeholder until the plans are settled.
 */
export default function PricingPage({ viewer }: { viewer?: Viewer }) {
  return <div className="landing">
    <LandingNav current="pricing" viewer={viewer} />
    <main className="pricing-main">
      <h1 className="pricing-title">Pricing</h1>
      <p className="pricing-lede">Placeholder: plans and prices are not final.</p>
      <div className="pricing-grid">
        {TIERS.map((tier) => <PricingCard key={tier.name} tier={tier} />)}
      </div>
    </main>
  </div>;
}

function PricingCard({ tier }: { tier: Tier }) {
  let className = "pricing-card";
  if (tier.featured) className = "pricing-card pricing-card-featured";
  return <section className={className} aria-labelledby={`tier-${tier.name}`}>
    <h2 id={`tier-${tier.name}`}>{tier.name}</h2>
    <p className="pricing-summary">{tier.summary}</p>
    <p className="pricing-price">
      <span className="pricing-amount">{tier.price}</span>
      {tier.period && <span className="pricing-period">{tier.period}</span>}
    </p>
    <a className="pricing-cta" href={tier.href}>{tier.cta}</a>
    <ul className="pricing-features">
      {tier.features.map((feature) => <li key={feature}>{feature}</li>)}
    </ul>
  </section>;
}
