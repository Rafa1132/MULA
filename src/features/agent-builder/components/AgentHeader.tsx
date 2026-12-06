"use client";

import { CATALOGUE_ENTRIES, CatalogueImage } from "@/features/catalogue";
import { artworkFor } from "@/features/workspace/services/agent-art";
import type { StageChip } from "../services/overview";
import AddToProject from "./AddToProject";

type Props = {
  agent: string;
  title: string;
  line: string;
  canAdd: boolean;
  stages: StageChip[];
  onOpenStages: (index: number) => void;
};

/**
 * The top of a saved agent's page: its picture (the same as its card under Your agents), its name, whether
 * it's Ready and when it was saved, Add to project, and its stages in one row. A stage opens the Stages tab.
 */
export default function AgentHeader({ agent, title, line, canAdd, stages, onOpenStages }: Props) {
  const art = artworkFor(agent, CATALOGUE_ENTRIES);
  return <div className="agent-head">
    <div className="agent-head-top">
      <div className="agent-head-portrait"><CatalogueImage src={art.src} alt={art.alt} name={title} type="agent" /></div>
      <div className="agent-head-text">
        <h1>{title}</h1>
        <p className="muted">{line}</p>
      </div>
      {/* A Draft or an agent with errors can't be added; the note below the tabs says what's missing. */}
      {canAdd && <AddToProject agent={agent} title={title} />}
    </div>
    {stages.length > 0 && <div className="agent-head-stages">
      <div className="agent-head-stages-label">
        <span className="muted">Stages</span>
        <button type="button" className="text-button" onClick={() => onOpenStages(-1)}>Edit <span aria-hidden="true">→</span></button>
      </div>
      <ol className="stage-strip">
        {stages.map((stage, index) => <li key={stage.number}>
          <button type="button" className="stage-strip-item" onClick={() => onOpenStages(index)}
            aria-label={`Open stage ${stage.number}, ${stage.title}`}>
            <span className="muted">{stage.number}</span> {stage.title}
          </button>
        </li>)}
      </ol>
    </div>}
  </div>;
}
