import type { Metadata } from "next";
import { CatalogueInfoPage } from "@/features/landing";

export const metadata: Metadata = { title: "Catalogue · Mula" };

// The public Catalogue page. /catalogue itself stays the old in-app link to a project's catalogue.
export default function Page() {
  return <CatalogueInfoPage />;
}
