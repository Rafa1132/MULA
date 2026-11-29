import type { Metadata } from "next";
import { InventoryPage } from "@/features/inventory";
import { ModeSwitch, WorkspaceInventoryPage } from "@/features/workspaces";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Mula · Inventory" };

// Claude Code mode shows the saved-workspace library; Hermes mode keeps the old inventory.
export default function Page() {
  return <div className={interTight.variable}><ModeSwitch claude={<WorkspaceInventoryPage />} hermes={<InventoryPage />} /></div>;
}
