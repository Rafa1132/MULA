import type { Metadata } from "next";
import { WorkspaceDetailPage } from "@/features/workspaces";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Mula · Agent" };

export default function Page() {
  return <div className={interTight.variable}><WorkspaceDetailPage /></div>;
}
