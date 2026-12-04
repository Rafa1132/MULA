import type { Metadata } from "next";
import { DownloadPage } from "@/features/landing";

export const metadata: Metadata = { title: "Download · Mula" };

export default function Page() {
  return <DownloadPage />;
}
