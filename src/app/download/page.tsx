import type { Metadata } from "next";
import { DownloadPage } from "@/features/landing";
import { getViewer } from "@/features/landing/services/viewer-server";

export const metadata: Metadata = { title: "Download · Mula" };

export default async function Page() {
  return <DownloadPage viewer={await getViewer()} />;
}
