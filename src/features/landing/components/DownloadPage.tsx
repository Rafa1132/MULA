"use client";

import { useEffect, useState } from "react";
import type { Viewer } from "../services/account";
import LandingNav from "./LandingNav";
import "../landing.css";

type Platform = "macOS" | "Windows" | "Linux" | "iOS" | "Android";

// One way to get the app on a platform. `href` stays null until the build or store listing exists;
// such an entry is shown in place but is not a link yet.
type Option = { label: string; kind: "store" | "file"; href: string | null };

// Draft: no builds or store listings exist yet, so every href is null.
const PLATFORMS: { name: Platform; options: Option[] }[] = [
  { name: "iOS", options: [{ label: "App Store", kind: "store", href: null }] },
  { name: "Android", options: [{ label: "Google Play", kind: "store", href: null }, { label: "APK", kind: "file", href: null }] },
  { name: "Windows", options: [{ label: "Installer (.exe)", kind: "file", href: null }] },
  { name: "macOS", options: [{ label: "Universal (.dmg)", kind: "file", href: null }] },
  { name: "Linux", options: [{ label: "AppImage", kind: "file", href: null }, { label: "Deb", kind: "file", href: null }] },
];

// Best guess at the visitor's platform from the user agent. iPadOS reports itself as a Mac, so a
// Mac with a touch screen counts as iOS. Returns null when nothing matches.
function detectPlatform(userAgent: string, touchPoints: number): Platform | null {
  if (/iPhone|iPad|iPod/.test(userAgent)) return "iOS";
  if (/Android/.test(userAgent)) return "Android";
  if (/Macintosh|Mac OS X/.test(userAgent)) {
    if (touchPoints > 1) return "iOS";
    return "macOS";
  }
  if (/Windows/.test(userAgent)) return "Windows";
  if (/Linux|X11/.test(userAgent)) return "Linux";
  return null;
}

/**
 * The download page, laid out like a product download page: the app icon and name, one button for
 * the visitor's own platform, then every platform and the ways to get Mula on it. A draft for now.
 */
export default function DownloadPage({ viewer }: { viewer?: Viewer }) {
  // Detected after the first render: the server cannot know the visitor's platform.
  const [platform, setPlatform] = useState<Platform | null>(null);
  useEffect(() => {
    setPlatform(detectPlatform(navigator.userAgent, navigator.maxTouchPoints));
  }, []);

  let primaryLabel = "Download Mula";
  if (platform) primaryLabel = `Download for ${platform}`;

  return <div className="landing">
    <LandingNav current="download" viewer={viewer} />
    <main className="download-main">
      <div className="download-icon" aria-hidden="true"><span /></div>
      <h1 className="download-name">Mula</h1>
      {/* Until the builds exist the button leads to the list below. */}
      <a className="download-primary" href="#apps">{primaryLabel}</a>
      <p className="download-note">Draft: the apps are not out yet.</p>

      <section id="apps" className="download-card" aria-labelledby="apps-title">
        <h2 id="apps-title">App</h2>
        <dl className="download-list">
          {PLATFORMS.map((entry) => <div className="download-row" key={entry.name}>
            <dt>{entry.name}</dt>
            <dd>{entry.options.map((option) => <DownloadOption key={option.label} option={option} />)}</dd>
          </div>)}
        </dl>
      </section>
    </main>
  </div>;
}

function DownloadOption({ option }: { option: Option }) {
  let icon = <DownloadIcon />;
  if (option.kind === "store") icon = <StoreIcon />;
  if (option.href) {
    return <a className="download-option" href={option.href}>{icon}{option.label}</a>;
  }
  return <span className="download-option download-option-pending">{icon}{option.label}</span>;
}

function DownloadIcon() {
  return <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="10" cy="10" r="8" />
    <path d="M10 6v7M7 10.5l3 3 3-3" />
  </svg>;
}

function StoreIcon() {
  return <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 7h12l-1 10H5L4 7Z" />
    <path d="M7.5 7V5.5a2.5 2.5 0 0 1 5 0V7" />
  </svg>;
}
