"use client";

import { useRef } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { EXPLORER_WIDTH, clampExplorerWidth } from "../services/layout";

type Props = {
  width: number;
  // While dragging: the new width, already within limits.
  onWidth: (width: number) => void;
  // When a drag or key press ends: the width to remember.
  onDone: (width: number) => void;
};

// One arrow key press moves the edge this far.
const KEY_STEP = 16;

/**
 * The explorer's right edge, dragged to make it wider or narrower, the way a code editor's side bar is.
 * With the keyboard: focus it and use ← →. A double click puts the width back.
 */
export default function ExplorerResizer({ width, onWidth, onDone }: Props) {
  // Where the drag started: the pointer's x and the width then. Null while not dragging.
  const start = useRef<{ x: number; width: number } | null>(null);
  const latest = useRef(width);

  function set(next: number) {
    latest.current = clampExplorerWidth(next, window.innerWidth);
    onWidth(latest.current);
  }

  function pointerDown(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    // Captured, so the drag keeps following the pointer even over the editor or outside the window.
    event.currentTarget.setPointerCapture(event.pointerId);
    start.current = { x: event.clientX, width };
    latest.current = width;
    document.body.classList.add("explorer-resizing");
  }

  function pointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!start.current) return;
    set(start.current.width + event.clientX - start.current.x);
  }

  function pointerUp(event: PointerEvent<HTMLDivElement>) {
    if (!start.current) return;
    start.current = null;
    event.currentTarget.releasePointerCapture(event.pointerId);
    document.body.classList.remove("explorer-resizing");
    onDone(latest.current);
  }

  function keyDown(event: KeyboardEvent<HTMLDivElement>) {
    let step = 0;
    if (event.key === "ArrowLeft") step = -KEY_STEP;
    if (event.key === "ArrowRight") step = KEY_STEP;
    if (step === 0) return;
    event.preventDefault();
    set(width + step);
    onDone(latest.current);
  }

  function reset() {
    set(EXPLORER_WIDTH.initial);
    onDone(latest.current);
  }

  return <div className="explorer-resizer" role="separator" aria-orientation="vertical" aria-label="Explorer width"
    aria-valuenow={width} aria-valuemin={EXPLORER_WIDTH.min} aria-valuemax={EXPLORER_WIDTH.max} tabIndex={0}
    title="Drag to resize; double-click to reset"
    onPointerDown={pointerDown} onPointerMove={pointerMove} onPointerUp={pointerUp} onPointerCancel={pointerUp}
    onKeyDown={keyDown} onDoubleClick={reset} />;
}
