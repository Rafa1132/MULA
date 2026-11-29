import type { Metadata } from "next";
import { GoTo, ModeSwitch, WorkspacesPage } from "@/features/workspaces";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Mula · Workspaces" };

// Claude Code mode shows the project's ICM workspaces; Hermes mode has none and shows My agents.
export default function Page() {
  return <div className={interTight.variable}><ModeSwitch claude={<WorkspacesPage />} hermes={<GoTo path="/agents" />} /></div>;
}
