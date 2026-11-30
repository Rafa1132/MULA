import { OpenFirstProject } from "@/features/workspace";

// The Team page lives inside a project (/projects/<id>/team); this address opens the first project's.
// (It used to send people to My agents, from when "My team" meant the agent map.)
export default function Page() {
  return <OpenFirstProject path="/team" />;
}
