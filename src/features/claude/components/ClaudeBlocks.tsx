"use client";

import type { ChatBlock, ToolBlock } from "../types";
import { Reply } from "@/features/chat";
import { resultLine, tokensLabel, toolState } from "../services/blocks";
import "../claude.css";

type Props = {
  blocks: ChatBlock[];
  // Only the project's owner can approve an edit or command.
  canAnswer: boolean;
  onAnswer: (requestId: string, allow: boolean) => void;
};

function PermissionCard({ block, canAnswer, onAnswer }: { block: ToolBlock; canAnswer: boolean; onAnswer: Props["onAnswer"] }) {
  const requestId = block.request_id;
  return <div className="claude-permission" role="group" aria-label={`${block.name} needs your approval`} aria-live="assertive">
    <p><strong>Claude Code wants to run {block.name}</strong></p>
    {block.summary && <p className="claude-permission-summary">{block.summary}</p>}
    {block.input && <pre className="claude-code">{block.input}</pre>}
    {canAnswer && requestId && <div className="claude-permission-actions">
      <button type="button" className="account-submit" onClick={() => onAnswer(requestId, true)}>Allow</button>
      <button type="button" className="text-button" onClick={() => onAnswer(requestId, false)}>Deny</button>
    </div>}
    {!canAnswer && <p className="claude-note">Only the project owner can approve this.</p>}
  </div>;
}

function ToolRow({ block, canAnswer, onAnswer }: { block: ToolBlock; canAnswer: boolean; onAnswer: Props["onAnswer"] }) {
  const state = toolState(block);
  return <div className="claude-tool-wrap">
    <details className="claude-tool" data-state={state.toLowerCase().replace(/\s+/g, "-")}>
      <summary>
        <span className="claude-tool-name">{block.name}</span>
        <span className="claude-tool-summary">{block.summary}</span>
        <span className="claude-tool-state">{state}</span>
      </summary>
      {block.input && <pre className="claude-code">{block.input}</pre>}
      {block.result && <pre className="claude-code" data-error={block.result.is_error}>{block.result.content || "(no output)"}</pre>}
    </details>
    {block.permission === "pending" && <PermissionCard block={block} canAnswer={canAnswer} onAnswer={onAnswer} />}
  </div>;
}

/** A Claude Code reply: its text, tool activity, permission cards and notices, in the order they happened. */
export default function ClaudeBlocks({ blocks, canAnswer, onAnswer }: Props) {
  return <>
    {blocks.map((block, index) => {
      if (block.type === "text") return <div key={index} className="chat-text"><Reply text={block.text} /></div>;
      if (block.type === "tool") return <ToolRow key={`${block.id}-${index}`} block={block} canAnswer={canAnswer} onAnswer={onAnswer} />;
      if (block.type === "compact") {
        return <p key={index} className="claude-notice">Conversation compacted ({tokensLabel(block.before)} → {tokensLabel(block.after)} tokens).</p>;
      }
      if (block.type === "reset") return <p key={index} className="claude-notice">New conversation started: Claude no longer sees what came before.</p>;
      const line = resultLine(block);
      if (!line) return null;
      return <p key={index} className="claude-notice">{line}</p>;
    })}
  </>;
}
