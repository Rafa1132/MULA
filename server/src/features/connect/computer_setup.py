"""One-click Connect (Settings → Coding agents → Connect): a computer's Mula Connect links the Claude or
ChatGPT login it is signed in to and gets one MCP key per project, which it adds to Claude Code or Codex
itself (scripts/mula_connect.py --setup). Nobody makes or pastes a key.

Runs as the computer's key (a `mula_connect_…` bearer): that key already acts as its person, so handing
it the person's own MCP keys widens nothing. Pressing Connect again replaces this computer's earlier
automatic keys instead of piling up new ones.
"""

from fastapi import HTTPException

from ...common.database import database
from ..workspaces import service as workspaces
from . import jobs, keys, linking

# What each agent's MCP key is called; linking.agent_for_client reads the agent back from this name.
CLIENT_NAMES = {"claude": "Claude Code", "codex": "Codex"}
SHORT_ID = 4


def mcp_routes():
    """The workspace MCP server's naming and addresses. Imported when first used: that package loads
    the project access checks, which load this package, so a top-level import would be circular."""
    from ..workspace_mcp import routes
    return routes


def automatic_label(agent: str, computer: str) -> str:
    """"Claude Code · laptop": the agent's app, then the computer it was made for."""
    return keys.clean_label(f"{CLIENT_NAMES[agent]} · {computer}"[:keys.LABEL_LIMIT])


def computer_label(key_id: str) -> str:
    with database() as db:
        row = db.execute("SELECT label FROM connect_keys WHERE id = %s", (key_id,)).fetchone()
    if row is None:
        return "this computer"
    return row["label"]


def replace_automatic_key(account_id: str, project_id: str, label: str) -> str:
    """Revokes this computer's earlier key of the same name for the project, then makes a new one."""
    with database() as db:
        db.execute("""UPDATE connect_keys SET revoked_at = now() WHERE account_id = %s AND project_id = %s
                      AND purpose = %s AND label = %s AND revoked_at IS NULL""",
                   (account_id, project_id, keys.AGENT, label))
    _, secret = keys.create_agent_key(account_id, project_id, label)
    return secret


def server_names(projects: list[dict]) -> dict[str, str]:
    """Each project's MCP server name. Two projects with the same name get a short id added, because
    Claude Code and Codex keep one server per name."""
    names = {project["id"]: mcp_routes().mcp_name(project) for project in projects}
    counts: dict[str, int] = {}
    for name in names.values():
        counts[name] = counts.get(name, 0) + 1
    for project_id, name in names.items():
        if counts[name] > 1:
            names[project_id] = f"{name}-{project_id[:SHORT_ID]}"
    return names


def link_status(account_id: str, agent: str, report: dict) -> dict:
    """Links `agent` from this computer's report if it isn't yet. Returns {linked, login, problem}."""
    if not linking.is_linked(account_id, agent):
        try:
            linking.link(account_id, agent, True, report)
        except HTTPException as error:
            return {"linked": False, "login": None, "problem": str(error.detail)}
    problem = linking.same_login_problem(account_id, agent, report)
    login = None
    row = linking.linked(account_id).get(agent)
    if row is not None:
        login = row["label"]
    return {"linked": problem is None, "login": login, "problem": problem}


def set_up(account: dict, agents: list[str], report: dict) -> dict:
    """Links each agent and returns the MCP servers to add for it: one per project the person is on."""
    jobs.helper_for(account["id"]).identities = report
    computer = computer_label(account["key_id"])
    projects = workspaces.projects_for(account["id"])
    names = server_names(projects)
    statuses: dict[str, dict] = {}
    servers: list[dict] = []
    for agent in agents:
        linking.require_agent(agent)
        status = link_status(account["id"], agent, report)
        statuses[agent] = status
        if not status["linked"]:
            continue
        label = automatic_label(agent, computer)
        for project in projects:
            secret = replace_automatic_key(account["id"], project["id"], label)
            servers.append({"project_id": project["id"], "project": project["display_name"],
                            "name": names[project["id"]], "url": mcp_routes().server_url(project),
                            "agent": agent, "secret": secret})
    return {"agents": statuses, "servers": servers}
