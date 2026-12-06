"use client";

import { Fragment, useState } from "react";
import type { DragEvent } from "react";
import { emptyStage, moveStage, removeStage, stageFolder } from "../services/draft";
import type { FileDraft, Problem, StageDraft } from "../services/draft";
import StageDetails from "./StageDetails";

type Props = {
  // The stage to open below the row when the board appears (the page header opens a stage this way).
  initialSelected?: string;
  stages: StageDraft[];
  shared: FileDraft[];
  // A saved agent's other files a stage can read, by path.
  others?: FileDraft[];
  problems: Problem[];
  onStages: (stages: StageDraft[]) => void;
  // Opens a stage the cards can't show (`asFile`) in the editor area.
  onOpenFile?: (path: string) => void;
};

/**
 * The stages as small cards in run order, left to right, joined by arrows. Drag a card to change the
 * order: the order of the cards is the order the agent runs them, and their folder numbers follow. Click a
 * card to open its details below the row; the last card adds a stage.
 */
export default function StageBoard({ stages, shared, others = [], problems, onStages, onOpenFile, initialSelected = "" }: Props) {
  // The stage whose details are open below the row ("" for none).
  const [selected, setSelected] = useState(initialSelected);
  const [dragging, setDragging] = useState(-1);
  // Where the dragged card would land: before the card at this position (stages.length is the end).
  const [dropAt, setDropAt] = useState(-1);
  const [announcement, setAnnouncement] = useState("");

  function move(from: number, to: number) {
    if (from === to) return;
    onStages(moveStage(stages, from, to));
    const title = stages[from].title || "The untitled stage";
    setAnnouncement(`${title} is now stage ${to + 1} of ${stages.length}.`);
  }

  function change(stage: StageDraft) {
    onStages(stages.map((item) => {
      if (item.id === stage.id) return stage;
      return item;
    }));
  }

  function toggle(id: string) {
    if (selected === id) setSelected("");
    else setSelected(id);
  }

  function add() {
    const stage = emptyStage();
    onStages([...stages, stage]);
    // A new stage opens at once, its name field focused, so it can be filled in straight away.
    setSelected(stage.id);
  }

  function remove(id: string) {
    onStages(removeStage(stages, id));
    setSelected("");
  }

  function dragOver(event: DragEvent<HTMLLIElement>, index: number) {
    if (dragging < 0) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    // The left half of a card drops before it, the right half after it.
    const box = event.currentTarget.getBoundingClientRect();
    if (event.clientX < box.left + box.width / 2) {
      setDropAt(index);
    } else {
      setDropAt(index + 1);
    }
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    if (dragging >= 0 && dropAt >= 0) {
      // Taking the card out first shifts every later position down by one.
      let to = dropAt;
      if (dropAt > dragging) to = dropAt - 1;
      move(dragging, to);
    }
    endDrag();
  }

  function endDrag() {
    setDragging(-1);
    setDropAt(-1);
  }

  const open = stages.findIndex((stage) => stage.id === selected);
  return <div className="stage-board-area">
    <div className="stage-board-wrap">
      <ol className="stage-board" aria-label="Stages in run order">
        {stages.map((stage, index) => {
          const own = problems.filter((problem) => problem.stage === stage.id);
          return <Fragment key={stage.id}>
            {index > 0 && <li className="stage-arrow" aria-hidden="true">→</li>}
            <li className={slotClass(index === dragging, dropSide(dropAt, index, dragging))} draggable
              onDragStart={(event) => {
                setDragging(index);
                event.dataTransfer.effectAllowed = "move";
                // Firefox only starts a drag that carries data.
                event.dataTransfer.setData("text/plain", stage.id);
              }}
              onDragOver={(event) => dragOver(event, index)} onDrop={drop} onDragEnd={endDrag}>
              <button type="button" className={tileClass(stage.id === selected, own.length > 0)} aria-expanded={stage.id === selected}
                aria-label={`Stage ${index + 1}: ${stage.title || "Untitled stage"}. ${tileMeta(stage)}`} onClick={() => toggle(stage.id)}>
                <span className="stage-tile-head">
                  <span className="stage-tile-grip" aria-hidden="true" title="Drag to reorder">⠿</span>
                  <span className="pill stage-card-number">{String(index + 1).padStart(2, "0")}</span>
                  {own.length > 0 && <span className="count stage-tile-flag" title={own.map((problem) => problem.message).join(" ")}>{own.length} to fix</span>}
                </span>
                <span className="stage-tile-title">{stage.title || "Untitled stage"}</span>
                <span className="stage-tile-summary">{tileSummary(stage)}</span>
                <span className="stage-tile-meta">{tileMeta(stage)}</span>
              </button>
            </li>
          </Fragment>;
        })}
        <li className="stage-slot-add">
          <button type="button" className="stage-card-add" disabled={stages.length >= 20} onClick={add}>
            <span className="stage-card-add-plus" aria-hidden="true">+</span>
            Add stage
          </button>
        </li>
      </ol>
    </div>
    {open >= 0 && !stages[open].asFile && <StageDetails key={stages[open].id} stage={stages[open]} position={open} stages={stages}
      shared={shared} others={others} folder={stageFolder(stages[open], open)}
      problems={problems.filter((problem) => problem.stage === selected).map((problem) => problem.message)}
      onChange={change} onRemove={() => remove(selected)} onMove={(to) => move(open, to)} onClose={() => setSelected("")} />}
    {open >= 0 && stages[open].asFile && <FileStageDetails stage={stages[open]} position={open} count={stages.length}
      folder={stageFolder(stages[open], open)} onOpen={onOpenFile} onRemove={() => remove(selected)}
      onMove={(to) => move(open, to)} onClose={() => setSelected("")} />}
    <p className="sr-only" role="status" aria-live="polite">{announcement}</p>
  </div>;
}

