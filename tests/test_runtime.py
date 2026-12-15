"""Hermetic CLI integration for subprocess, cache, and sandbox lifecycle contracts."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from test_ce import ROOT, RecipeTestCase, ce


FAKE_TOOLS = r'''
import hashlib, json, os, sys, time
from pathlib import Path

tool = Path(sys.argv[0]).name
argv = sys.argv[1:]
cache = Path(os.environ["CE_CACHE"])
cache.mkdir(parents=True, exist_ok=True)
root = Path(os.environ["HOME"])
with (root/"calls").open("a") as f:
    print(tool, *argv[:2], file=f)
if tool == "docker":
    if argv[0] == "info":
        print("fake engine")
    elif argv[:2] == ["image", "inspect"]:
        if os.getenv("NEEDS_PULL") and not (root/"pulled").exists():
            sys.exit(1)
        print("demo@sha256:" + "1"*64)
    elif argv[0] == "pull":
        (root/"pulled").touch()
        print("fixture noise from pull")
    elif argv[0] == "build":
        if os.getenv("BROKEN_BUILD"):
            sys.exit(7)
        time.sleep(float(os.environ.get("BUILD_WAIT", "0")))
        if os.getenv("TWO_HASHES"):
            starts = root/"build-starts"
            starts.mkdir(exist_ok=True)
            (starts / argv[argv.index("--tag")+1].split(":")[1]).touch()
            while len(list(starts.iterdir())) < 2:
                if time.monotonic() - start > 3:
                    sys.exit(3)
                time.sleep(.01)
        print("fixture noise from build")
    elif argv[0] == "save":
        print("fake image stream")
elif tool == "msb":
    if argv[:2] == ["image", "inspect"]:
        sys.exit(0 if (cache / (argv[-1].split(":")[1]+".image")).exists() else 1)
    if argv[:2] == ["image", "load"]:
        assert sys.stdin.read().splitlines() == ["fake image stream"]
        (cache / (argv[-1].split(":")[1]+".image")).touch()
        print("fixture noise from image import")
    elif argv[0] == "create":
        copies = {}
        for i, arg in enumerate(argv):
            if arg == "--copy-file":
                host, guest = argv[i+1].rsplit(":", 1)
                copies[guest] = Path(host)
        manifest = json.loads(copies["/root/ce/manifest.json"].read_text())
        staged = []
        for layer in manifest["layers"]:
            content = copies[layer["guest"]].read_bytes()
            staged.append(dict(source=layer["source"], bytes=len(content),
                               sha256=hashlib.sha256(content).hexdigest()))
        (root/"staged.json").write_text(json.dumps(staged))
        (root/"name").write_text(argv[argv.index("--name")+1])
        sys.exit(4 if os.getenv("FAIL_CREATE") else 0)
    elif argv[0] == "exec":
        if "-d" in argv:
            if os.getenv("FAIL_START"):
                sys.exit(5)
            print("fake-job")
        else:
            sys.exit(int(os.getenv("GUEST_EXIT", "0")))
    elif argv[0] == "logs":
        print("server password fixture")
    elif argv[0] == "ls":
        if os.getenv("NO_LIST"):
            sys.exit(1)
        listing = root/"runtime.json"
        print(listing.read_text() if listing.is_file() else "[]")
    elif argv[0] == "inspect":
        if os.getenv("FAIL_INSPECT"):
            print("fixture runtime unavailable", file=sys.stderr)
            sys.exit(1)
        if not (root/"name").exists() or argv[-1] != (root/"name").read_text():
            print("not found", file=sys.stderr)
            sys.exit(1)
'''
HEADLESS_ENTRY = """
import os,runpy,subprocess,sys
from pathlib import Path
cli=runpy.run_path(sys.argv[1])["main"]
g=cli.__globals__
g["wait_for_port"] = lambda *_: True
def probe(*_):
    count=Path(os.environ["HOME"])/"api-probes"
    with count.open("a") as f:
        print("probe", file=f)
    return 200
