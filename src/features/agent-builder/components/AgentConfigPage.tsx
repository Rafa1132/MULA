"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { accountHref } from "@/features/landing/services/return-path";
import { displayName } from "@/features/workspaces/services/workspaces";
import {
  BuilderError, NotFound, checkAgent, createAgent, downloadHref, fetchAgent, removeAgent, saveStages, updateAgent, updateIdentity,
} from "../services/api";
import type { AgentDetail, AgentFile, Check, Finding, SavedAgent } from "../services/api";
import {
  DRAFT_KEY, agentName, basicsProblems, draftProblems, emptyDraft, fromSpec, fromStages, identityProblems, missingParts,
  plannedPaths, restoreDraft, sharedProblems, showsOverview, slugify, stagePlan, toSpec, wiringProblems,
} from "../services/draft";
import type { AgentDraft, Identity, StageDraft } from "../services/draft";
import { EXPLORER_WIDTH, EXPLORER_WIDTH_KEY, restoreExplorerWidth } from "../services/layout";
import { SECTORS, sectorFromHash } from "../services/sectors";
import type { Sector } from "../services/sectors";
import { NEW_AGENT_HREF, agentHref } from "../services/links";
import { agentState, savedLine, stageChips, titleFromFolder } from "../services/overview";
import type { StageChip } from "../services/overview";
import AgentHeader from "./AgentHeader";
import Explorer from "./Explorer";
import ConfigNav, { panelId, tabId } from "./ConfigNav";
import ExplorerResizer from "./ExplorerResizer";
import FileList from "./FileList";
import FileView from "./FileView";
import NewAgentWizard from "./NewAgentWizard";
import StageBoard from "./StageBoard";
import "../agent-builder.css";

type Load = "loading" | "ready" | "signed-out" | "missing" | "error";

// What can be changed. new: a blank agent, saved for the first time. agent: a builder-shaped agent, every
// field and stage, saved together. stages: any other agent whose stage contracts read back exactly (a
// Catalogue agent): its identity and each stage in place, other files kept. files: only its identity here;
// stages are edited as files.
type Mode = "new" | "agent" | "stages" | "files";

const EXPLORER_KEY = "mula.agent-explorer";
const CONFIGURATION = "";

/**
 * An agent's configuration page. "Create new" opens it blank (/agents/new); an agent's card opens it saved
 * (/agents/<name>). On the left, the agent's folder as an explorer that hides with ⌘B; on the right, the
 * configuration (its identity and the ICM layers, with the stages as cards edited in place) and a tab for
 * each open file. Every save is checked by Mula first and becomes the agent's next version.
 */
