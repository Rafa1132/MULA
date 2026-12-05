"use client";

import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { OUTPUT_KINDS, emptyInput, emptyOutput, outputFile, referenceFile } from "../services/draft";
import type { FileDraft, InputDraft, InputLayer, OutputDraft, OutputKind, StageDraft } from "../services/draft";
import FileList from "./FileList";

type Props = {
  stage: StageDraft;
  position: number;
  // Every stage, in order: the earlier ones are what a Layer 4 input can read.
  stages: StageDraft[];
  shared: FileDraft[];
  // A saved agent's other files, by path (`resources/platforms.md`), also readable as references.
  others?: FileDraft[];
  folder: string;
  problems: string[];
  onChange: (stage: StageDraft) => void;
  // Absent when stages can't be removed or moved (an agent whose other files name its stage folders).
  onRemove?: () => void;
  onMove?: (to: number) => void;
  // The drag handle: pressing it lets the card be dragged (elsewhere, text can be selected as usual).
  onGrip?: (armed: boolean) => void;
};

const LAYER_LABELS: Record<InputLayer, string> = { user: "From you", "3": "Reference", "4": "Earlier output" };

/**
 * One stage as a card: its contract (Layer 2) edited in place. What it reads, the steps it takes, what it
 * writes and its own reference files are sections of the card that fold away.
 */
