"use client";

import { useEffect, useRef, useState } from "react";
import { BuilderError, createAgent } from "../services/api";
import type { Finding } from "../services/api";
import { missingParts, slugify, toSpec, wiringProblems } from "../services/draft";
import type { AgentDraft, StageDraft } from "../services/draft";
import {
  WIZARD_STEPS, nextProblems, skipDropsWork, skipProblems, skipStep, stepAfter, stepBefore,
} from "../services/wizard";
import type { WizardStep } from "../services/wizard";
import FileList from "./FileList";
import StageBoard from "./StageBoard";

type Props = {
  draft: AgentDraft;
  onDraft: (draft: AgentDraft) => void;
  // After the agent is saved: the page opens it by its folder name.
  onCreated: (name: string) => void;
  onCancel: () => void;
};

/**
 * The window that creates an agent, a step per part: Agent (its names and description), Stages, Shared
 * files. Each step can be skipped for now except the agent name and folder name. Create agent saves it: as
 * Ready when nothing was skipped, else as a Draft, finished later on the agent's page.
 */
export default function NewAgentWizard({ draft, onDraft, onCreated, onCancel }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [step, setStep] = useState<WizardStep>("agent");
  // Problems show once the owner has tried to go on from this step (by Next or by Skip), not while they type.
  const [attempted, setAttempted] = useState<"" | "next" | "skip">("");
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [findings, setFindings] = useState<Finding[]>([]);

  useEffect(() => {
    // A modal dialog traps focus and draws a backdrop over the empty page behind it.
    dialog.current?.showModal();
  }, []);

  function show(next: WizardStep) {
    setStep(next);
    setAttempted("");
    setSaveError("");
  }

  async function create(final: AgentDraft) {
    setBusy(true);
    setSaveError("");
    setFindings([]);
    try {
      const saved = await createAgent(toSpec(final));
      onCreated(saved.name);
    } catch (failure) {
      let message = "The agent couldn't be created. Please try again.";
      if (failure instanceof Error) message = failure.message;
      if (failure instanceof BuilderError) setFindings(failure.findings.filter((finding) => finding.level === "error"));
      setSaveError(message);
    } finally {
      setBusy(false);
    }
  }

  function next() {
    setAttempted("next");
    if (nextProblems(step, draft).length > 0) return;
    goOn(draft);
  }

  function skip() {
    setAttempted("skip");
    if (skipProblems(step, draft).length > 0) return;
    const skipped = skipStep(step, draft);
    onDraft(skipped);
    goOn(skipped);
  }

  /** The next step, or, after the last one, the agent saved with what `final` holds. */
  function goOn(final: AgentDraft) {
    const after = stepAfter(step);
    if (after) show(after);
    else void create(final);
  }

  const before = stepBefore(step);
  const isLast = stepAfter(step) === null;
  let problems: string[] = [];
  if (attempted === "next") problems = nextProblems(step, draft);
  if (attempted === "skip") problems = skipProblems(step, draft);
  let nextLabel = "Next";
  if (isLast) nextLabel = "Create agent";
  if (busy) nextLabel = "Creating…";
  let skipHint = "";
  if (skipDropsWork(step, draft)) skipHint = skipNote(step);
  const folderName = draft.name.trim() || slugify(draft.title);

  return <dialog ref={dialog} className="wizard" aria-labelledby="wizard-title"
    onCancel={(event) => { event.preventDefault(); }}>
    <header className="wizard-head">
      <h2 id="wizard-title">New agent</h2>
      <ol className="wizard-steps" aria-label="Steps">
        {WIZARD_STEPS.map((item, index) => {
          let className = "wizard-step";
          if (item.id === step) className = "wizard-step wizard-step-current";
          let current: "step" | undefined = undefined;
          if (item.id === step) current = "step";
          return <li key={item.id} className={className} aria-current={current}>
            <span className="wizard-step-number" aria-hidden="true">{index + 1}</span>{item.label}
          </li>;
        })}
      </ol>
      <button type="button" className="icon-button" aria-label="Close" onClick={onCancel} disabled={busy}><span aria-hidden="true">×</span></button>
    </header>

    <div className="wizard-body">
      {step === "agent" && <>
        <p className="builder-muted">The agent name and folder name are needed now. The description can wait.</p>
        <div className="config-grid">
          <label className="builder-field">
            <span>Agent name</span>
            <input value={draft.title} maxLength={80} placeholder="Weekly Digest" autoFocus
              onChange={(event) => onDraft({ ...draft, title: event.target.value })} />
          </label>
          <label className="builder-field">
            <span>Folder name</span>
            <input value={draft.name} maxLength={64} placeholder={slugify(draft.title) || "weekly-digest"}
              onChange={(event) => onDraft({ ...draft, name: event.target.value.toLowerCase() })} aria-describedby="wizard-folder-hint" />
            <small id="wizard-folder-hint" className="builder-muted">{folderHint(folderName)}</small>
          </label>
        </div>
        <label className="builder-field">
          <span>Description <span className="builder-muted">· what it does and when to use it</span></span>
          <textarea className="builder-textarea" value={draft.description} maxLength={1024} rows={3}
            placeholder="Turns the week's notes into a short digest. Use it every Friday."
            onChange={(event) => onDraft({ ...draft, description: event.target.value })} />
        </label>
      </>}

      {step === "stages" && <>
        <p className="builder-muted">Each card is a stage: what it reads, its steps, and what it writes. Stages run left to right; click a card to fill it in.</p>
        <StageBoard stages={draft.stages} shared={draft.shared} others={draft.others ?? []}
          problems={attemptedOnly(attempted === "next", wiringProblems(draft))}
          onStages={(stages: StageDraft[]) => onDraft({ ...draft, stages })} />
      </>}

      {step === "shared" && <>
        <p className="builder-muted">Facts every stage can read: your voice, prices, rules. Add them now or later.</p>
        <FileList files={draft.shared} onChange={(shared) => onDraft({ ...draft, shared })}
          folder="shared/" addLabel="+ Shared file" empty="No shared files yet." />
        {missingParts(draft).length > 0 && <p className="builder-muted wizard-draft-note">
          Some parts were skipped, so this agent is saved as a Draft. Finish it on its page before adding it to a project.
        </p>}
      </>}

      {problems.length > 0 && <div className="builder-problems" role="alert">
        <p>Before going on:</p>
        <ul>{problems.map((problem, index) => <li key={index}>{problem}</li>)}</ul>
      </div>}
      {saveError && <div className="builder-problems" role="alert">
        <p>{saveError}</p>
        {findings.length > 0 && <ul>{findings.map((finding, index) => <li key={index}><code>{finding.path || folderName}</code> {finding.message}</li>)}</ul>}
      </div>}
    </div>

    <footer className="wizard-foot">
      {before && <button type="button" className="account-toggle" onClick={() => show(before)} disabled={busy}>Back</button>}
      <span className="wizard-foot-gap" />
      {skipHint && <small className="builder-muted">{skipHint}</small>}
      <button type="button" className="text-button" onClick={skip} disabled={busy}>Skip for now</button>
      <button type="button" className="account-submit" onClick={next} disabled={busy}>{nextLabel}</button>
    </footer>
  </dialog>;
}

function folderHint(folder: string) {
  if (!folder) return "Made from the agent name.";
  return `Saved as ${folder}/`;
}

/** What Skip for now leaves out, when the owner has already written something on this step. */
function skipNote(step: WizardStep) {
  if (step === "agent") return "Skipping leaves the description empty.";
  if (step === "stages") return "Skipping leaves out the stages here.";
  return "Skipping leaves out these files.";
}

function attemptedOnly<T>(attempted: boolean, problems: T[]): T[] {
  if (attempted) return problems;
  return [];
}
