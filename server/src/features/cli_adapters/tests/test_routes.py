"""The HTTP layer over the adapters, with the project check replaced by a fixed project and the
backend replaced by the stand-in CLI. No database, network or model."""

import json
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.main import app as _main_app  # first: the app import settles the features' import order  # noqa: F401
from src.features.cli_adapters import registry, service
from src.features.cli_adapters.adapter import RUNS, GenericAdapter
from src.features.cli_adapters.routes import router
from src.features.cli_adapters.tests.test_adapters import FAKE, make_backend
from src.features.workspaces.access import current_project

OWNER = {"id": "6d5c2141-efd5-40d9-8327-8f4dd8a1736f", "role": "owner", "username": "rafa"}
MEMBER = {**OWNER, "role": "member", "username": "guest"}
OTHER_PROJECT = {**OWNER, "id": "0e7d4b53-9d8a-4c8e-9a4e-3f3f4d1a2b11"}


class RouteTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        fake = self.root / "fake-cli"
        fake.write_text(f"#!{sys.executable}\n" + FAKE.read_text(encoding="utf-8").split("\n", 1)[1])
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.fake = str(fake)
        self.project = OWNER
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[current_project] = lambda: self.project
        self.app = app
        for patcher in (
            patch.object(service, "DATA_DIR", self.root),
            patch("src.features.cli_adapters.adapter.TERMINATE_GRACE_SECONDS", 0.3),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.use_adapter()
        self.addCleanup(RUNS.clear)

    def use_adapter(self, **changes):
        binary = changes.pop("binary", self.fake)
        adapter = GenericAdapter(make_backend(binary, name="fake", **changes))
        patcher = patch.dict(registry.ADAPTERS, {"fake": adapter}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def finished(self, client, run_id):
        for _ in range(100):
            view = client.get(f"/api/cli/runs/{run_id}").json()
            if view["status"] not in ("starting", "running"):
                return view
            time.sleep(0.1)
        self.fail("the run did not finish")

    def test_start_stream_and_view_a_run(self):
        with TestClient(self.app) as client:
            started = client.post("/api/cli/runs", json={"backend": "fake", "task": "hello there"})
            self.assertEqual(started.status_code, 201)
            run_id = started.json()["runId"]
            streamed = client.get(f"/api/cli/runs/{run_id}/events")
            self.assertEqual(streamed.headers["content-type"], "application/x-ndjson")
            events = [json.loads(line) for line in streamed.text.splitlines()]
            self.assertEqual(events[0], {"type": "status", "status": "running", "seq": 0})
            self.assertEqual(events[-1]["status"], "succeeded")
            view = client.get(f"/api/cli/runs/{run_id}").json()
            self.assertEqual(view["status"], "succeeded")
            self.assertEqual(json.loads(view["finalMessage"])["stdin"], "hello there")
            self.assertTrue(view["folder"].endswith(f"runs/{run_id}"))
            self.assertFalse(view["write"])

    def test_view_falls_back_to_the_record_on_disk(self):
        with TestClient(self.app) as client:
            run_id = client.post("/api/cli/runs", json={"backend": "fake", "task": "x"}).json()["runId"]
            live = self.finished(client, run_id)
            RUNS.clear()  # as if the server had restarted
            self.assertEqual(client.get(f"/api/cli/runs/{run_id}").json(), live)

    def test_write_needs_an_owner_and_is_recorded(self):
        with TestClient(self.app) as client:
            self.project = MEMBER
            refused = client.post("/api/cli/runs", json={"backend": "fake", "task": "edit", "allow_write": True})
            self.assertEqual(refused.status_code, 403)
            self.assertEqual(RUNS, {})
            self.project = OWNER
            accepted = client.post("/api/cli/runs", json={"backend": "fake", "task": "edit", "allow_write": True})
            run_id = accepted.json()["runId"]
            view = self.finished(client, run_id)
            self.assertTrue(view["write"])
            record = json.loads((Path(view["folder"]) / "run.json").read_text())
            self.assertEqual(record["approval"]["approved_by"], "rafa")

    def test_refusals_have_clear_statuses(self):
        with TestClient(self.app) as client:
            self.assertEqual(client.post("/api/cli/runs", json={"backend": "nope", "task": "x"}).status_code, 404)
            self.use_adapter(binary="not-installed-anywhere")
            self.assertEqual(client.post("/api/cli/runs", json={"backend": "fake", "task": "x"}).status_code, 409)
            self.assertEqual(client.post("/api/cli/runs", json={"backend": "fake", "task": ""}).status_code, 422)
            self.assertEqual(client.post("/api/cli/runs", json={"backend": "fake", "task": "x", "extra": 1}).status_code, 422)
            self.assertEqual(client.get("/api/cli/runs/not-a-run-id").status_code, 404)

    def test_another_projects_run_is_not_found(self):
        with TestClient(self.app) as client:
            run_id = client.post("/api/cli/runs", json={"backend": "fake", "task": "x"}).json()["runId"]
            self.finished(client, run_id)
            self.project = OTHER_PROJECT
            for path in (f"/api/cli/runs/{run_id}", f"/api/cli/runs/{run_id}/events"):
                self.assertEqual(client.get(path).status_code, 404)
            self.assertEqual(client.post(f"/api/cli/runs/{run_id}/cancel").status_code, 404)

    def test_cancel_over_http(self):
        self.use_adapter(read_only_args=("sleep",))
        with TestClient(self.app) as client:
            run_id = client.post("/api/cli/runs", json={"backend": "fake", "task": "long"}).json()["runId"]
            self.assertEqual(client.post(f"/api/cli/runs/{run_id}/cancel").status_code, 204)
            self.assertEqual(self.finished(client, run_id)["status"], "cancelled")

    def test_kill_switch_is_owner_only_and_blocks_runs(self):
        with TestClient(self.app) as client:
            self.project = MEMBER
            self.assertEqual(client.put("/api/cli/killswitch", json={"disabled": True}).status_code, 403)
            self.project = OWNER
            self.assertEqual(client.put("/api/cli/killswitch", json={"disabled": True}).json(), {"disabled": True, "cancelled": 0})
            blocked = client.post("/api/cli/runs", json={"backend": "fake", "task": "x"})
            self.assertEqual(blocked.status_code, 423)
            listing = client.get("/api/cli/backends").json()
            self.assertTrue(listing["disabled"])
            client.put("/api/cli/killswitch", json={"disabled": False})
            self.assertEqual(client.post("/api/cli/runs", json={"backend": "fake", "task": "x"}).status_code, 201)

    def test_backends_listing_reports_status(self):
        with TestClient(self.app) as client:
            listing = client.get("/api/cli/backends").json()
            self.assertFalse(listing["disabled"])
            self.assertEqual([item["name"] for item in listing["backends"]], ["fake"])
            self.assertEqual(listing["backends"][0]["label"], "Fake CLI")


if __name__ == "__main__":
    unittest.main()