export default function StageCard({ stage, position, stages, shared, others = [], folder, problems, onChange, onRemove, onMove, onGrip }: Props) {
  const earlier = stages.slice(0, position);
  const stepInputs = useRef<(HTMLInputElement | null)[]>([]);
  // The step Enter just added; focused once it is on the page, so typing carries on there.
  const [focusStep, setFocusStep] = useState(-1);

  useEffect(() => {
    if (focusStep < 0) return;
    stepInputs.current[focusStep]?.focus();
    setFocusStep(-1);
  }, [focusStep]);

  function change(update: Partial<StageDraft>) {
    onChange({ ...stage, ...update });
  }

  function changeInput(id: string, update: Partial<InputDraft>) {
    change({ inputs: stage.inputs.map((input) => {
      if (input.id === id) return { ...input, ...update };
      return input;
    }) });
  }

  function changeOutput(id: string, update: Partial<OutputDraft>) {
    change({ outputs: stage.outputs.map((output) => {
      if (output.id === id) return { ...output, ...update };
      return output;
    }) });
  }

  function changeStep(index: number, text: string) {
    change({ process: stage.process.map((step, at) => {
      if (at === index) return text;
      return step;
    }) });
  }

  function addInput(layer: InputLayer) {
    const input = emptyInput(layer);
    // The usual case is reading the stage right before, so start there.
    const previous = earlier[earlier.length - 1];
    if (layer === "4" && previous) {
      input.fromStage = previous.id;
      input.fromOutput = previous.outputs[0]?.id ?? "";
    }
    change({ inputs: [...stage.inputs, input] });
  }

  const steps = stage.process.filter((step) => step.trim()).length;
  const label = stage.title || "Untitled stage";

  return <article className="stage-card" aria-label={`Stage ${position + 1}: ${label}`}>
    <header className="stage-card-head">
      {onGrip && <span className="stage-card-grip" aria-hidden="true" title="Drag to reorder"
        onPointerDown={() => onGrip(true)} onPointerUp={() => onGrip(false)}>⠿</span>}
      <span className="stage-card-number">{String(position + 1).padStart(2, "0")}</span>
      <input className="stage-card-title" value={stage.title} maxLength={80} placeholder="Name this stage"
        aria-label={`Stage ${position + 1} name`} onChange={(event) => change({ title: event.target.value })} />
      {onRemove && <button type="button" className="icon-button stage-card-delete" aria-label={`Delete ${label}`}
        disabled={stages.length === 1} onClick={onRemove}><span aria-hidden="true">×</span></button>}
    </header>
    <textarea className="stage-card-summary" value={stage.summary} maxLength={1000} rows={2} placeholder="What it does, in a sentence"
      aria-label={`What ${label} does`} onChange={(event) => change({ summary: event.target.value })} />
    <p className="stage-card-folder">stages/{folder}/</p>
    {problems.length > 0 && <ul className="stage-card-problems" aria-label={`To fix in ${label}`}>
      {problems.map((problem) => <li key={problem}>{problem}</li>)}
    </ul>}

    <Section title="Reads" count={stage.inputs.length}>
      {stage.inputs.map((input) => <div key={input.id} className={`stage-row stage-row-${layerClass(input.layer)}`}>
        <div className="stage-row-head">
          <span className="stage-row-kind">{LAYER_LABELS[input.layer]}</span>
          <button type="button" className="icon-button" aria-label="Remove this input"
            onClick={() => change({ inputs: stage.inputs.filter((item) => item.id !== input.id) })}><span aria-hidden="true">×</span></button>
        </div>
        {input.layer === "user" && <input className="stage-field" value={input.what} maxLength={300} placeholder="What you give, e.g. this week's notes"
          aria-label="What you give" onChange={(event) => changeInput(input.id, { what: event.target.value })} />}
        {input.layer === "3" && <select className="stage-field" value={input.file} aria-label="Reference file"
          onChange={(event) => changeInput(input.id, { file: event.target.value })}>
          <option value="">Choose a file…</option>
          {shared.length > 0 && <optgroup label="Shared (every stage)">
            {shared.map((file, index) => <option key={file.id} value={file.id}>shared/{referenceFile(file, index)}</option>)}
          </optgroup>}
          {stage.references.length > 0 && <optgroup label="This stage's references">
            {stage.references.map((file, index) => <option key={file.id} value={file.id}>{referenceFile(file, index)}</option>)}
          </optgroup>}
          {others.length > 0 && <optgroup label="Elsewhere in this agent">
            {others.map((file) => <option key={file.id} value={file.id}>{file.name}</option>)}
          </optgroup>}
        </select>}
        {input.layer === "4" && <select className="stage-field" value={`${input.fromStage}:${input.fromOutput}`} aria-label="Earlier output"
          onChange={(event) => {
            const [fromStage, fromOutput] = event.target.value.split(":");
            changeInput(input.id, { fromStage, fromOutput });
          }}>
          <option value=":">Choose an earlier output…</option>
          {earlier.map((source, at) => <optgroup key={source.id} label={`${String(at + 1).padStart(2, "0")} ${source.title || "Untitled stage"}`}>
            {source.outputs.filter((output) => output.artifact.trim()).map((output, index) =>
              <option key={output.id} value={`${source.id}:${output.id}`}>{output.artifact} ({outputFile(output, index)})</option>)}
          </optgroup>)}
        </select>}
        {input.layer !== "user" && <input className="stage-field" value={input.what} maxLength={300} placeholder="Which part (optional; default the full file)"
          aria-label="Which part" onChange={(event) => changeInput(input.id, { what: event.target.value })} />}
        <input className="stage-field stage-field-quiet" value={input.why} maxLength={300} placeholder="Why it's needed"
          aria-label="Why it's needed" onChange={(event) => changeInput(input.id, { why: event.target.value })} />
      </div>)}
      <div className="stage-add-row">
        <button type="button" className="stage-add" onClick={() => addInput("user")}>+ From you</button>
        <button type="button" className="stage-add" onClick={() => addInput("3")}>+ Reference</button>
        {position > 0 && <button type="button" className="stage-add" onClick={() => addInput("4")}>+ Earlier output</button>}
      </div>
    </Section>

    <Section title="Steps" count={steps}>
      <ol className="stage-steps">
        {stage.process.map((step, index) => <li key={index}>
          <input ref={(element) => { stepInputs.current[index] = element; }} className="stage-field" value={step} maxLength={300}
            aria-label={`Step ${index + 1}`} placeholder="Describe a step"
            onChange={(event) => changeStep(index, event.target.value)}
            onKeyDown={(event) => {
              // Enter adds the next step, the way a list is usually written.
              if (event.key === "Enter") {
                event.preventDefault();
                const process = [...stage.process];
                process.splice(index + 1, 0, "");
                change({ process });
                setFocusStep(index + 1);
              }
            }} />
          <button type="button" className="icon-button" aria-label={`Remove step ${index + 1}`} disabled={stage.process.length === 1}
            onClick={() => change({ process: stage.process.filter((_, at) => at !== index) })}><span aria-hidden="true">×</span></button>
        </li>)}
      </ol>
      <div className="stage-add-row">
        <button type="button" className="stage-add" onClick={() => {
          change({ process: [...stage.process, ""] });
          setFocusStep(stage.process.length);
        }}>+ Step</button>
      </div>
    </Section>

    <Section title="Writes" count={stage.outputs.filter((output) => output.artifact.trim()).length}>
      {stage.outputs.map((output, index) => <div key={output.id} className="stage-row stage-row-output">
        <div className="stage-row-fields">
          <input className="stage-field" value={output.artifact} maxLength={300} placeholder="Output name, e.g. Notes list"
            aria-label="Output name" onChange={(event) => changeOutput(output.id, { artifact: event.target.value })} />
          <select className="stage-field stage-field-kind" value={output.kind} aria-label="Format"
            onChange={(event) => changeOutput(output.id, { kind: event.target.value as OutputKind })}>
            {OUTPUT_KINDS.map((kind) => <option key={kind.kind} value={kind.kind}>{kind.label}</option>)}
          </select>
          <button type="button" className="icon-button" aria-label="Remove this output" disabled={stage.outputs.length === 1}
            onClick={() => change({ outputs: stage.outputs.filter((item) => item.id !== output.id) })}><span aria-hidden="true">×</span></button>
        </div>
        <p className="stage-path">output/{outputFile(output, index)}</p>
      </div>)}
      <div className="stage-add-row">
        <button type="button" className="stage-add" onClick={() => change({ outputs: [...stage.outputs, emptyOutput()] })}>+ Output</button>
      </div>
    </Section>

    <Section title="References" count={stage.references.length} closed={stage.references.length === 0}>
      <FileList files={stage.references} onChange={(references) => change({ references })} folder="references/"
        addLabel="+ Reference file" empty="Rules, examples or checklists only this stage uses." compact />
    </Section>

    {onMove && <footer className="stage-card-foot">
      <button type="button" className="icon-button" aria-label={`Move ${label} earlier`} disabled={position === 0}
        onClick={() => onMove(position - 1)}><span aria-hidden="true">←</span></button>
      <button type="button" className="icon-button" aria-label={`Move ${label} later`} disabled={position === stages.length - 1}
        onClick={() => onMove(position + 1)}><span aria-hidden="true">→</span></button>
    </footer>}
  </article>;
}

/** A part of the card that folds away; open unless `closed`. */
function Section({ title, count, closed = false, children }: { title: string; count: number; closed?: boolean; children: ReactNode }) {
  return <details className="stage-section" open={!closed}>
    <summary><span>{title}</span><span className="stage-section-count">{count}</span></summary>
    <div className="stage-section-body">{children}</div>
  </details>;
}

function layerClass(layer: InputLayer) {
  if (layer === "user") return "user";
  if (layer === "3") return "reference";
  return "earlier";
}