export default function AgentConfigPage({ name }: { name: string | null }) {
  const [load, setLoad] = useState<Load>("loading");
  const [loadError, setLoadError] = useState("");
  const [detail, setDetail] = useState<AgentDetail | null>(null);
  const [mode, setMode] = useState<Mode>("new");
  // The saved state (null for a new agent) and the one being edited.
  const [saved, setSaved] = useState<AgentDraft | null>(null);
  const [draft, setDraft] = useState<AgentDraft>(emptyDraft);
  const [savedIdentity, setSavedIdentity] = useState<Identity>({ title: "", name: "", description: "" });
  const [identity, setIdentity] = useState<Identity>({ title: "", name: "", description: "" });
  const [preview, setPreview] = useState<Check | null>(null);
  const [tabs, setTabs] = useState<string[]>([]);
  const [activeTab, setActiveTab] = useState(CONFIGURATION);
  // The configuration sector shown (Agent, Stages, Shared files, Deployment), kept in the URL's hash.
  const [sector, setSector] = useState<Sector>("agent");
  const [explorerOpen, setExplorerOpen] = useState(true);
  const [explorerWidth, setExplorerWidth] = useState<number>(EXPLORER_WIDTH.initial);
  const [busy, setBusy] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [saveFindings, setSaveFindings] = useState<Finding[]>([]);
  const [notice, setNotice] = useState("");
  // A stage the header opened: the Stages tab shows its board with that stage's details open. The key
  // remounts the board, so opening another stage from the header works the same way each time.
  const [openStage, setOpenStage] = useState({ id: "", key: 0 });
  const checkRun = useRef(0);

  async function refresh(agent: string) {
    try {
      const loaded = await fetchAgent(agent);
      const named = { title: loaded.spec?.title ?? displayName(agent), name: agent, description: loaded.description };
      setDetail(loaded);
      setSavedIdentity(named);
      setIdentity(named);
      let editable: AgentDraft | null = null;
      let next: Mode = "files";
      if (loaded.spec) editable = fromSpec(loaded.spec);
      if (editable) next = "agent";
      const cards = loaded.stages.map((item) => item.stage);
      // Stage by stage for any other agent with stages: cards where a stage reads back, files where not.
      if (!editable && cards.length > 0) {
        editable = fromStages(loaded.stages, sharedTexts(loaded), loaded.other_files ?? []);
        if (editable) next = "stages";
      }
      setMode(next);
      setSaved(editable);
      if (editable) setDraft(editable);
      setLoad("ready");
    } catch (failure) {
      if (failure instanceof NotFound) setLoad("missing");
      else if (failure instanceof BuilderError && failure.message.includes("Log in")) setLoad("signed-out");
      else {
        let message = "The agent couldn't be loaded.";
        if (failure instanceof Error) message = failure.message;
        setLoadError(message);
        setLoad("error");
      }
    }
  }

  useEffect(() => {
    if (window.localStorage.getItem(EXPLORER_KEY) === "hidden") setExplorerOpen(false);
    setExplorerWidth(restoreExplorerWidth(window.localStorage.getItem(EXPLORER_WIDTH_KEY), window.innerWidth));
    setSector(sectorFromHash(window.location.hash));
    if (name) {
      void refresh(name);
      return;
    }
    // A new agent: signed in, and picking up a draft left in this browser.
    fetch("/api/auth/me", { cache: "no-store" }).then((response) => {
      if (response.status === 401) setLoad("signed-out");
      else if (response.ok) setLoad("ready");
      else {
        setLoadError("Mula couldn't be reached. Check that the server is running, then reload.");
        setLoad("error");
      }
    }).catch(() => {
      setLoadError("Mula couldn't be reached. Check that the server is running, then reload.");
      setLoad("error");
    });
    const restored = restoreDraft(window.localStorage.getItem(DRAFT_KEY));
    if (restored) setDraft(restored);
  }, [name]);

  useEffect(() => {
    // ⌘B / Ctrl+B shows and hides the explorer, as in a code editor.
    function key(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "b") {
        event.preventDefault();
        setExplorer((open) => !open);
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  useEffect(() => {
    // A new agent is kept in this browser while it is written, so closing the tab loses nothing.
    if (mode === "new" && load === "ready") window.localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  }, [draft, mode, load]);

  const wiring = useMemo(() => wiringProblems(draft), [draft]);
  const isDraft = detail?.status === "draft";
  const blocking = useMemo(() => {
    // A Draft can be saved a piece at a time, so only what can never be saved stops it; the parts still
    // missing show as flags until it's Ready.
    if (mode === "agent" && isDraft) return [...draftProblems(draft), ...wiring.map((problem) => problem.message)];
    if (mode === "new" || mode === "agent") return [...basicsProblems(draft), ...wiring.map((problem) => problem.message)];
    if (mode === "stages") return [...identityProblems(identity), ...wiring.map((problem) => problem.message)];
    return identityProblems(identity);
  }, [mode, draft, identity, wiring, isDraft]);

  const stagesChanged = useMemo(() => {
    if (!saved) return false;
    return JSON.stringify(toSpec(draft)) !== JSON.stringify(toSpec(saved));
  }, [draft, saved]);
  const identityChanged = JSON.stringify(identity) !== JSON.stringify(savedIdentity);
  let dirty = stagesChanged || identityChanged;
  if (mode === "new") dirty = true;
  if (mode === "agent") dirty = stagesChanged;

  useEffect(() => {
    // Leaving a saved agent with unsaved changes asks first, the way an editor does.
    if (!dirty || mode === "new") return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, mode]);

  useEffect(() => {
    // While a builder agent is new or changed, preview the files Mula would write, once typing pauses.
    const previewable = (mode === "new" || (mode === "agent" && stagesChanged)) && blocking.length === 0;
    const run = checkRun.current + 1;
    checkRun.current = run;
    if (!previewable) {
      setPreview(null);
      return;
    }
    const timer = window.setTimeout(() => {
      checkAgent(toSpec(draft)).then((result) => {
        if (checkRun.current === run) setPreview(result);
      }).catch(() => {
        // The explorer keeps showing the planned files; Save reports the real problem.
        if (checkRun.current === run) setPreview(null);
      });
    }, 600);
    return () => window.clearTimeout(timer);
  }, [draft, mode, stagesChanged, blocking.length]);

  function setExplorer(update: (open: boolean) => boolean) {
    setExplorerOpen((open) => {
      const next = update(open);
      if (next) window.localStorage.removeItem(EXPLORER_KEY);
      else window.localStorage.setItem(EXPLORER_KEY, "hidden");
      return next;
    });
  }

  function showSector(next: Sector) {
    setSector(next);
    setActiveTab(CONFIGURATION);
    // replaceState, so moving between sectors doesn't fill the back button's history.
    window.history.replaceState(null, "", `#${next}`);
  }

  /** From the header's stage row: the Stages tab, with that stage open (-1 for none). */
  function openStages(index: number) {
    showSector("stages");
    if (index < 0) return;
    if (mode === "files") {
      const folder = detail?.stages[index]?.folder;
      if (folder) openFile(`stages/${folder}/CONTEXT.md`);
      return;
    }
    const stage = draft.stages[index];
    if (stage) setOpenStage((current) => ({ id: stage.id, key: current.key + 1 }));
  }

  function openFile(path: string) {
    setTabs((current) => {
      if (current.includes(path)) return current;
      return [...current, path];
    });
    setActiveTab(path);
  }

  function closeTab(path: string) {
    const index = tabs.indexOf(path);
    const remaining = tabs.filter((tab) => tab !== path);
    setTabs(remaining);
    if (activeTab === path) setActiveTab(remaining[Math.max(0, index - 1)] ?? CONFIGURATION);
  }

  function changeIdentity(update: Partial<Identity>) {
    if (mode === "new" || mode === "agent") setDraft((current) => ({ ...current, ...update }));
    else setIdentity((current) => ({ ...current, ...update }));
  }

  async function remove() {
    if (!name) return;
    // Removing is permanent, so ask first. Projects that already use this agent keep their copy.
    if (!window.confirm(`Remove ${displayName(name)} from your agents? Projects that already use it keep their copy.`)) return;
    setBusy(true);
    setSaveError("");
    setSaveFindings([]);
    try {
      await removeAgent(name);
      // Back to Your agents, where the card is gone.
      window.location.assign("/workspace#agents");
    } catch (failure) {
      let message = "The agent couldn't be removed. Please try again.";
      if (failure instanceof Error) message = failure.message;
      setSaveError(message);
      setBusy(false);
    }
  }

  async function save() {
    setAttempted(true);
    if (blocking.length > 0) {
      // Open the first sector with something to fix; the list above the sectors says what.
      const flags = sectorFlags(true, identityFields(mode, draft, identity), draft, wiring, mode, []);
      const flagged = SECTORS.find((item) => (flags[item.id] ?? 0) > 0);
      if (flagged) showSector(flagged.id);
      else setActiveTab(CONFIGURATION);
      return;
    }
    setBusy(true);
    setSaveError("");
    setSaveFindings([]);
    try {
      const result = await saveChanges();
      if (mode === "new") window.localStorage.removeItem(DRAFT_KEY);
      if (result.name !== name) {
        window.location.assign(agentHref(result.name));
        return;
      }
      await refresh(result.name);
      setAttempted(false);
      setNotice(`Saved as version ${result.version}.`);
    } catch (failure) {
      let message = "The changes couldn't be saved. Please try again.";
      if (failure instanceof Error) message = failure.message;
      if (failure instanceof BuilderError) setSaveFindings(failure.findings.filter((finding) => finding.level === "error"));
      setSaveError(message);
      setActiveTab(CONFIGURATION);
    } finally {
      setBusy(false);
    }
  }

  /** Creates the agent, or saves what changed: everything at once, or each changed stage then its identity. */
  async function saveChanges(): Promise<SavedAgent> {
    if (mode === "new") return createAgent(toSpec(draft));
    const current = name ?? "";
    if (mode === "agent") return updateAgent(current, toSpec({ ...draft, name: agentName(draft) }));
    let result: SavedAgent = { name: current, version: detail?.version ?? 0, description: "" };
    if (mode === "stages" && saved) {
      // One save for every stage and shared file change (order, new, deleted, edited), so it's one new version.
      const after = stagePlan(draft);
      const shared = toSpec(draft).shared;
      const sharedChanged = JSON.stringify(shared) !== JSON.stringify(toSpec(saved).shared);
      const stagesMoved = JSON.stringify(after) !== JSON.stringify(stagePlan(saved));
      if (sharedChanged) result = await saveStages(current, after, shared);
      else if (stagesMoved) result = await saveStages(current, after);
    }
    if (identityChanged) {
      result = await updateIdentity(current, { ...identity, name: identity.name.trim() || slugify(identity.title) });
    }
    return result;
  }

  function discard() {
    if (mode === "new") {
      if (!window.confirm("Discard this agent? What you've written here will be cleared.")) return;
      window.localStorage.removeItem(DRAFT_KEY);
      setDraft(emptyDraft());
    } else {
      if (saved) setDraft(saved);
      setIdentity(savedIdentity);
    }
    setAttempted(false);
    setSaveError("");
    setSaveFindings([]);
  }

  if (load === "loading") return <Frame><p className="agent-message" role="status">Loading…</p></Frame>;
  if (load === "error") return <Frame><p className="agent-message" role="alert">{loadError}</p></Frame>;
  if (load === "missing") return <Frame><p className="agent-message">That agent isn&apos;t in your agents.</p></Frame>;
  if (load === "signed-out") {
    const back = name ? agentHref(name) : NEW_AGENT_HREF;
    return <Frame><div className="agent-message">
      <p>Log in to configure agents. They&apos;re saved to your account, ready for any of your projects.</p>
      <div className="builder-actions">
        <a className="account-submit" href={accountHref("login", back)}>Log in</a>
        <a className="account-toggle" href={accountHref("register", back)}>Create an account</a>
      </div>
    </div></Frame>;
  }

  if (mode === "new") {
    // A new agent is made on its own centered page, one step per screen; the agent's page opens once it's
    // saved, with the full structure for editing.
    return <Frame status="Not saved yet">
      <NewAgentWizard draft={draft} onDraft={setDraft}
        onCreated={(created) => {
          window.localStorage.removeItem(DRAFT_KEY);
          window.location.assign(agentHref(created));
        }}
        onCancel={() => window.location.assign("/workspace#agents")} />
    </Frame>;
  }

  const fields: Identity = identityFields(mode, draft, identity);
  const title = fields.title || "Untitled agent";
  const folderName = fields.name.trim() || slugify(fields.title);
  const files = explorerFiles(mode, draft, detail, preview, stagesChanged);
  const activeFile = files.find((file) => file.path === activeTab);
  const issues = issuesShown(mode, detail, preview, stagesChanged);
  let lockedReason = "";
  if (dirty) lockedReason = "Save or discard your configuration changes before editing a file.";
  const state = agentState(detail?.status, (detail?.issues ?? []).some((issue) => issue.level === "error"));
  let savedOn = "";
  if (detail) savedOn = new Date(detail.updated_at).toLocaleDateString();
  let downloadTitle = "Download the agent's folder as a .zip";
  if (dirty) downloadTitle = "Downloads the saved version, without your unsaved changes";
  // The Stages tab is wide for its cards; the other tabs read best in a narrower column.
  let columnClass = "agent-column";
  if (sector === "stages") columnClass = "agent-column agent-column-wide";

  return <Frame explorerToggle={() => setExplorer((open) => !open)} explorerOpen={explorerOpen}
    status={dirtyText(dirty)}
    actions={<>
      {name && <a className="account-toggle" href={downloadHref(name)} download title={downloadTitle}>Download</a>}
      {name && <button type="button" className="account-toggle" onClick={() => void remove()} disabled={busy}>Remove</button>}
      {dirty && <button type="button" className="account-toggle" onClick={discard} disabled={busy}>Discard</button>}
      <button type="button" className="account-submit" onClick={() => void save()} disabled={busy || !dirty}>Save changes</button>
    </>}>
    {explorerOpen && <aside className="agent-explorer" style={{ width: explorerWidth }}>
      <Explorer name={folderName} files={files} active={activeTab} onOpen={openFile} onHide={() => setExplorer(() => false)} />
    </aside>}
    {explorerOpen && <ExplorerResizer width={explorerWidth} onWidth={setExplorerWidth}
      onDone={(width) => window.localStorage.setItem(EXPLORER_WIDTH_KEY, String(width))} />}
    <main className="agent-editor">
      <div className="agent-tabs" role="tablist" aria-label="Open">
        <Tab label="Configuration" active={activeTab === CONFIGURATION} onSelect={() => setActiveTab(CONFIGURATION)} />
        {tabs.map((path) => <Tab key={path} label={path.split("/").pop() ?? path} title={path} active={activeTab === path}
          onSelect={() => setActiveTab(path)} onClose={() => closeTab(path)} />)}
      </div>
      <div className="agent-panel" role="tabpanel">
        {activeTab !== CONFIGURATION && activeFile && <FileView key={`${activeFile.path}@${detail?.version ?? 0}@${activeFile.text?.length ?? -1}`}
          agent={folderName} file={activeFile} lockedReason={lockedReason}
          onSaved={(version) => { void refresh(name ?? "").then(() => setNotice(`Saved as version ${version}.`)); }} />}
        {activeTab !== CONFIGURATION && !activeFile && <p className="muted">This file isn&apos;t part of the agent any more.</p>}
        {activeTab === CONFIGURATION && <div className={columnClass}>
        <AgentHeader agent={name ?? folderName} title={title} line={savedLine(state, savedOn)} canAdd={state === "Ready"}
          stages={headerStages(mode, draft, detail)} onOpenStages={openStages} />
        <ConfigNav active={sector} flags={sectorFlags(true, fields, draft, wiring, mode, issues)} onSelect={showSector} />
        <div className="config">
          {notice && <p className="notice" role="status">{notice}</p>}
          {saveError && <div className="notice notice-strong" role="alert">
            <p>{saveError}</p>
            {saveFindings.length > 0 && <ul>{saveFindings.map((finding, index) => <li key={index}><code>{finding.path || folderName}</code> {finding.message}</li>)}</ul>}
          </div>}
          {attempted && blocking.length > 0 && <div className="notice notice-strong" role="alert">
            <p>Before saving:</p>
            <ul>{blocking.map((problem, index) => <li key={index}>{problem}</li>)}</ul>
          </div>}

          {isDraft && <DraftNote missing={draftNote(mode, draft)} />}

          {sector === "agent" && <section className="config-section config-agent" role="tabpanel" id={panelId("agent")} aria-labelledby={tabId("agent")}>
            <div className="config-grid">
              <label className="builder-field">
                <span>Agent name</span>
                <input className="field" value={fields.title} maxLength={80} placeholder="Weekly Digest"
                  onChange={(event) => changeIdentity({ title: event.target.value })} />
              </label>
              <label className="builder-field">
                <span>Folder name</span>
                <input className="field" value={fields.name} maxLength={64} placeholder={slugify(fields.title) || "weekly-digest"}
                  onChange={(event) => changeIdentity({ name: event.target.value.toLowerCase() })} aria-describedby="config-folder-hint" />
                <small id="config-folder-hint" className="muted">{folderHint(folderName, name)}</small>
              </label>
            </div>
            <label className="builder-field">
              <span>Description <span className="muted">· what it does and when to use it</span></span>
              <textarea className="field" value={fields.description} maxLength={1024} rows={2}
                placeholder="Turns the week's notes into a short digest. Use it every Friday." onChange={(event) => changeIdentity({ description: event.target.value })} />
            </label>
            {mode === "agent" && showsOverview(saved, draft) && <label className="builder-field">
              <span>How the stages fit together <span className="pill">Layer 1</span></span>
              <textarea className="field" value={draft.overview} maxLength={1000} rows={3}
                placeholder="Optional: run the stages in order; each reads the one before it." onChange={(event) => setDraft({ ...draft, overview: event.target.value })} />
            </label>}
          </section>}

          {sector === "stages" && <section className="config-section" role="tabpanel" id={panelId("stages")} aria-labelledby={tabId("stages")}>
            <p className="muted config-intro">{stagesIntro(mode)}</p>
            {mode === "files" && <ul className="builder-list">{(detail?.stages ?? []).map((item) => <li key={item.folder}>
              <button type="button" className="text-button" onClick={() => openFile(`stages/${item.folder}/CONTEXT.md`)}>{item.folder}/CONTEXT.md</button>
            </li>)}</ul>}
            {mode !== "files" && <StageBoard key={openStage.key} initialSelected={openStage.id}
              stages={draft.stages} shared={draft.shared} others={draft.others ?? []}
              problems={wiring} onOpenFile={openFile}
              onStages={(stages: StageDraft[]) => setDraft({ ...draft, stages })} />}
          </section>}

          {sector === "shared" && <section className="config-section config-shared" role="tabpanel" id={panelId("shared")} aria-labelledby={tabId("shared")}>
            {mode !== "files" && <FileList files={draft.shared} onChange={(shared) => setDraft({ ...draft, shared })}
              folder="shared/" addLabel="+ Shared file" empty="Facts every stage can read: your voice, prices, rules. A stage reads one by adding it under Reads." />}
            {mode === "files" && <p className="muted">Open the shared/ folder in the explorer to read or edit these files.</p>}
            <p className="muted config-intro">
              Layer 4 is written while the agent runs: each stage&apos;s outputs, in a folder per run, which later stages read.
            </p>
          </section>}

          {sector === "deployment" && <section className="config-section config-check" role="tabpanel" id={panelId("deployment")} aria-labelledby={tabId("deployment")}>
            <p className="muted config-intro">Coming soon: where this agent runs and who can use it. For now, this is Mula&apos;s check of its files.</p>
            <h2 className="config-heading">Mula&apos;s check</h2>
            {issues.length === 0 && <p className="muted">{checkSummary(mode, preview)}</p>}
            {issues.length > 0 && <ul className="notice notice-quiet">{issues.map((issue, index) => <li key={index}><code>{issue.path || folderName}</code> {issue.message}</li>)}</ul>}
          </section>}
        </div>
        </div>}
      </div>
    </main>
  </Frame>;
}

type FrameProps = {
  children: React.ReactNode;
  explorerToggle?: () => void;
  explorerOpen?: boolean;
  status?: string;
  actions?: React.ReactNode;
};

/** The page around the configuration: the top bar (the way back, the Files toggle, status, Download, Save). */
function Frame({ children, explorerToggle, explorerOpen = false, status, actions }: FrameProps) {
  return <div className="agent-page">
    <header className="agent-topbar">
      <a className="agent-back" href="/workspace#agents"><span aria-hidden="true">←</span> Your agents</a>
      {explorerToggle && <button type="button" className="agent-files" onClick={explorerToggle} aria-pressed={explorerOpen}
        title="Show or hide the agent's files (⌘B)">Files</button>}
      <div className="agent-topbar-actions">
        {status && <span className="agent-status">{status}</span>}
        {actions}
      </div>
    </header>
    <div className="agent-body">{children}</div>
  </div>;
}

function Tab({ label, title, active, onSelect, onClose }: { label: string; title?: string; active: boolean; onSelect: () => void; onClose?: () => void }) {
  let className = "agent-tab";
  if (active) className = "agent-tab agent-tab-active";
  return <div className={className} title={title}>
    <button type="button" role="tab" aria-selected={active} className="agent-tab-label" onClick={onSelect}>{label}</button>
    {onClose && <button type="button" className="agent-tab-close" aria-label={`Close ${label}`} onClick={onClose}><span aria-hidden="true">×</span></button>}
  </div>;
}

function identityFields(mode: Mode, draft: AgentDraft, identity: Identity): Identity {
  if (mode === "new" || mode === "agent") return { title: draft.title, name: draft.name, description: draft.description };
  return identity;
}

/**
 * The files the explorer lists. A saved agent shows its files; a new or changed builder agent shows what
 * Mula would write (the server's preview, or just the planned paths until the agent can be previewed).
 */
function explorerFiles(mode: Mode, draft: AgentDraft, detail: AgentDetail | null, preview: Check | null, changed: boolean): AgentFile[] {
  const unsaved = mode === "new" || (mode === "agent" && changed);
  if (unsaved && preview) {
    return Object.entries(preview.files).map(([path, text]) => ({ path, bytes: text.length, text, preview: true }));
  }
  if (mode === "new") return plannedPaths(draft).map((path) => ({ path, bytes: 0, text: null, preview: true }));
  return detail?.files ?? [];
}

/** The validator's findings: for the preview while there is one, else for the saved agent. */
function issuesShown(mode: Mode, detail: AgentDetail | null, preview: Check | null, changed: boolean): Finding[] {
  if ((mode === "new" || (mode === "agent" && changed)) && preview) return preview.issues;
  if (mode === "new") return [];
  return detail?.issues ?? [];
}

/** The top bar says only what isn't saved; the header says whether the agent is Ready and when it was saved. */
function dirtyText(dirty: boolean) {
  if (dirty) return "Unsaved changes";
  return "";
}

/** The header's stage row: the stage cards' names, or for an agent without cards, names from its folders. */
function headerStages(mode: Mode, draft: AgentDraft, detail: AgentDetail | null): StageChip[] {
  if (mode === "files") return stageChips((detail?.stages ?? []).map((item) => titleFromFolder(item.folder)));
  return stageChips(draft.stages.map((stage) => stage.title));
}

/**
 * What a Draft is still missing, from the page's own fields, so it follows what the owner types. Only a
 * builder agent's parts are known here; for any other agent, Mula's check lists what to fix.
 */
function draftNote(mode: Mode, draft: AgentDraft): string[] {
  if (mode === "agent") return missingParts(draft);
  return [];
}

/** The note above the sectors on a Draft: why it can't be added to a project yet, and what's left. */
function DraftNote({ missing }: { missing: string[] }) {
  return <div className="config-draft" role="note">
    <p><strong>Draft.</strong> It can&apos;t be added to a project until it&apos;s complete.</p>
    {missing.length > 0 && <ul>{missing.map((item) => <li key={item}>{item}</li>)}</ul>}
    {missing.length === 0 && <p className="muted">Save it to check again; Mula&apos;s check under Deployment lists anything else.</p>}
  </div>;
}

function folderHint(folder: string, saved: string | null) {
  if (!folder) return "Made from the agent name.";
  if (saved && folder !== saved) return `Saving renames ${saved}/ to ${folder}/.`;
  return `Saved as ${folder}/`;
}

function stagesIntro(mode: Mode) {
  if (mode === "files") return "This agent's stages can't be shown as cards, so they're edited as files.";
  return "Each card is a stage: what it reads, its steps, and what it writes. Stages run left to right, in the order of their folder numbers; drag a card to change the order, click it to configure it.";
}

/** The agent's shared files the cards offer (`detail.shared`), with their text, for the Shared files list. */
function sharedTexts(detail: AgentDetail): { file: string; text: string }[] {
  return detail.shared.map((file) => {
    const found = detail.files.find((item) => item.path === `shared/${file}`);
    let text = "";
    if (found && found.text !== null) text = found.text.replace(/\n+$/, "");
    return { file, text };
  });
}

/**
 * How many problems each sector has, for the flags in the header. Like the problems themselves, they show
 * once the agent has been saved, or after a first try at saving a new one.
 */
function sectorFlags(show: boolean, identity: Identity, draft: AgentDraft, wiring: unknown[], mode: Mode, issues: Finding[]): Partial<Record<Sector, number>> {
  if (!show) return {};
  let stages = 0;
  let shared = 0;
  if (mode !== "files") {
    stages = wiring.length;
    if (draft.stages.length === 0) stages += 1;
    shared = sharedProblems(draft).length;
  }
  return {
    agent: identityProblems(identity).length, stages, shared,
    deployment: issues.filter((issue) => issue.level === "error").length,
  };
}

/** What Mula's check says when it found nothing to show. */
function checkSummary(mode: Mode, preview: Check | null) {
  if (mode === "new" && !preview) return "Fill in the agent's name, description and stages, and Mula checks the files it would write.";
  return "No problems found.";
}
