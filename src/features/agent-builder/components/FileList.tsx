"use client";

import { emptyFile, referenceFile } from "../services/draft";
import type { FileDraft } from "../services/draft";

type Props = {
  files: FileDraft[];
  onChange: (files: FileDraft[]) => void;
  // Where the files are written, shown before each file name: "shared/" or "stages/02-x/references/".
  folder: string;
  addLabel: string;
  empty: string;
  // Smaller, for inside a stage card.
  compact?: boolean;
};

/** Layer 3 files the owner writes: a name (which becomes the .md file name) and the text inside. */
export default function FileList({ files, onChange, folder, addLabel, empty, compact = false }: Props) {
  function update(id: string, change: Partial<FileDraft>) {
    onChange(files.map((file) => {
      if (file.id === id) return { ...file, ...change };
      return file;
    }));
  }

  let listClass = "builder-files";
  if (compact) listClass = "builder-files builder-files-compact";
  return <div className={listClass}>
    {files.length === 0 && <p className="builder-muted">{empty}</p>}
    {files.map((file, index) => <div key={file.id} className="builder-file">
      <div className="builder-row">
        <label className="builder-field builder-grow">
          <span>Name</span>
          <input value={file.name} maxLength={60} placeholder="Brand voice" onChange={(event) => update(file.id, { name: event.target.value })} />
        </label>
        <button type="button" className="text-button builder-remove" onClick={() => onChange(files.filter((item) => item.id !== file.id))}>Remove</button>
      </div>
      <p className="builder-path">{folder}{referenceFile(file, index)}</p>
      <label className="builder-field">
        <span>Contents</span>
        <textarea className="builder-textarea builder-textarea-tall" value={file.text} maxLength={20000}
          placeholder="Facts, rules or examples the agent should follow." onChange={(event) => update(file.id, { text: event.target.value })} />
      </label>
    </div>)}
    <button type="button" className={addClass(compact)} onClick={() => onChange([...files, emptyFile()])}>{addLabel}</button>
  </div>;
}

function addClass(compact: boolean) {
  if (compact) return "stage-add";
  return "account-toggle";
}
