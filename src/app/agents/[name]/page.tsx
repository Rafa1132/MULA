import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { AgentConfigPage } from "@/features/agent-builder";
import { AGENT_NAME } from "@/features/agent-builder/services/draft";

export const metadata: Metadata = { title: "Agent · Mula" };

type Props = { params: Promise<{ name: string }> };

// A saved agent's configuration page. Outside any project: the agent belongs to the account.
export default async function Page({ params }: Props) {
  const { name } = await params;
  if (!AGENT_NAME.test(name)) notFound();
  return <AgentConfigPage name={name} />;
}
