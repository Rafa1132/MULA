import type { Metadata } from "next";
import { ChatPage } from "@/features/chats";

export const metadata: Metadata = { title: "Chat · Mula" };

export default function Page() {
  return <ChatPage />;
}
