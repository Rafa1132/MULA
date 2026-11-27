"use client";

import { useParams } from "next/navigation";
import { ProjectChat } from "@/features/project";

/** /projects/<id>/chats/<chatId>: one chat, or the draft for "new". */
export default function ChatPage() {
  const params = useParams<{ chatId?: string }>();
  return <ProjectChat chatId={params?.chatId} />;
}