type FileStageProps = {
  stage: StageDraft; position: number; count: number; folder: string;
  onOpen?: (path: string) => void; onRemove: () => void; onMove: (to: number) => void; onClose: () => void;
};

/**
 * A stage written in a way the cards can't show exactly (it writes a whole folder, say): it can be moved or
 * deleted like any stage, and its CONTEXT.md opens in the editor area, where it is edited.
 */
function FileStageDetails({ stage, position, count, folder, onOpen, onRemove, onMove, onClose }: FileStageProps) {
  const path = stage.asFile ?? "";
  return <section className="stage-detail" aria-label={`Stage ${position + 1}: ${folder}`}>
    <header className="stage-detail-head">
      <span className="pill stage-card-number">{String(position + 1).padStart(2, "0")}</span>
      <h3 className="stage-detail-file-title">{folder}</h3>
      <span className="stage-detail-actions">
        <button type="button" className="icon-button" aria-label="Move earlier" title="Move earlier" disabled={position === 0}
          onClick={() => onMove(position - 1)}><span aria-hidden="true">←</span></button>
        <button type="button" className="icon-button" aria-label="Move later" title="Move later" disabled={position === count - 1}
          onClick={() => onMove(position + 1)}><span aria-hidden="true">→</span></button>
        <button type="button" className="text-button stage-detail-delete" disabled={count === 1} onClick={onRemove}>Delete stage</button>
        <button type="button" className="icon-button" aria-label="Close the stage" title="Close" onClick={onClose}><span aria-hidden="true">×</span></button>
      </span>
    </header>
    <p className="muted">This stage is written in a way the card can&apos;t show without losing something, so its details are edited in its file.</p>
    {onOpen && <button type="button" className="account-toggle stage-detail-open" onClick={() => onOpen(path)}>Open {path}</button>}
  </section>;
}

function tileSummary(stage: StageDraft) {
  if (stage.asFile) return "Edited as a file.";
  if (stage.summary.trim()) return stage.summary;
  return "No summary yet.";
}

/** What a stage reads, does and writes, in counts: "2 reads · 5 steps · 1 output". */
function tileMeta(stage: StageDraft) {
  if (stage.asFile) return stage.asFile.replace(/^stages\//, "");
  const steps = stage.process.filter((step) => step.trim()).length;
  const outputs = stage.outputs.filter((output) => output.artifact.trim()).length;
  return [counted(stage.inputs.length, "read"), counted(steps, "step"), counted(outputs, "output")].join(" · ");
}

function counted(count: number, word: string) {
  if (count === 1) return `1 ${word}`;
  return `${count} ${word}s`;
}

function tileClass(selected: boolean, flagged: boolean) {
  const names = ["stage-tile"];
  if (selected) names.push("stage-tile-selected");
  if (flagged) names.push("stage-tile-flagged");
  return names.join(" ");
}

/** Which side of card `index` the drop marker shows on, if any. Next to the dragged card itself, none. */
function dropSide(dropAt: number, index: number, dragging: number) {
  if (dropAt < 0 || dropAt === dragging || dropAt === dragging + 1) return "";
  if (dropAt === index) return "before";
  if (dropAt === index + 1) return "after";
  return "";
}

function slotClass(dragged: boolean, side: string) {
  const names = ["stage-slot"];
  if (dragged) names.push("stage-slot-dragging");
  if (side) names.push(`stage-slot-drop-${side}`);
  return names.join(" ");
}
