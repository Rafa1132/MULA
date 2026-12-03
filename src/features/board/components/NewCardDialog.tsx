"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { AssigneeOption, CardDraft } from "../types";
import AssigneeSelect from "./AssigneeSelect";

export const TITLE_MAX = 200;
export const NOTES_MAX = 4000;

type Props = {
  assignees: AssigneeOption[];
  onSubmit: (draft: CardDraft) => Promise<void>;
  onClosed: () => void;
};

/** Adds a card to To do, for whoever should work on it. Nothing runs; the Board only tracks work. */
export default function NewCardDialog({ assignees, onSubmit, onClosed }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [assignee, setAssignee] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    // A modal dialog traps focus, gives Escape and a backdrop, and returns focus to the opener on close.
    dialog.current?.showModal();
  }, []);

  function requestClose() {
    const dirty = title.trim() !== "" || notes.trim() !== "";
    if (dirty && !window.confirm("Discard this new card?")) return;
    dialog.current?.close();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!title.trim()) { setError("Give the card a title."); return; }
    setBusy(true);
    setError("");
    try {
      await onSubmit({ title, notes, assignee });
      dialog.current?.close();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <dialog ref={dialog} className="board-dialog board-new-dialog" aria-labelledby="board-new-title" onClose={onClosed}
    onCancel={(event) => { event.preventDefault(); requestClose(); }}
    onClick={(event) => { if (event.target === dialog.current) requestClose(); }}>
    <form className="board-form" onSubmit={submit}>
      <header className="board-panel-head">
        <h2 id="board-new-title">New card</h2>
        <button type="button" className="icon-button" aria-label="Close" onClick={requestClose}><span aria-hidden="true">×</span></button>
      </header>
      <p className="board-hint">The card starts in To do. Move it along the Board as the work progresses.</p>
      <label className="board-field">Title
        <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={TITLE_MAX} required autoFocus />
      </label>
      <label className="board-field">Notes <span className="board-optional">optional</span>
        <textarea value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={NOTES_MAX} rows={5} />
      </label>
      <AssigneeSelect options={assignees} value={assignee} onChange={setAssignee} />
      {error && <p className="error" role="alert">{error}</p>}
      <div className="board-form-actions">
        <button type="button" className="text-button" onClick={requestClose} disabled={busy}>Cancel</button>
        <button type="submit" className="account-submit" disabled={busy}>Add card</button>
      </div>
    </form>
  </dialog>;
}
