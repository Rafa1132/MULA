import { MulaLogo } from "@/common/components";

type Section = "download" | "pricing" | "catalogue";

// The public pages' top bar: the logo, then the section links beside it. The current page's link
// is highlighted.
export default function LandingNav({ current }: { current?: Section }) {
  return <header className="landing-nav">
    <a href="/" className="landing-home" aria-label="Mula home"><MulaLogo /></a>
    <nav className="landing-nav-links" aria-label="Mula">
      <NavLink href="/download" label="Download" current={current === "download"} />
      <NavLink href="/mula-catalogue" label="Catalogue" current={current === "catalogue"} />
      <NavLink href="/pricing" label="Pricing" current={current === "pricing"} />
    </nav>
  </header>;
}

function NavLink({ href, label, current }: { href: string; label: string; current: boolean }) {
  if (current) {
    return <a href={href} className="landing-nav-current" aria-current="page">{label}</a>;
  }
  return <a href={href}>{label}</a>;
}
