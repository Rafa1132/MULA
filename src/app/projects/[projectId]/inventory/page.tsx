import type { Metadata } from "next";
import { WorkspaceInventoryPage } from "@/features/workspaces";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Mula · Inventory" };

// The saved-workspace library.
export default function Page() {
  return <div className={interTight.variable}><WorkspaceInventoryPage /></div>;
}
