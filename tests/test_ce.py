"""Hermetic tests for the `ce` CLI.

Run with: python3 -m unittest discover -s tests -v
No Docker, msb, network or ~/.config/ce access.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import types
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LOADER = SourceFileLoader("ce_cli", str(ROOT / "ce"))
SPEC = importlib.util.spec_from_loader("ce_cli", LOADER)
assert SPEC is not None
ce = importlib.util.module_from_spec(SPEC)
sys.modules["ce_cli"] = ce
LOADER.exec_module(ce)

VALID_RECIPE = """\
spec_version: 1
name: demo
version: 0.1.0
base: ubuntu:24.04
"""

DEBUG_SECRET = "sk-FAKE-LOGIN-VALUE-do-not-leak-42"


def completed(cmd: list[str], code: int = 0, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(cmd, code, out, err)


class RecipeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ce-tests-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self._counter = 0

    def write_recipe(self, text: str, name: str | None = None) -> Path:
        self._counter += 1
        path = self.tmp / (name or f"recipe-{self._counter}.yaml")
        path.write_text(text, encoding="utf-8")
        return path


class LoadRecipeTests(RecipeTestCase):
    def test_accepts_shipped_recipes(self) -> None:
        for name in ("development", "frontend"):
            recipe = ce.load_recipe(ROOT / "recipes" / f"{name}.yaml")
            self.assertEqual(recipe["name"], name)
            self.assertIn("@sha256:", recipe["base"])
            self.assertEqual(recipe["mode"], "rw")
            self.assertEqual(recipe["agent"]["harness"], "opencode")

    def test_rejects_invalid_spec_version(self) -> None:
        path = self.write_recipe(VALID_RECIPE.replace("spec_version: 1", "spec_version: 2"))
        with self.assertRaisesRegex(ce.CeError, "spec_version"):
            ce.load_recipe(path)

    def test_rejects_invalid_name(self) -> None:
        path = self.write_recipe(VALID_RECIPE.replace("name: demo", "name: Bad Name"))
        with self.assertRaisesRegex(ce.CeError, "invalid name"):
            ce.load_recipe(path)

    def test_rejects_missing_or_invalid_base(self) -> None:
        path = self.write_recipe(VALID_RECIPE.replace("base: ubuntu:24.04", 'base: ""'))
        with self.assertRaisesRegex(ce.CeError, "base"):
            ce.load_recipe(path)

        path = self.write_recipe(VALID_RECIPE.replace("base: ubuntu:24.04", "base: [ubuntu]"))
        with self.assertRaisesRegex(ce.CeError, "base"):
            ce.load_recipe(path)

    def test_rejects_invalid_workspace_mode(self) -> None:
        text = VALID_RECIPE + "\nworkspace:\n  mode: rx\n"
        with self.assertRaisesRegex(ce.CeError, "workspace.mode"):
            ce.load_recipe(self.write_recipe(text))

    def test_rejects_invalid_network_policy(self) -> None:
        text = VALID_RECIPE + "\nlimits:\n  network: sometimes\n"
        with self.assertRaisesRegex(ce.CeError, "limits.network"):
            ce.load_recipe(self.write_recipe(text))

    def test_rejects_allowlist_without_hosts(self) -> None:
        text = VALID_RECIPE + "\nlimits:\n  network: allowlist\n"
        with self.assertRaisesRegex(ce.CeError, "network_allow"):
            ce.load_recipe(self.write_recipe(text))


class InstallsHashTests(unittest.TestCase):
    def setUp(self) -> None:
        self.recipe = ce.load_recipe(ROOT / "recipes" / "development.yaml")
        self.agent = self.recipe["agent"]

    def digest(self, **changes: object) -> str:
        base = changes.get("base", self.recipe["base"])
        packages = changes.get("packages", self.recipe["packages"])
        agent = changes.get("agent", self.agent)
        build = changes.get("build", self.recipe["build"])
        return ce.installs_hash(base, packages, agent, build)  # type: ignore[arg-type]

    def test_stable_for_identical_inputs(self) -> None:
        self.assertEqual(self.digest(), self.digest())

    def test_changes_with_base(self) -> None:
        self.assertNotEqual(self.digest(), self.digest(base="ubuntu:24.04"))

    def test_changes_with_packages(self) -> None:
        packages = list(self.recipe["packages"]) + ["jq"]
        self.assertNotEqual(self.digest(), self.digest(packages=packages))

    def test_changes_with_build(self) -> None:
        self.assertNotEqual(self.digest(), self.digest(build=["echo build"]))

    def test_changes_with_agent(self) -> None:
        agent = dict(self.agent, version="9.9.9")
        self.assertNotEqual(self.digest(), self.digest(agent=agent))


class ManifestTests(RecipeTestCase):
    def test_never_contains_login_value(self) -> None:
        recipe = ce.load_recipe(self.write_recipe(VALID_RECIPE))
        installs = {
            "hash": "a" * 64,
            "image": "ce/installs:aaaaaaaaaaaaaaaa",
            "base": recipe["base"],
            "packages": recipe["packages"],
        }
        logins = [
            {
                "name": "opencode-go",
                "env": "OPENCODE_API_KEY",
                "hosts": ["opencode.ai"],
                "value": DEBUG_SECRET,
            }
        ]
        manifest = ce.build_manifest(recipe, installs, [], None, [], logins)
        serialized = json.dumps(manifest)
        self.assertNotIn(DEBUG_SECRET, serialized)
        self.assertEqual(
            manifest["logins"],
            [{"name": "opencode-go", "env": "OPENCODE_API_KEY", "hosts": ["opencode.ai"]}],
        )


def make_layer(source: str, precedence: int, content: str) -> dict[str, object]:
    return {
        "source": source,
        "precedence": precedence,
        "guest": f"/root/ce/context/{source}.md",
        "content": content,
        "payload": (content + "\n").encode("utf-8"),
        "files": [],
        "sha256": ce.sha256_text(content + "\n"),
        "bytes": len((content + "\n").encode("utf-8")),
    }


class RenderAgentsMdTests(RecipeTestCase):
    def recipe(self, mode: str) -> dict[str, object]:
        recipe = dict(ce.load_recipe(self.write_recipe(VALID_RECIPE)))
        recipe["mode"] = mode
        recipe["workspace_dirs"] = []
        return recipe

    def layers(self) -> list[dict[str, object]]:
        return [
            make_layer("user", 0, "user preferences content"),
            make_layer("role", 1, "role rules content"),
            make_layer("project", 2, "project context content"),
        ]

    def test_lists_layers_by_precedence(self) -> None:
        text = ce.render_agents_md(self.recipe("rw"), self.layers())
        self.assertLess(text.index("## Context precedence"), text.index("**user**"))
        self.assertLess(text.index("**user**"), text.index("**role**"))
        self.assertLess(text.index("**role**"), text.index("**project**"))

    def test_workspace_mode_is_rendered(self) -> None:
        ro = ce.render_agents_md(self.recipe("ro"), self.layers())
        rw = ce.render_agents_md(self.recipe("rw"), self.layers())
        self.assertIn("`/root/projects` (ro)", ro)
        self.assertIn("`/root/projects` (rw)", rw)

    def test_role_content_is_inlined_and_still_referenced(self) -> None:
        text = ce.render_agents_md(self.recipe("rw"), self.layers())
        self.assertIn("## Role rules", text)
        self.assertIn("role rules content", text)
        self.assertIn("/root/ce/context/role.md", text)

    def test_project_layer_is_referenced_not_inlined(self) -> None:
        text = ce.render_agents_md(self.recipe("rw"), self.layers())
        self.assertIn("## Project context", text)
        self.assertIn("/root/ce/context/project.md", text)
        self.assertNotIn("project context content", text)


class DestroyAndRmTests(RecipeTestCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(ce, "SESSION_CACHE", self.tmp / "sessions")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_rm(self, names: list[str], *, all_: bool = False) -> tuple[int, str]:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = ce.cmd_rm(types.SimpleNamespace(names=list(names), all=all_))
        return code, stderr.getvalue()

    def test_removed_returns_zero(self) -> None:
        def fake(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            return completed(cmd, 0)

        with mock.patch.object(ce, "run", side_effect=fake):
            code, err = self.run_rm(["ce-demo-000000"])
        self.assertEqual(code, 0)
        self.assertIn("removed: ce-demo-000000", err)

    def test_absent_returns_one_and_says_not_found(self) -> None:
        def fake(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            return completed(cmd, 1, err="sandbox not found")

        with mock.patch.object(ce, "run", side_effect=fake):
            code, err = self.run_rm(["ce-doesnotexist-000000"])
        self.assertEqual(code, 1)
        self.assertIn("not found: ce-doesnotexist-000000", err)
        self.assertNotIn("removed:", err)

    def test_failed_removal_returns_one(self) -> None:
        def fake(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            return completed(cmd, 1, err="still running")

        with mock.patch.object(ce, "run", side_effect=fake):
            code, err = self.run_rm(["ce-demo-000000"])
        self.assertEqual(code, 1)
        self.assertIn("warning: cannot remove ce-demo-000000", err)

    def test_all_with_nothing_to_do_returns_zero(self) -> None:
        with mock.patch.object(ce, "ce_sandboxes", return_value=[]):
            code, err = self.run_rm([], all_=True)
        self.assertEqual(code, 0)
        self.assertIn("no ce-* sandboxes found", err)


class CachedInstallsTests(RecipeTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.recipe = ce.load_recipe(ROOT / "recipes" / "development.yaml")
        patcher = mock.patch.object(ce, "CACHE_DIR", self.tmp / "cache")
        patcher.start()
        self.addCleanup(patcher.stop)

    def marker_paths(self) -> tuple[str, str, Path]:
        return ce.installs_cache_paths(self.recipe, self.recipe["base"])

    def test_cached_pinned_base_makes_no_docker_calls(self) -> None:
        digest, image, marker = self.marker_paths()
        marker.parent.mkdir(parents=True)
        marker.write_text(
            json.dumps({"hash": digest, "image": image, "base": self.recipe["base"]}),
            encoding="utf-8",
        )
        calls: list[list[str]] = []

        def fake(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            calls.append(list(cmd))
            if cmd and cmd[0] == "docker":
                raise AssertionError(f"docker must not be called: {cmd}")
            if cmd[:3] == ["msb", "image", "inspect"]:
                return completed(cmd, 0)
            raise AssertionError(f"unexpected call: {cmd}")

        with mock.patch.object(ce, "run", side_effect=fake):
            installs = ce.ensure_installs(self.recipe, no_build=True)

        self.assertEqual(installs["hash"], digest)
        self.assertEqual(installs["image"], image)
        self.assertTrue(calls)
        self.assertTrue(all(call[0] == "msb" for call in calls))
        self.assertFalse(any(call[:2] == ["docker", "info"] for call in calls))
        self.assertFalse(any(call[:3] == ["docker", "image", "inspect"] for call in calls))

    def test_uncached_pinned_base_fails_before_docker(self) -> None:
        calls: list[list[str]] = []

        def fake(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            calls.append(list(cmd))
            if cmd and cmd[0] == "docker":
                raise AssertionError(f"docker must not be called: {cmd}")
            return completed(cmd, 1, err="not found")

        with mock.patch.object(ce, "run", side_effect=fake):
            with self.assertRaisesRegex(ce.CeError, "not cached"):
                ce.ensure_installs(self.recipe, no_build=True)
        self.assertFalse(any(call and call[0] == "docker" for call in calls))


class RecipesListingTests(RecipeTestCase):
    def test_invalid_recipe_warns_but_does_not_hide_valid_ones(self) -> None:
        good = self.write_recipe(VALID_RECIPE, "good.yaml")
        bad = self.write_recipe(VALID_RECIPE.replace("spec_version: 1", "spec_version: 3"), "bad.yaml")
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(ce, "list_recipes", return_value=[("good", good), ("bad", bad)]):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = ce.cmd_recipes(types.SimpleNamespace())
        self.assertEqual(code, 0)
        self.assertIn("good", stdout.getvalue())
        self.assertNotIn("bad", stdout.getvalue())
        self.assertIn("warning: skipping invalid recipe", stderr.getvalue())
        self.assertIn(str(bad), stderr.getvalue())


class NewFromRoleTests(RecipeTestCase):
    def new_args(self, name: str, directory: Path, source: Path) -> types.SimpleNamespace:
        return types.SimpleNamespace(
            name=name,
            dir=str(directory),
            copy_from=str(source),
            description=None,
            force=False,
            yes=True,
        )

    def run_new(self, args: types.SimpleNamespace) -> tuple[int, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = ce.cmd_new(args)
        return code, stderr.getvalue()

    def test_copies_roles_directory(self) -> None:
        source = self.write_recipe(VALID_RECIPE, "source.yaml")
        role_file = self.tmp / "roles" / "demo" / "AGENTS.md"
        role_file.parent.mkdir(parents=True)
        role_file.write_text("# Role\n\nKeep tests green.\n", encoding="utf-8")
        destination = self.tmp / "dest"

        code, err = self.run_new(self.new_args("copy", destination, source))

        self.assertEqual(code, 0)
        copied = destination / "roles" / "copy" / "AGENTS.md"
        self.assertTrue(copied.is_file())
        self.assertIn("Keep tests green.", copied.read_text(encoding="utf-8"))
        self.assertIn("role rules:", err)

    def test_copies_legacy_role_directory(self) -> None:
        source_dir = self.tmp / "legacy"
        source_dir.mkdir()
        source = source_dir / "source.yaml"
        source.write_text(VALID_RECIPE, encoding="utf-8")
        role_file = source_dir / "role" / "AGENTS.md"
        role_file.parent.mkdir()
        role_file.write_text("# Legacy role\n", encoding="utf-8")
        destination = self.tmp / "dest-legacy"

        code, _ = self.run_new(self.new_args("copy-legacy", destination, source))

        self.assertEqual(code, 0)
        self.assertTrue((destination / "roles" / "copy-legacy" / "AGENTS.md").is_file())


class CreateSandboxTests(unittest.TestCase):
    def test_allowlist_keeps_documented_net_strict_workaround(self) -> None:
        recipe = ce.load_recipe(ROOT / "recipes" / "development.yaml")
        layer = make_layer("user", 0, "preferences")
        captured: list[list[str]] = []

        def fake(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            captured.append(list(cmd))
            return completed(cmd, 0)

        with mock.patch.object(ce, "run_checked", side_effect=fake):
            ce.create_sandbox(
                recipe,
                {"hash": "a" * 64, "image": "ce/installs:aaaaaaaaaaaaaaaa", "base": recipe["base"]},
                [layer],
                None,
                "ce-demo-000000",
                {"layers": []},
            )

        self.assertEqual(len(captured), 1)
        cmd = captured[0]
        # Strict mode breaks allowed HTTPS hosts on this runtime; the allowlist
        # still applies because egress defaults to deny.
        self.assertEqual(cmd[cmd.index("--net-strict") + 1], "false")
        self.assertIn("--net-rule", cmd)
        self.assertIn("allow@github.com", cmd)


if __name__ == "__main__":
    unittest.main()
