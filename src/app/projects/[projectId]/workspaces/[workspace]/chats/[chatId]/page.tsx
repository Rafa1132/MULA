import { Suspense } from "react";
import type { Metadata } from "next";
import { WorkspaceChatPage } from "@/features/workspaces";

export const metadata: Metadata = { title: "Chat · Mula" };

// The page reads ?build=1, so it renders inside Suspense (Next requires it for search params).
export default function Page() {
  return <Suspense><WorkspaceChatPage /></Suspense>;
}
