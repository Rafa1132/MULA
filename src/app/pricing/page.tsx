import type { Metadata } from "next";
import { PricingPage } from "@/features/landing";
import { getViewer } from "@/features/landing/services/viewer-server";

export const metadata: Metadata = { title: "Pricing · Mula" };

export default async function Page() {
  return <PricingPage viewer={await getViewer()} />;
}
