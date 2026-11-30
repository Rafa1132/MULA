import type { Metadata } from "next";
import { TeamMembersPage } from "@/features/workspace";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Mula · Team" };

export default function Page() {
  return <div className={interTight.variable}><TeamMembersPage /></div>;
}
