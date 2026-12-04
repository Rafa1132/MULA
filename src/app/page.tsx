import type { Metadata } from "next";
import { Landing } from "@/features/landing";

export const metadata: Metadata = { title: "MULA Demo" };

export default function Page() {
  return <Landing />;
}
