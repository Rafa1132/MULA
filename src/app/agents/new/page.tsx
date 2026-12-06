import type { Metadata } from "next";
import { AgentConfigPage } from "@/features/agent-builder";

export const metadata: Metadata = { title: "New agent · Mula" };

// "Create new": a blank agent configuration page. Outside any project: it is saved to the account's agents.
export default function Page() {
  return <AgentConfigPage name={null} />;
}
