import type { Issue, StageStatus } from "../types";
import { progressLabel, stageLabel } from "../services/workspaces";

/** A run's stages in order, each marked done (its output/ has files) or not yet. */
export function StageStrip({ stages }: { stages: StageStatus[] }) {
  if (stages.length === 0) return null;
  return <div className="ws-strip">
    <ol aria-label="Stages">
      {stages.map((stage) => {
        let mark = "…";
        let className = "ws-stage";
        if (stage.complete) {
          mark = "✓";
          className += " ws-stage-done";
        }
        return <li key={stage.stage} className={className} title={stage.files.join(", ")}>
          <span aria-hidden="true">{mark}</span> {stageLabel(stage.stage)}
        </li>;
      })}
    </ol>
    <span className="ws-strip-label">{progressLabel(stages)}</span>
  </div>;
}

/** What the validator found, problems first. */
export function IssueList({ issues }: { issues: Issue[] }) {
  if (issues.length === 0) return null;
  const ordered = [...issues.filter((issue) => issue.level === "error"), ...issues.filter((issue) => issue.level === "warning")];
  return <ul className="ws-issues">
    {ordered.map((issue, index) => {
      let label = "Warning";
      if (issue.level === "error") label = "Problem";
      return <li key={`${issue.path}-${issue.check}-${index}`} className={`ws-issue ws-issue-${issue.level}`}>
        <strong>{label}</strong> <code>{issue.path}</code> {issue.message}
      </li>;
    })}
  </ul>;
}