g["api_status"]=probe
sys.exit(cli(sys.argv[2:]))
"""


class RuntimeCliTests(RecipeTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.workspace = self.tmp / "workspace"
        self.cache = self.tmp / "cache"
        self.user = self.tmp / "user"
        self.bin = self.tmp / "bin"
        for d in (self.workspace, self.cache, self.user, self.bin):
            d.mkdir()
        self.env = {
            "PATH": str(self.bin),
            "CE_CONFIG": str(self.tmp / "config"),
            "HOME": str(self.tmp),
            "CE_CACHE": str(self.cache),
            "CE_USER_CONTEXT": str(self.user),
            "TMPDIR": str(self.tmp),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for name in ("docker", "msb"):
            path = self.bin / name
            path.write_text(
                f"#!{sys.executable}\nimport time\nstart=time.monotonic()\n" + FAKE_TOOLS,
                encoding="utf-8",
            )
            path.chmod(0o700)
        self.recipe = self.write_recipe(
            f"spec_version: 1\nname: demo\nversion: 0.1.0\n"
            f"base: demo@sha256:{'1'*64}\n"
            "agent: {harness: opencode, version: '2.4.3'}\n",
        )

    def argv(self, *args: str, headless: bool = False) -> list[str]:
        py = [sys.executable, "-B"]
        if headless:
            py += ["-c", HEADLESS_ENTRY]
        return [*py, str(ROOT / "ce"), *map(str, args)]

    def cli(self, *args: str, extra: dict[str, str] | None = None, headless: bool = False
            ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            self.argv(*args, headless=headless), env=self.env | (extra or {}),
            cwd=self.workspace, input="", capture_output=True, text=True, timeout=10,
        )

    def calls(self) -> list[str]:
        trace = self.tmp / "calls"
        return trace.read_text().splitlines() if trace.exists() else []

    def test_marker_corruption_is_diagnosed_then_repaired(self) -> None:
        r = self.cli("build", self.recipe)
        self.assertEqual(r.returncode, 0, r.stderr)
        marker = next((self.cache / "installs").glob("*.json"))
        correct = json.loads(marker.read_text())
        for corrupt in ("{", "[]", json.dumps(dict(correct, image="not-this-image"))):
            with self.subTest(corrupt=corrupt):
                marker.write_text(corrupt)
                old = list(self.calls())
                r = self.cli("build", self.recipe, "--no-build")
                self.assertEqual(r.returncode, 1)
                self.assertNotIn("Traceback", r.stderr)
                self.assertIn("Installs cache marker", r.stderr)
                self.assertEqual(self.calls(), old)
                r = self.cli("build", self.recipe)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(marker.read_text())["image"], correct["image"])
                self.assertFalse(list(marker.parent.glob(".*.json.*")))

    def test_concurrent_same_digest_builds_once(self) -> None:
        procs = [
            subprocess.Popen(
                self.argv("build", self.recipe), env=self.env | {"BUILD_WAIT": ".2"},
                cwd=self.workspace, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True,
            )
            for _ in range(4)
        ]
        try:
            outputs = [proc.communicate(timeout=10) for proc in procs]
            for proc, (out, err) in zip(procs, outputs):
                self.assertEqual(proc.returncode, 0, err)
                self.assertIn("installs: ce/installs:", out)
        finally:
            for proc in procs:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
        self.assertEqual(sum(x.startswith("docker build ") for x in self.calls()), 1)
        self.assertEqual(sum(x == "msb image load" for x in self.calls()), 1)

    def test_distinct_install_digests_can_build_concurrently(self) -> None:
        another = self.write_recipe(self.recipe.read_text() + "build: [true-command]\n")
        procs = [
            subprocess.Popen(
                self.argv("build", recipe), env=self.env | {"TWO_HASHES": "1"},
                cwd=self.workspace, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True,
            )
            for recipe in (self.recipe, another)
        ]
        try:
            outputs = [proc.communicate(timeout=10) for proc in procs]
            for proc, (_, err) in zip(procs, outputs):
                self.assertEqual(proc.returncode, 0, err)
        finally:
            for proc in procs:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
        self.assertEqual(sum(x.startswith("docker build ") for x in self.calls()), 2)

    def test_failed_build_releases_the_lock_without_publishing_marker(self) -> None:
        r = self.cli("build", self.recipe, extra={"BROKEN_BUILD": "1"})
        self.assertEqual(r.returncode, 1)
        self.assertFalse(list((self.cache / "installs").glob("*.json")))
        r = self.cli("build", self.recipe)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(list((self.cache / "installs").glob("*.json"))), 1)

    def test_staged_bytes_agree_with_lock_after_creation(self) -> None:
        role = self.tmp / "roles" / "demo"
        role.mkdir(parents=True)
        (self.user / "AGENTS.md").write_bytes("Olá, CE!".encode("utf-8"))
        role_bytes = b"fixture role\r\n"
        (role / "AGENTS.md").write_bytes(role_bytes)
        (self.workspace / "AGENTS.md").write_bytes(b"project fixture\n")
        outcome = self.cli(
            self.recipe, "--no-login", "--workspace", self.workspace, "--", "true",
            extra={"GUEST_EXIT": "9"},
        )
        # The VM was successfully prepared even though its user command failed.
        self.assertEqual(outcome.returncode, 9, outcome.stderr)
        lock = ce.require_yaml().safe_load((self.workspace / "context-env.lock").read_bytes())
        actual = json.loads((self.tmp / "staged.json").read_text())
        self.assertEqual(len(actual), 3)
        for expected, measured in zip(lock["layers"], actual):
            for key in ("source", "bytes", "sha256"):
                self.assertEqual(expected[key], measured[key])
        self.assertEqual(lock["layers"][1]["files"][0]["bytes"], len(role_bytes))

    def test_failed_create_does_not_replace_lock_or_make_orphan_lock(self) -> None:
        lock = self.workspace / "context-env.lock"
        lock.write_text("before: true\n")
        for workspace in (["--workspace", self.workspace], []):
            r = self.cli(self.recipe, "--no-login", *workspace, "--", "true", extra={"FAIL_CREATE": "1"})
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertEqual(lock.read_text(), "before: true\n")
            self.assertFalse(list((self.cache / "sessions").glob("*.lock")))
        self.assertEqual(sum(x.startswith("msb rm ") for x in self.calls()), 2)

    def test_failed_headless_start_cleans_up_once_without_publishing(self) -> None:
        lock = self.workspace / "context-env.lock"
        lock.write_text("before: true\n")
        r = self.cli(
            self.recipe, "--no-login", "--workspace", self.workspace, "--headless", "--api-port", "40120",
            headless=True, extra={"FAIL_START": "1"},
        )
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(r.stdout)
        self.assertEqual(lock.read_text(), "before: true\n")
        self.assertEqual(sum(x.startswith("msb rm ") for x in self.calls()), 1)
        self.assertFalse(list((self.cache / "sessions").glob("*")))

    def test_headless_stdout_is_json_on_pull_build_import_and_cache_hit(self) -> None:
        tagged = self.write_recipe(self.recipe.read_text().replace(
            "base: demo@sha256:" + "1"*64, "base: demo:latest"))
        r = self.cli(
            tagged, "--no-login", "--headless", "--api-port", "40120",
            headless=True, extra={"NEEDS_PULL": "1"},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["mode"], "headless")
        for step in ("pull", "build", "image import"):
            self.assertIn(f"fixture noise from {step}", r.stderr)
        state = self.cache / "sessions" / (data["sandbox"] + ".json")
        self.assertEqual(state.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.tmp / "api-probes").read_text().splitlines(), ["probe"])
        self.assertTrue(state.with_suffix(".lock").is_file())

        (self.bin / "docker").unlink()
        r = self.cli(self.recipe, "--no-login", "--headless", "--no-build", "--api-port", "40120",
                     headless=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["mode"], "headless")

    def test_build_failure_has_no_partial_headless_json(self) -> None:
        r = self.cli(
            self.recipe, "--no-login", "--headless", "--api-port", "40120",
            headless=True, extra={"BROKEN_BUILD": "1"},
        )
        self.assertEqual(r.returncode, 1)
        self.assertFalse(r.stdout)
        self.assertIn("failed (7): docker build", r.stderr)
        self.assertFalse(any(x.startswith("msb create ") for x in self.calls()))

    def test_json_lists_kept_headless_and_stale_with_one_snapshot(self) -> None:
        kept = self.cli(self.recipe, "--keep", "--no-login", "--", "true")
        self.assertEqual(kept.returncode, 0, kept.stderr)
        kept_name = (self.tmp / "name").read_text()
        head = self.cli(
            self.recipe, "--no-login", "--headless", "--api-port", "40120", headless=True,
        )
        self.assertEqual(head.returncode, 0, head.stderr)
        head_name = json.loads(head.stdout)["sandbox"]
        legacy = "ce-legacy-000000"
        stale = "ce-stale-000001"
        unrelated = "ce-unrelated-000002"
        sessions = self.cache / "sessions"
        (sessions / f"{stale}.json").write_text(json.dumps({"sandbox": stale}))
        (sessions / "ce-invalid-000003.json").write_text("[]")
        (self.tmp / "runtime.json").write_text(json.dumps({"sandboxes": [
            {"name": head_name},
            {"name": kept_name, "status": "running"},
            {"name": legacy, "labels": {"ce.session": legacy}, "status": "stopped"},
            {"name": unrelated, "labels": {}},
            {"name": "someone-elses-sandbox"},
        ]}))
        n = len(self.calls())
        r = self.cli("ls", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        records = {x["sandbox"]: x for x in json.loads(r.stdout)}
        self.assertEqual(self.calls()[n:], ["msb ls --format"])
        self.assertEqual(set(records), {head_name, kept_name, legacy, stale})
        self.assertEqual(records[head_name]["api_password"], "<redacted>")
        self.assertEqual(records[kept_name]["mode"], "kept")
        self.assertTrue(records[legacy]["present"])
        self.assertEqual(records[legacy]["runtime_status"], "stopped")
        self.assertFalse(records[stale]["present"])

    def test_list_fallback_distinguishes_missing_from_unknown(self) -> None:
        kept = self.cli(self.recipe, "--keep", "--no-login", "--", "true")
        self.assertEqual(kept.returncode, 0, kept.stderr)
        r = self.cli("ls", "--json", extra={"NO_LIST": "1"})
        self.assertTrue(json.loads(r.stdout)[0]["present"])
        r = self.cli("ls", "--json", extra={"NO_LIST": "1", "FAIL_INSPECT": "1"})
        self.assertIsNone(json.loads(r.stdout)[0]["present"])
        (self.tmp / "name").unlink()
        r = self.cli("ls", "--json", extra={"NO_LIST": "1"})
        self.assertFalse(json.loads(r.stdout)[0]["present"])
