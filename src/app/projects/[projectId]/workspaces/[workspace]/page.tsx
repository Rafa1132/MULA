import type { Metadata } from "next";
import { WorkspaceDetailPage } from "@/features/workspaces";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Mula · Workspace" };

export default function Page() {
  return <div className={interTight.variable}><WorkspaceDetailPage /></div>;
}
