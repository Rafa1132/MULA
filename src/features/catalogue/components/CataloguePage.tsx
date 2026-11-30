"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AccountForm } from "@/features/auth";
import { Icon, Sidebar, ProjectSwitcher } from "@/common/components";
import { AGENT_TEMPLATES } from "../data.ts";
import type { CatalogueEntry, CatalogueStatus, CatalogueType } from "../data.ts";
import { includesHint, searchCatalogue } from "../services/plugins.ts";
import { resultCount } from "../services/search.ts";
import CatalogueCard from "./CatalogueCard";
import SearchField from "./SearchField";
import "../catalogue.css";
import { useProjectId } from "@/common/hooks/useProjectId";
import { projectPath } from "@/common/services/project";

// Agent templates only, for now (data.ts). Apps come back as a second section when there are some.
const SECTIONS: { type: CatalogueType; title: string }[] = [{ type: "agent", title: "Agents" }];

function initialStatuses() {
  const statuses: Record<string, CatalogueStatus> = {};
  for (const entry of AGENT_TEMPLATES) statuses[entry.id] = entry.status;
  return statuses;
}

/** An entry as the page shows it, with this visit's Add applied. */
function withCurrentStatus(entry: CatalogueEntry, agentStatuses: Record<string, CatalogueStatus>): CatalogueEntry {
  return { ...entry, status: agentStatuses[entry.id] };
}

export default function CataloguePage() {
  const projectId = useProjectId();
  const [account, setAccount] = useState<{ username: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [notice, setNotice] = useState("");
  // Prototype only: adding an agent changes its card for this visit and is not saved.
  const [statuses, setStatuses] = useState(initialStatuses);
  const searchField = useRef<HTMLInputElement>(null);

  // Only the account check reaches the backend, as on every signed-in page.
  // The catalogue itself is the mock data in data.ts.
  async function load() {
    setError("");
    const response = await fetch("/api/auth/me", { cache: "no-store" });
    if (response.status === 401) { setAccount(null); return; }
    if (!response.ok) throw new Error("Could not load your account. Please retry.");
    setAccount(await response.json());
  }

  useEffect(() => {
    load().catch((failure: Error) => setError(failure.message)).finally(() => setLoading(false));
  }, []);

  async function signOut() {
    setError("");
    setBusy(true);
    try {
      const response = await fetch("/api/auth/logout", { method: "POST" });
      if (!response.ok) throw new Error("Could not sign out.");
      window.location.assign("/login");
    } catch (failure) { if (failure instanceof Error) setError(failure.message); }
    finally { setBusy(false); }
  }

  const entries = useMemo(() => AGENT_TEMPLATES.map((entry) => withCurrentStatus(entry, statuses)), [statuses]);
  // Plugins never get cards; a plugin that matches brings in its parent instead.
  const matches = searchCatalogue(entries, query);

  function add(entry: CatalogueEntry) {
    setStatuses({ ...statuses, [entry.id]: "added" });
    setNotice(`${entry.name} added for this visit. This prototype does not save agents yet.`);
  }

  function openWithoutPage(entry: CatalogueEntry) {
    setNotice(`${entry.name} is a placeholder, so it has no page yet.`);
  }

  function clearSearch() {
    setQuery("");
    searchField.current?.focus();
  }

  if (loading) return <main className="account-screen"><p role="status"><span className="shimmer">Opening the catalogue…</span></p></main>;
  if (!account && error) return <main className="account-screen"><div><p role="alert">{error}</p><button onClick={() => window.location.reload()}>Retry</button></div></main>;
  if (!account) return <AccountForm onSignedIn={load} />;

  let results;
  if (entries.length === 0) {
    results = (
      <section className="catalogue-section" aria-labelledby="catalogue-section-agent">
        <h2 id="catalogue-section-agent">Agents</h2>
        <div className="catalogue-empty">
          <p>No agent templates yet. They&apos;ll show up here once there are some.</p>
        </div>
      </section>
    );
  } else if (matches.length === 0) {
    results = (
      <div className="catalogue-empty">
        <h2>Nothing matches “{query.trim()}”</h2>
        <p>Try a shorter word, or search for a type of work such as “stock” or “forecast”.</p>
        <button type="button" className="catalogue-action" onClick={clearSearch}>Clear search</button>
      </div>
    );
  } else {
    // Agents are portraits and apps are landscape tiles, so each type gets its own
    // grid and rows stay even. A type with no matches is left out.
    results = SECTIONS.map((section) => {
      const sectionMatches = matches.filter((match) => match.entry.type === section.type);
      if (sectionMatches.length === 0) return null;
      const headingId = `catalogue-section-${section.type}`;
      return (
        <section key={section.type} className="catalogue-section" aria-labelledby={headingId}>
          <h2 id={headingId}>{section.title}</h2>
          <ul className={`catalogue-grid catalogue-grid-${section.type}`}>
            {sectionMatches.map((match) => <CatalogueCard key={match.entry.id} entry={match.entry} hint={includesHint(match.matchedPlugins)} onAdd={add} onOpenWithoutPage={openWithoutPage} />)}
          </ul>
        </section>
      );
    });
  }

  return <div className="catalogue-shell">
    <Sidebar active="catalogue" username={account.username} onSignOut={signOut} busy={busy} />
    <main className="catalogue-main">
      <header className="topbar"><ProjectSwitcher section="/catalogue" /><div className="topbar-actions"><a className="mobile-team-link" href={projectPath(projectId)}>Chat</a><a className="mobile-team-link" href={projectPath(projectId, "/workspaces")}>Agents</a><button className="mobile-signout icon-button" aria-label="Sign out" onClick={signOut} disabled={busy}><Icon name="exit" /></button></div></header>
      <div className="catalogue-heading">
        <div className="eyebrow">CATALOGUE</div>
        <h1>Agent templates for your business.</h1>
        <p>Start a new agent from a ready-made template.</p>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {entries.length > 0 && <SearchField id="catalogue-search" label="Search the catalogue" placeholder="Name, task or tag, such as “stock”"
        query={query} onQueryChange={setQuery} resultText={resultCount(matches.length)} inputRef={searchField} />}
      {notice && <p className="catalogue-notice" role="status">{notice}</p>}
      {results}
    </main>
  </div>;
}
