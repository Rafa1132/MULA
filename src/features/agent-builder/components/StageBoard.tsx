"use client";

import { Fragment, useState } from "react";
import type { DragEvent } from "react";
import { emptyStage, moveStage, removeStage, stageFolder } from "../services/draft";
import type { FileDraft, Problem, StageDraft } from "../services/draft";
import StageCard from "./StageCard";

type Props = {
  stages: StageDraft[];
  shared: FileDraft[];
  // A saved agent's other files a stage can read, by path.
  others?: FileDraft[];
  problems: Problem[];
  onStages: (stages: StageDraft[]) => void;
  // Opens a stage the cards can't show (`asFile`) in the editor area.
  onOpenFile?: (path: string) => void;
  // Fixed order: the stages are configured in place but can't be moved, added or removed (an agent whose
  // other files name its stage folders). `folders` then gives each card's real folder.
  locked?: boolean;
  folders?: string[];
};

/**
 * The stages as cards in run order, left to right, joined by arrows. Drag a card by its grip (or use its
 * ← → buttons) to change the order: the order of the cards is the order the agent runs them, and their
 * folder numbers follow.
 */
export default function StageBoard({ stages, shared, others = [], problems, onStages, onOpenFile, locked = false, folders }: Props) {
  // The card whose grip is pressed: only it is draggable, so text in the other fields can be selected.
  const [armed, setArmed] = useState("");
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

  function grip(id: string, pressed: boolean) {
    if (pressed) setArmed(id);
    else setArmed("");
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
    setArmed("");
    setDragging(-1);
    setDropAt(-1);
  }

  return <div className="stage-board-wrap">
    <ol className="stage-board" aria-label="Stages in run order">
      {stages.map((stage, index) => {
        const folder = folders?.[index] ?? stageFolder(stage, index);
        const own = problems.filter((problem) => problem.stage === stage.id).map((problem) => problem.message);
        return <Fragment key={stage.id}>
          {index > 0 && <li className="stage-arrow" aria-hidden="true">→</li>}
          <li className={slotClass(index === dragging, dropSide(dropAt, index, dragging))}
            draggable={!locked && armed === stage.id}
            onDragStart={(event) => {
              setDragging(index);
              event.dataTransfer.effectAllowed = "move";
              // Firefox only starts a drag that carries data.
              event.dataTransfer.setData("text/plain", stage.id);
            }}
            onDragOver={(event) => dragOver(event, index)} onDrop={drop} onDragEnd={endDrag}>
            {stage.asFile && <FileStageCard path={stage.asFile} position={index} folder={folder} onOpen={onOpenFile} />}
            {!stage.asFile && <StageCard stage={stage} position={index} stages={stages} shared={shared} others={others} folder={folder} problems={own}
              onChange={change}
              onRemove={whenUnlocked(locked, () => onStages(removeStage(stages, stage.id)))}
              onMove={whenUnlocked(locked, (to: number) => move(index, to))}
              onGrip={whenUnlocked(locked, (pressed: boolean) => grip(stage.id, pressed))} />}
          </li>
        </Fragment>;
      })}
      {!locked && <li className="stage-slot-add">
        <button type="button" className="stage-card-add" disabled={stages.length >= 20}
          onClick={() => onStages([...stages, emptyStage()])}>
          <span className="stage-card-add-plus" aria-hidden="true">+</span>
          Add stage
        </button>
      </li>}
    </ol>
    <p className="sr-only" role="status" aria-live="polite">{announcement}</p>
  </div>;
}

/**
 * A stage written in a way the cards can't show exactly (it writes a whole folder, say): its place in
 * the run, and a way to open its CONTEXT.md, where it is edited.
 */
function FileStageCard({ path, position, folder, onOpen }: { path: string; position: number; folder: string; onOpen?: (path: string) => void }) {
  return <article className="stage-card stage-card-file" aria-label={`Stage ${position + 1}: ${folder}`}>
    <div className="stage-card-head">
      <span className="stage-card-number">{String(position + 1).padStart(2, "0")}</span>
      <h3 className="stage-card-file-title">{folder}</h3>
    </div>
    <p className="builder-muted stage-card-file-note">This stage is written in a way the card can&apos;t show without losing something, so it&apos;s edited as a file.</p>
    <p className="stage-card-folder">{path}</p>
    {onOpen && <button type="button" className="account-toggle" onClick={() => onOpen(path)}>Open CONTEXT.md</button>}
  </article>;
}

/** The handler, or none when the order is fixed. */
function whenUnlocked<T>(locked: boolean, handler: T): T | undefined {
  if (locked) return undefined;
  return handler;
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
