"""OAuth for the workspace MCP server, the way the Claude app or claude.ai connects: discovery from a
401, registration, the sign-in and approval page, then the code-for-token swap with PKCE."""
import base64
import hashlib
import re
import secrets
import unittest
from urllib.parse import parse_qs, urlsplit

from src.features.workspace_mcp.tests.test_workspace_mcp import SAMPLE, McpCase

REDIRECT = "https://claude.ai/api/mcp/auth_callback"
PASSWORD = "long-password-123"


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class OAuthCase(McpCase):
    def register(self, **extra):
        body = {"redirect_uris": [REDIRECT], "client_name": "Claude", "token_endpoint_auth_method": "none", **extra}
        return self.mcp.post("/oauth/register", json=body)

    def authorize(self, client_id, challenge, **extra):
        params = {"response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "code_challenge": challenge,
                  "code_challenge_method": "S256", "state": "xyz", "scope": "workspaces",
                  "resource": "http://127.0.0.1:8000/workspace-mcp/", **extra}
        return self.mcp.get("/oauth/authorize", params=params)

    def approval_id(self, page) -> str:
        return re.search(r"/oauth/approvals/([A-Za-z0-9_-]+)/sign-in", page.text).group(1)

    def approve(self, client_id, challenge, decision="approve"):
        """Goes through the page as the owner; returns the redirect's query."""
        approval = self.approval_id(self.authorize(client_id, challenge))
        chosen = self.mcp.post(f"/oauth/approvals/{approval}/sign-in", data={"username": "owner", "password": PASSWORD})
        self.assertIn("Test business", chosen.text)
        done = self.mcp.post(f"/oauth/approvals/{approval}/decide", data={"project_id": self.project["id"], "decision": decision},
                             follow_redirects=False)
        self.assertEqual(done.status_code, 303, done.text)
        location = done.headers["location"]
        self.assertTrue(location.startswith(REDIRECT + "?"), location)
        return {key: values[0] for key, values in parse_qs(urlsplit(location).query).items()}

    def token(self, **form):
        return self.mcp.post("/oauth/token", data=form)


