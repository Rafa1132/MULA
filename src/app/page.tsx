import type { Metadata } from "next";
import { Landing } from "@/features/landing";
import { getViewer } from "@/features/landing/services/viewer-server";

export const metadata: Metadata = { title: "MULA Demo" };

// Who is signed in is worked out here, on the server, so the page arrives with the right top bar
// and the login card or workspace button already in place.
export default async function Page() {
  return <Landing viewer={await getViewer()} />;
}
