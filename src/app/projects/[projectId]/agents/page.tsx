import type { Metadata } from "next";
import { TeamPage } from "@/features/team";
import { GoTo, ModeSwitch } from "@/features/workspaces";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Mula · My agents" };

// Hermes mode keeps the agent map (TeamPage). Claude Code mode has workspaces instead, so old links
// to My agents move on to them. The font class makes Inter Tight available to the agent list.
export default function Page() {
  return <div className={interTight.variable}><ModeSwitch claude={<GoTo path="/workspaces" />} hermes={<TeamPage />} /></div>;
}
