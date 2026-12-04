import type { Metadata } from "next";
import { PricingPage } from "@/features/landing";

export const metadata: Metadata = { title: "Pricing · Mula" };

export default function Page() {
  return <PricingPage />;
}
