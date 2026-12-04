import type { Metadata } from "next";
import { ShopPage } from "@/features/landing";

export const metadata: Metadata = { title: "Catalogue · Mula" };

// The public Catalogue, open without signing in. /catalogue itself stays the old in-app link to a
// project's catalogue.
export default function Page() {
  return <ShopPage />;
}
