import { GoTo } from "@/features/workspaces";

// My agents was removed with the Mula runtime (2026-12-03); old links move on to the workspaces.
export default function Page() {
  return <GoTo path="/workspaces" />;
}
