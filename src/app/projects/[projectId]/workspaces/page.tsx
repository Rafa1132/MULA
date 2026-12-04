import type { Metadata } from "next";
import { WorkspacesPage } from "@/features/workspaces";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Mula · Agents" };

// The project's ICM workspaces.
export default function Page() {
  return <div className={interTight.variable}><WorkspacesPage /></div>;
}
