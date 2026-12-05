import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { findShopEntry, ProductPage } from "@/features/landing";
import { getViewer } from "@/features/landing/services/viewer-server";

type Props = { params: Promise<{ id: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const entry = findShopEntry((await params).id);
  if (entry === undefined) return { title: "Not found · Mula" };
  return { title: `${entry.name} · Mula Catalogue` };
}

// One public product page per listed Catalogue entry (agents only for now); anything else is a 404.
export default async function Page({ params }: Props) {
  const entry = findShopEntry((await params).id);
  if (entry === undefined) notFound();
  return <ProductPage entry={entry} viewer={await getViewer()} />;
}
