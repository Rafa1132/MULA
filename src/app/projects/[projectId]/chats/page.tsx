import type { Metadata } from "next";
import { ChatsPage } from "@/features/chats";
import { interTight } from "@/common/styles/fonts";

export const metadata: Metadata = { title: "Chats · Mula" };

export default function Page() {
  return <div className={interTight.variable}><ChatsPage /></div>;
}
