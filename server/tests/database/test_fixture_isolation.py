"""The test fixtures must keep every per-project file out of the developer's real .runtime.

A regression here once left a project folder in .runtime/workspaces for every test that opened
one, about 54 per run, because cli_adapters.service imports DATA_DIR by value.
"""
import unittest

from src.common.paths import PROJECT_ROOT
from src.features.claude_code import service as claude_service
from src.features.cli_adapters import service as cli_service
from src.features.memory import store
from tests.support.account_fixture import AccountFixture


class FixtureIsolationTests(AccountFixture, unittest.TestCase):
    def test_project_folders_land_in_the_test_data_dir(self):
        folder = claude_service.private_folder(self.project["id"])
        self.assertTrue(folder.is_relative_to(self.data_dir.resolve()), folder)

    def test_no_data_dir_points_at_the_real_runtime(self):
        real_runtime = (PROJECT_ROOT / ".runtime").resolve()
        for module in (store, cli_service):
            with self.subTest(module=module.__name__):
                self.assertFalse(module.DATA_DIR.resolve().is_relative_to(real_runtime))


if __name__ == "__main__":
    unittest.main()
