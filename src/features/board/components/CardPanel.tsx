"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { AssigneeOption, Card, CardDetails } from "../types";
import { addComment, archiveCard, changeCard, loadCard, moveCard } from "../services/board";
import { assigneeKey, assigneeLabel, COLUMN_LABELS, formatTime, moveTargets } from "../services/columns";
import AssigneeSelect from "./AssigneeSelect";
import { NOTES_MAX, TITLE_MAX } from "./NewCardDialog";

const COMMENT_MAX = 2000;

type Props = {
  card: Card;
  assignees: AssigneeOption[];
  // Called after any change, so the board reloads; `null` when the card was archived.
  onChanged: (card: CardDetails | null, message: string) => void;
  onClosed: () => void;
};

/** One card's side panel: its notes, who it is for, where it can move, comments and history. */
export default function CardPanel({ card, assignees, onChanged, onClosed }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [details, setDetails] = useState<CardDetails | null>(null);
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(card.title);
  const [notes, setNotes] = useState(card.notes);
  const [assignee, setAssignee] = useState(assigneeKey(card.assignee));
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { dialog.current?.showModal(); }, []);

  // Reload when the board's copy of the card changes (a teammate moved or edited it).
  useEffect(() => {
    const controller = new AbortController();
    loadCard(card.id, controller.signal).then(setDetails).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure.message);
    });
    return () => controller.abort();
  }, [card.id, card.updated_at]);

  async function act(run: () => Promise<CardDetails | null>, message: string) {
    setBusy(true);
    setError("");
    try {
      const changed = await run();
      if (changed === null) {
        onChanged(null, message);
        dialog.current?.close();
        return;
      }
      setDetails(changed);
      onChanged(changed, message);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function archive() {
    if (!window.confirm("Archive this card? It leaves the Board.")) return;
    act(async () => { await archiveCard(card.id); return null; }, "Card archived.");
  }

  function startEditing(shown: Card) {
    setTitle(shown.title);
    setNotes(shown.notes);
    setAssignee(assigneeKey(shown.assignee));
    setEditing(true);
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (!title.trim()) { setError("Give the card a title."); return; }
    act(async () => {
      const changed = await changeCard(card.id, { title, notes, assignee });
      setEditing(false);
      return changed;
    }, "Card saved.");
  }

  function postComment(event: FormEvent) {
    event.preventDefault();
    if (!comment.trim()) return;
    act(async () => {
      const changed = await addComment(card.id, comment);
      setComment("");
      return changed;
    }, "Comment added.");
  }

  let shown: Card = card;
  if (details !== null) shown = details;

  return <dialog ref={dialog} className="board-dialog board-panel" aria-labelledby="board-card-title" onClose={onClosed}
    onClick={(event) => { if (event.target === dialog.current) dialog.current?.close(); }}>
    <section className="board-panel-body">
      <header className="board-panel-head">
        <div>
          <p className="board-panel-column">{COLUMN_LABELS[shown.column]}</p>
          <h2 id="board-card-title">{shown.title}</h2>
          <p className="board-hint">For: {assigneeLabel(shown.assignee)} · added by {shown.created_by}</p>
        </div>
        <button type="button" className="icon-button" aria-label="Close" onClick={() => dialog.current?.close()}><span aria-hidden="true">×</span></button>
      </header>

      {error && <p className="error" role="alert">{error}</p>}

      {!editing && <>
        {shown.notes && <p className="board-notes">{shown.notes}</p>}
        <div className="board-actions" role="group" aria-label="Move to">
          {moveTargets(shown).map((column) => <button key={column} type="button" className="text-button" disabled={busy}
            onClick={() => act(() => moveCard(card.id, column), `Moved to ${COLUMN_LABELS[column]}.`)}>Move to {COLUMN_LABELS[column]}</button>)}
        </div>
        <div className="board-actions">
          <button type="button" className="text-button" disabled={busy} onClick={() => startEditing(shown)}>Edit</button>
          <button type="button" className="text-button board-archive" disabled={busy} onClick={archive}>Archive</button>
        </div>
      </>}

      {editing && <form className="board-form" onSubmit={save}>
        <label className="board-field">Title
          <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={TITLE_MAX} required />
        </label>
        <label className="board-field">Notes
          <textarea value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={NOTES_MAX} rows={5} />
        </label>
        <AssigneeSelect options={assignees} value={assignee} onChange={setAssignee} current={shown.assignee} />
        <div className="board-form-actions">
          <button type="button" className="text-button" disabled={busy} onClick={() => setEditing(false)}>Cancel</button>
          <button type="submit" className="account-submit" disabled={busy}>Save</button>
        </div>
      </form>}

      <section className="board-comments" aria-labelledby="board-comments-title">
        <h3 id="board-comments-title">Comments</h3>
        {details === null && !error && <p className="board-hint" role="status">Loading…</p>}
        {details !== null && details.comments.length === 0 && <p className="board-hint">No comments yet.</p>}
        {details !== null && details.comments.length > 0 && <ol className="board-thread">
          {details.comments.map((entry, index) => <li key={index}>
            <p className="board-comment-meta"><strong>{entry.author}</strong> <span>{formatTime(entry.created_at)}</span></p>
            <p className="board-comment-body">{entry.body}</p>
          </li>)}
        </ol>}
        <form className="board-form" onSubmit={postComment}>
          <label className="board-field">Add a comment
            <textarea value={comment} onChange={(event) => setComment(event.target.value)} maxLength={COMMENT_MAX} rows={3} />
          </label>
          <div className="board-form-actions">
            <button type="submit" className="text-button" disabled={busy || !comment.trim()}>Comment</button>
          </div>
        </form>
      </section>

      {details !== null && details.history.length > 0 && <section className="board-comments" aria-labelledby="board-history-title">
        <h3 id="board-history-title">History</h3>
        <ol className="board-thread">
          {details.history.map((entry, index) => <li key={index}>
            <p className="board-comment-meta"><strong>{entry.author}</strong> <span>{formatTime(entry.created_at)}</span></p>
            <p className="board-comment-body">{entry.body}</p>
          </li>)}
        </ol>
      </section>}
    </section>
  </dialog>;
}