class DiscoveryTests(OAuthCase):
    def test_a_401_points_to_the_sign_in_documents(self):
        response = self.mcp.post("/workspace-mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                 headers={"Accept": "application/json, text/event-stream"})
        self.assertEqual(response.status_code, 401)
        challenge = response.headers["www-authenticate"]
        self.assertIn('resource_metadata="http://127.0.0.1:8000/.well-known/oauth-protected-resource/workspace-mcp"', challenge)
        resource = self.mcp.get("/.well-known/oauth-protected-resource/workspace-mcp").json()
        self.assertEqual(resource["authorization_servers"], ["http://127.0.0.1:8000"])
        server = self.mcp.get("/.well-known/oauth-authorization-server").json()
        self.assertEqual(server["code_challenge_methods_supported"], ["S256"])
        self.assertEqual(server["token_endpoint"], "http://127.0.0.1:8000/oauth/token")

    def test_a_projects_address_points_to_its_own_resource_document(self):
        path = f"/workspace-mcp/{self.project['id']}/test-business-mcp"
        response = self.mcp.post(path, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                 headers={"Accept": "application/json, text/event-stream"})
        self.assertEqual(response.status_code, 401)
        expected = f"http://127.0.0.1:8000/.well-known/oauth-protected-resource{path}"
        self.assertIn(f'resource_metadata="{expected}"', response.headers["www-authenticate"])
        resource = self.mcp.get(f"/.well-known/oauth-protected-resource{path}").json()
        self.assertEqual(resource["resource"], "http://127.0.0.1:8000" + path)
        self.assertEqual(self.mcp.get(f"/.well-known/oauth-authorization-server{path}").status_code, 200)
        self.assertEqual(self.mcp.get("/.well-known/oauth-protected-resource/workspace-mcp/nope/x").status_code, 404)

    def test_clients_find_it_without_the_trailing_slash_or_at_path_suffixed_addresses(self):
        response = self.mcp.post("/workspace-mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                                 headers={"Accept": "application/json, text/event-stream"}, follow_redirects=False)
        self.assertEqual(response.status_code, 401, "served directly, not redirected")
        self.assertIn("resource_metadata=", response.headers["www-authenticate"])
        for path in ("/.well-known/oauth-authorization-server/workspace-mcp", "/.well-known/openid-configuration",
                     "/.well-known/oauth-protected-resource"):
            self.assertEqual(self.mcp.get(path).status_code, 200, path)


class FlowTests(OAuthCase):
    def test_the_whole_flow_gives_an_agent_key_for_the_chosen_project(self):
        self.add_sample()
        client = self.register().json()
        self.assertNotIn("client_secret", client, "a public client gets no secret")
        verifier, challenge = pkce()
        redirect = self.approve(client["client_id"], challenge)
        self.assertEqual((redirect["state"], redirect["iss"]), ("xyz", "http://127.0.0.1:8000"))
        tokens = self.token(grant_type="authorization_code", code=redirect["code"], redirect_uri=REDIRECT,
                            client_id=client["client_id"], code_verifier=verifier)
        self.assertEqual(tokens.status_code, 200, tokens.text)
        access = tokens.json()["access_token"]
        self.assertTrue(access.startswith("mula_agent_"))
        self.assertEqual(self.ok("list_workspaces", key=access, project="")["workspaces"][0]["name"], SAMPLE)
        listed = self.client.get("/api/project/agent-connections").json()["connections"]
        self.assertEqual([connection["label"] for connection in listed], ["Claude"], "it is disconnected like any agent")
        again = self.token(grant_type="authorization_code", code=redirect["code"], redirect_uri=REDIRECT,
                           client_id=client["client_id"], code_verifier=verifier)
        self.assertEqual(again.json()["error"], "invalid_grant", "a code works once")

    def test_the_pkce_verifier_and_redirect_must_match(self):
        client = self.register().json()
        verifier, challenge = pkce()
        code = self.approve(client["client_id"], challenge)["code"]
        wrong = self.token(grant_type="authorization_code", code=code, redirect_uri=REDIRECT, client_id=client["client_id"],
                           code_verifier=pkce()[0])
        self.assertEqual((wrong.status_code, wrong.json()["error"]), (400, "invalid_grant"))

    def test_allow_sent_twice_says_it_already_went_through(self):
        client = self.register().json()
        approval = self.approval_id(self.authorize(client["client_id"], pkce()[1]))
        self.mcp.post(f"/oauth/approvals/{approval}/sign-in", data={"username": "owner", "password": PASSWORD})
        form = {"project_id": self.project["id"], "decision": "approve"}
        self.assertEqual(self.mcp.post(f"/oauth/approvals/{approval}/decide", data=form, follow_redirects=False).status_code, 303)
        again = self.mcp.post(f"/oauth/approvals/{approval}/decide", data=form, follow_redirects=False)
        self.assertEqual(again.status_code, 200)
        self.assertIn("Already approved", again.text)
        self.assertNotIn("code=", again.text, "no second code")
        self.assertIn("expired", self.mcp.post("/oauth/approvals/never-made/decide", data=form).text)

    def test_a_wrong_password_stays_on_the_page(self):
        client = self.register().json()
        approval = self.approval_id(self.authorize(client["client_id"], pkce()[1]))
        page = self.mcp.post(f"/oauth/approvals/{approval}/sign-in", data={"username": "owner", "password": "wrong-password"})
        self.assertIn("Incorrect username or password", page.text)
        refused = self.mcp.post(f"/oauth/approvals/{approval}/decide", data={"project_id": self.project["id"], "decision": "approve"},
                                follow_redirects=False)
        self.assertNotEqual(refused.status_code, 303, "no code without signing in")

    def test_cancel_sends_access_denied(self):
        client = self.register().json()
        redirect = self.approve(client["client_id"], pkce()[1], decision="deny")
        self.assertEqual(redirect["error"], "access_denied")
        self.assertNotIn("code", redirect)

    def test_a_confidential_client_must_send_its_secret(self):
        client = self.register(token_endpoint_auth_method="client_secret_basic").json()
        verifier, challenge = pkce()
        code = self.approve(client["client_id"], challenge)["code"]
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT, "code_verifier": verifier}
        self.assertEqual(self.token(client_id=client["client_id"], **form).status_code, 401)
        basic = base64.b64encode(f"{client['client_id']}:{client['client_secret']}".encode()).decode()
        ok = self.mcp.post("/oauth/token", data=form, headers={"Authorization": f"Basic {basic}"})
        self.assertEqual(ok.status_code, 200, ok.text)


class ProjectAddressFlowTests(OAuthCase):
    def resource(self, project_id):
        return f"http://127.0.0.1:8000/workspace-mcp/{project_id}/test-business-mcp"

    def test_a_connector_for_a_projects_address_only_offers_that_project(self):
        self.add_sample()
        client = self.register().json()
        verifier, challenge = pkce()
        page = self.authorize(client["client_id"], challenge, resource=self.resource(self.project["id"]))
        approval = self.approval_id(page)
        chosen = self.mcp.post(f"/oauth/approvals/{approval}/sign-in", data={"username": "owner", "password": PASSWORD})
        self.assertEqual(chosen.text.count("<option"), 1)
        wrong = self.mcp.post(f"/oauth/approvals/{approval}/decide",
                              data={"project_id": "00000000-0000-0000-0000-000000000000", "decision": "approve"}, follow_redirects=False)
        self.assertEqual(wrong.status_code, 403)
        done = self.mcp.post(f"/oauth/approvals/{approval}/decide", data={"project_id": self.project["id"], "decision": "approve"},
                             follow_redirects=False)
        code = parse_qs(urlsplit(done.headers["location"]).query)["code"][0]
        tokens = self.token(grant_type="authorization_code", code=code, redirect_uri=REDIRECT, client_id=client["client_id"],
                            code_verifier=verifier)
        self.assertEqual(tokens.status_code, 200, tokens.text)

    def test_an_unknown_project_or_another_server_is_refused(self):
        client = self.register().json()
        unknown = self.authorize(client["client_id"], pkce()[1], resource=self.resource("00000000-0000-0000-0000-000000000000"))
        self.assertIn("wasn&#x27;t found", unknown.text)
        other = self.authorize(client["client_id"], pkce()[1], resource="https://evil.example/workspace-mcp/")
        self.assertIn("different server", other.text)

    def test_someone_off_the_project_cant_approve_its_address(self):
        _, mine = self.switch_to_new_account("stranger", self.client)
        client = self.register().json()
        approval = self.approval_id(self.authorize(client["client_id"], pkce()[1], resource=self.resource(self.project["id"])))
        page = self.mcp.post(f"/oauth/approvals/{approval}/sign-in", data={"username": "stranger", "password": PASSWORD})
        self.assertEqual(page.status_code, 403)
        self.assertIn("aren&#x27;t on", page.text)


class RefusalTests(OAuthCase):
    def test_an_app_asking_for_refresh_tokens_too_still_registers(self):
        response = self.register(grant_types=["authorization_code", "refresh_token"], response_types=["code"],
                                 token_endpoint_auth_method="client_secret_post", scope="workspaces")
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["grant_types"], ["authorization_code"], "the reply says what it got")
        self.assertEqual(self.register(grant_types=["client_credentials"]).status_code, 400)

    def test_an_app_registering_without_a_redirect_address_is_held_to_its_first_one(self):
        """Google's connectors register with no redirect_uris and send a 2,000-character state."""
        google = "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-905bd694"
        response = self.mcp.post("/oauth/register", json={"client_name": "Gemini", "token_endpoint_auth_method": "none"})
        self.assertEqual(response.status_code, 201, response.text)
        client_id = response.json()["client_id"]
        verifier, challenge = pkce()
        page = self.authorize(client_id, challenge, redirect_uri=google, state="s" * 2000)
        self.assertEqual(page.status_code, 200, page.text)
        self.assertIn("oauth-redirect.googleusercontent.com", page.text, "the page says where Allow goes")
        other = self.authorize(client_id, pkce()[1], redirect_uri="https://evil.example/cb")
        self.assertEqual(other.status_code, 400, "the first address is now the only one")
        fresh = self.mcp.post("/oauth/register", json={"client_name": "x", "token_endpoint_auth_method": "none"}).json()
        self.assertEqual(self.authorize(fresh["client_id"], pkce()[1], redirect_uri="javascript:alert(1)").status_code, 400)

    def test_registration_checks_redirect_addresses(self):
        for bad in (["http://evil.example/cb"], ["https://x.example/cb#frag"], ["javascript:alert(1)"], ["https://x.example/cb"] * 21):
            self.assertEqual(self.register(redirect_uris=bad).status_code, 400, bad)
        self.assertEqual(self.register(redirect_uris=["http://localhost:33418/callback"]).status_code, 201)
        # Desktop apps return to their own scheme (Cursor, VS Code, reverse-domain native apps).
        for app in ("cursor://anysphere.cursor-retrieval/oauth/callback", "vscode://vscode.github-authentication/did-authenticate",
                    "com.example.agent:/oauth2redirect", "https://chatgpt.com/connector_platform_oauth_redirect"):
            self.assertEqual(self.register(redirect_uris=[app]).status_code, 201, app)
        for bad in ("data:text/html,hi", "file:///etc/passwd", "vbscript:x", "JavaScript:alert(1)", "https:///nohost"):
            self.assertEqual(self.register(redirect_uris=[bad]).status_code, 400, bad)

    def test_the_page_never_redirects_to_an_unregistered_address(self):
        client = self.register().json()
        page = self.authorize(client["client_id"], pkce()[1], redirect_uri="https://evil.example/cb")
        self.assertEqual(page.status_code, 400)
        self.assertIn("redirect address it didn&#x27;t register", page.text)
        self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
        self.assertEqual(self.authorize("nope", pkce()[1]).status_code, 400)
        self.assertIn("PKCE", self.authorize(client["client_id"], "short").text)

    def test_names_are_escaped_on_the_page(self):
        client = self.register(client_name="<script>alert(1)</script>").json()
        page = self.authorize(client["client_id"], pkce()[1])
        self.assertNotIn("<script>", page.text)
        self.assertIn("&lt;script&gt;", page.text)


if __name__ == "__main__":
    unittest.main()
