"use client";

import { useEffect, useRef, useState } from "react";
import { BuilderError, createAgent } from "../services/api";
import type { Finding } from "../services/api";
import { missingParts, slugify, toSpec, wiringProblems } from "../services/draft";
import type { AgentDraft, StageDraft } from "../services/draft";
import {
  WIZARD_STEPS, nextProblems, progress, skipDropsWork, skipProblems, skipStep, stepAfter, stepBefore, stepNumber, stepState,
} from "../services/wizard";
import type { Outcomes, StepState, WizardStep } from "../services/wizard";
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
 * The page that creates an agent, one step per screen in a centered column: Agent (its names and
 * description), Stages, Shared files. Each step can be skipped for now except the agent name and folder
 * name. The last step's button saves it: as Ready when nothing was skipped, else as a Draft, finished
 * later on the agent's page.
 */
export default function NewAgentWizard({ draft, onDraft, onCreated, onCancel }: Props) {
  const page = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  // The first step's name field takes focus itself; only later steps move focus to their heading.
  const firstStep = useRef(true);
  const [step, setStep] = useState<WizardStep>("agent");
  // Problems show once the owner has tried to go on from this step (by Next or by Skip), not while they type.
  const [attempted, setAttempted] = useState<"" | "next" | "skip">("");
  const [busy, setBusy] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [findings, setFindings] = useState<Finding[]>([]);
  // How each step was left, for the progress at the top: filled in, or skipped for now.
  const [outcomes, setOutcomes] = useState<Outcomes>({});

  useEffect(() => {
    if (firstStep.current) {
      firstStep.current = false;
      return;
    }
    // A new step starts at the top, and keyboard and screen reader users start at its heading.
    page.current?.scrollTo({ top: 0 });
    heading.current?.focus();
  }, [step]);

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
    setOutcomes((current) => ({ ...current, [step]: "done" }));
    goOn(draft);
  }

  function skip() {
    setAttempted("skip");
    if (skipProblems(step, draft).length > 0) return;
    const skipped = skipStep(step, draft);
    onDraft(skipped);
    setOutcomes((current) => ({ ...current, [step]: "skipped" }));
    goOn(skipped);
  }

  /** The next step, or, after the last one, the agent saved with what `final` holds. */
  function goOn(final: AgentDraft) {
    const after = stepAfter(step);
    if (after) show(after);
    else void create(final);
  }

  const before = stepBefore(step);
  const after = stepAfter(step);
  const current = WIZARD_STEPS[stepNumber(step) - 1];
  let problems: string[] = [];
  if (attempted === "next") problems = nextProblems(step, draft);
  if (attempted === "skip") problems = skipProblems(step, draft);
  let nextLabel = "Create agent";
  if (after) nextLabel = `Next: ${WIZARD_STEPS[stepNumber(after) - 1].label}`;
  if (busy) nextLabel = "Creating…";
  let skipHint = "";
  if (skipDropsWork(step, draft)) skipHint = skipNote(step);
  const folderName = draft.name.trim() || slugify(draft.title);
  const percent = Math.round(progress(outcomes) * 100);
  // The stage cards run left to right, so their step gets a wider column.
  let pageClass = "wizard";
  if (step === "stages") pageClass = "wizard wizard-wide";

  return <main ref={page} className={pageClass} aria-labelledby="wizard-title">
    <div className="wizard-column">
      <div className="wizard-top">
        <h1 id="wizard-title">Create a new agent</h1>
        <button type="button" className="text-button" onClick={onCancel} disabled={busy} title="What you typed is kept">Close</button>
      </div>

      <nav className="wizard-progress" aria-label="Progress">
        <ol className="wizard-stepper">
          {WIZARD_STEPS.map((item, index) => {
            const state = stepState(item.id, step, outcomes);
            // A step already left behind can be opened again; one still ahead is reached with Next or Skip.
            const reachable = state === "done" || state === "skipped";
            let ariaCurrent: "step" | undefined = undefined;
            if (state === "current") ariaCurrent = "step";
            const marker = <>
              <span className="wizard-marker" aria-hidden="true">{markerText(state, index + 1)}</span>
              <span className="wizard-step-text">
                <span className="wizard-step-label">{item.label}</span>
                <span className="wizard-step-state">{stateLabel(state)}</span>
              </span>
            </>;
            return <li key={item.id} className={`wizard-step wizard-step-${state}`} aria-current={ariaCurrent}>
              {reachable && <button type="button" className="wizard-step-button" onClick={() => show(item.id)} disabled={busy}
                aria-label={`${item.label}, ${stateLabel(state)}. Open this step again.`}>{marker}</button>}
              {!reachable && <span className="wizard-step-button">{marker}</span>}
            </li>;
          })}
        </ol>
        <div className="wizard-bar" role="progressbar" aria-label="Agent created" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
          <span style={{ width: `${percent}%` }} />
        </div>
      </nav>

      <div className="wizard-body">
        <div className="wizard-step-head">
          <p className="wizard-count">Step {stepNumber(step)} of {WIZARD_STEPS.length}</p>
          <h2 ref={heading} tabIndex={-1}>{current.heading}</h2>
          <p className="muted">{current.intro}</p>
        </div>

        {step === "agent" && <>
          <div className="config-grid">
            <label className="builder-field">
              <span>Agent name <span className="pill">Required</span></span>
              <input className="field" value={draft.title} maxLength={80} placeholder="Weekly Digest" autoFocus
                onChange={(event) => onDraft({ ...draft, title: event.target.value })} />
            </label>
            <label className="builder-field">
              <span>Folder name <span className="pill">Required</span></span>
              <input className="field" value={draft.name} maxLength={64} placeholder={slugify(draft.title) || "weekly-digest"}
                onChange={(event) => onDraft({ ...draft, name: event.target.value.toLowerCase() })} aria-describedby="wizard-folder-hint" />
              <small id="wizard-folder-hint" className="muted">{folderHint(folderName)}</small>
            </label>
          </div>
          <label className="builder-field">
            <span>Description <span className="muted">· what it does and when to use it</span></span>
            <textarea className="field" value={draft.description} maxLength={1024} rows={3}
              placeholder="Turns the week's notes into a short digest. Use it every Friday."
              onChange={(event) => onDraft({ ...draft, description: event.target.value })} />
          </label>
        </>}

        {step === "stages" && <StageBoard stages={draft.stages} shared={draft.shared} others={draft.others ?? []}
          problems={attemptedOnly(attempted === "next", wiringProblems(draft))}
          onStages={(stages: StageDraft[]) => onDraft({ ...draft, stages })} />}

        {step === "shared" && <>
          <FileList files={draft.shared} onChange={(shared) => onDraft({ ...draft, shared })}
            folder="shared/" addLabel="+ Shared file" empty="No shared files yet." />
          {missingParts(draft).length > 0 && <p className="wizard-draft-note">
            Some parts were skipped, so this agent will be saved as a <strong>Draft</strong>. Finish it on its page before
            adding it to a project.
          </p>}
        </>}

        {problems.length > 0 && <div className="notice notice-strong" role="alert">
          <p>Before going on:</p>
          <ul>{problems.map((problem, index) => <li key={index}>{problem}</li>)}</ul>
        </div>}
        {saveError && <div className="notice notice-strong" role="alert">
          <p>{saveError}</p>
          {findings.length > 0 && <ul>{findings.map((finding, index) => <li key={index}><code>{finding.path || folderName}</code> {finding.message}</li>)}</ul>}
        </div>}
      </div>

      <footer className="wizard-foot">
        {before && <button type="button" className="account-toggle" onClick={() => show(before)} disabled={busy}>Back</button>}
        <span className="wizard-foot-gap" />
        {skipHint && <small className="muted">{skipHint}</small>}
        <button type="button" className="text-button" onClick={skip} disabled={busy}>Skip for now</button>
        <button type="button" className="account-submit" onClick={next} disabled={busy}>{nextLabel}</button>
      </footer>
    </div>
  </main>;
}

/** The circle of a step in the progress: its number, a tick once filled in, a dash once skipped. */
function markerText(state: StepState, number: number) {
  if (state === "done") return "✓";
  if (state === "skipped") return "–";
  return String(number);
}

function stateLabel(state: StepState) {
  if (state === "current") return "Now";
  if (state === "done") return "Done";
  if (state === "skipped") return "Skipped for now";
  return "Next";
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
