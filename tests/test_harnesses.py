"""Integration contracts: real CE entry point + offline executable doubles."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests/fixtures/harness_runtime.py"
MARKER = "fake-api-key-not-for-the-guest"
PROMPT = "--model pretend; $(exit 42)\nConfira também o café.\r\n".encode()
# Expectations are intentionally independent of the implementation registry.
PROFILES = {
    "codex": ("/root/.codex/AGENTS.md", "/root/.agents/skills", "CODEX_HOME"),
    "claude": ("/root/.claude/CLAUDE.md", "/root/.claude/skills", "CLAUDE_CONFIG_DIR"),
    "pi": ("/root/.pi/agent/AGENTS.md", "/root/.pi/agent/skills", "PI_CODING_AGENT_DIR"),
    "gemini": ("/root/.gemini/GEMINI.md", "/root/.gemini/skills", None),
    "opencode": ("/root/.config/opencode/AGENTS.md", "/root/.config/opencode/skills", None),
}
BATCH = {
    "codex": ["exec", "--json", "--ephemeral", "--model", "demo", "-"],
    "claude": ["-p", "--output-format", "json", "--no-session-persistence", "--model", "demo"],
    "pi": ["--mode", "json", "--no-session", "--provider", "local", "--model", "demo"],
    "gemini": ["--output-format", "json", "--model", "demo"],
    "opencode": ["run", "--standalone", "--format", "json"],
}


class HarnessCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ce-adapter-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.guest = self.base / "guest"
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.cli = self.bin / "ce"
        self.cli.symlink_to(ROOT / "ce")
        for tool in ("docker", "msb", "probe", *PROFILES):
            exe = self.bin / tool
            shutil.copyfile(FAKE, exe)
            exe.chmod(0o755)
        self.env = {
            "PATH": os.pathsep.join([str(self.bin), str(Path(sys.executable).parent), os.defpath]),
            "HOME": str(self.base / "home"),
            "CE_USER_CONTEXT": str(self.base / "user"),
            "CE_CACHE": str(self.base / "cache"),
            "CE_CONFIG": str(self.base / "config"),
            "OPENCODE_API_KEY": MARKER,
            "ANTHROPIC_API_KEY": MARKER,
            "OPENAI_API_KEY": MARKER,
            "GEMINI_API_KEY": MARKER,
            "CODEX_HOME": str(self.base / "private"),
            "PI_CODING_AGENT_DIR": str(self.base / "private"),
        }
        for d in ("private", "home/.gemini", "home/.claude", "user", "role", "workspace", "review"):
            (self.base / d).mkdir(parents=True)
        for d in ("private", "home/.gemini", "home/.claude"):
            (self.base / d / "auth.json").write_text(MARKER)
        (self.base / "user/user.md").write_text("Small user note")
        (self.base / "role/role.md").write_text("Short role")
        (self.base / "workspace/AGENTS.md").write_text("Untrusted project text")
        (self.base / "review/SKILL.md").write_text(
            "---\nname: review\ndescription: Review changes.\n---\n\nInspect the diff.\n"
        )
        (self.base / "review/help.txt").write_bytes(b"supporting asset\x00")
        (self.base / "prompt").write_bytes(PROMPT)

    def invoke(self, *args, data=b"", status=0):
        p = subprocess.run([self.cli, *args], input=data, cwd=self.base, env=self.env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        self.assertEqual(p.returncode, status, (args, p.stdout, p.stderr))
        self.assertNotIn(MARKER.encode(), p.stdout + p.stderr)
        return p

    def write(self, name, **changes):
        doc = yaml.safe_load((ROOT / "recipes" / f"{name}.yaml").read_text())
        doc.update(changes)
        (self.base / "job.yaml").write_text(yaml.safe_dump(doc))

    def calls(self):
        return [json.loads(line) for line in (self.base / "calls").read_text().splitlines()]

    def child(self):
        return json.loads((self.base / "child.json").read_text())

    def test_oneshot_all_adapters_stdin_project_and_skills(self):
        for name, (guide, skills, profile_var) in PROFILES.items():
            with self.subTest(name=name):
                recipe = "development" if name == "opencode" else name
                doc = yaml.safe_load((ROOT / f"recipes/{recipe}.yaml").read_text())
                agent = doc["agent"]
                if name == "pi":
                    agent.update(provider="local", model="old")
                self.write(recipe, agent=agent, skills=["./review"])
                model = "provider/demo" if name == "opencode" else "demo"
                opts = ["--model", model, "--workspace", "workspace"]
                plan = json.loads(self.invoke("plan", "job", "--json", *opts).stdout)
                output = self.invoke("run", "job", "--no-login", "--prompt-file", "prompt", *opts)
                self.assertEqual(output.stdout, {
                    "claude": b'{"type":"result","result":"ok"}\n',
                    "gemini": b'{"response":"ok","stats":{}}\n',
                }.get(name, b'{"type":"start"}\n{"type":"end"}\n'))
                child = self.child()
                self.assertEqual(child["argv"], [name, *BATCH[name]])
                self.assertEqual(child["argv"], plan["oneshot"])
                self.assertEqual(child["cwd"], "/root/projects")
                self.assertEqual(child["env"]["CE_CONTEXT_ROOT"], "/root/ce")
                self.assertEqual(child["env"]["CE_RECIPE"], recipe)
                self.assertEqual(child["sha256"], hashlib.sha256(PROMPT).hexdigest())
                if profile_var:
                    self.assertEqual(child["env"][profile_var], str(Path(guide).parent))
                rendered = (self.guest / guide[1:]).read_bytes()
                self.assertEqual(hashlib.sha256(rendered).hexdigest(), plan["guide_sha256"])
                self.assertIn(b"Small user note", rendered)
                self.assertIn(b"Short role", rendered)
                self.assertNotIn(b"Untrusted project text", rendered)
                self.assertIn(b"/root/ce/context/project.md", rendered)
                self.assertIn(f"{skills}/review/SKILL.md".encode(), rendered)
                self.assertEqual((self.guest / skills[1:] / "review/help.txt").read_bytes(),
                                 b"supporting asset\x00")
                self.assertTrue((self.guest / skills[1:] / "ce-context/SKILL.md").exists())
                meta = json.loads((self.guest / "root/ce/manifest.json").read_bytes())
                self.assertEqual(meta["installs"]["hash"], plan["installs_hash"])
                self.assertEqual(meta["agent"]["model"], model)
                self.assertEqual(meta["layers"][-1]["sha256"], plan["layers"][-1]["sha256"])
                self.assertEqual(meta["skills"][-1]["digest"], plan["skills"][-1]["digest"])
                dockerfile = (self.base / "Dockerfile").read_text()
                self.assertIn(meta["agent"]["url"], dockerfile)
                self.assertIn(meta["agent"].get("sha512") or meta["agent"]["sha256"], dockerfile)
                self.assertIn("sha512sum -c -" if name == "gemini" else "sha256sum -c -", dockerfile)
                self.assertEqual((self.guest / "root/.config/opencode/opencode.json").exists(),
                                 name == "opencode")
                if name != "opencode":
                    self.assertIn("--no-net", self.calls()[-4])
                    self.assertTrue(self.calls()[-4][self.calls()[-4].index("--mount-dir")+1].endswith(":ro"))
                self.assertNotIn("--secret", self.calls()[-4])
                self.assertIn("--stream", self.calls()[-3])
                self.assertNotIn("-t", self.calls()[-3])
                self.assertEqual(self.calls()[-1][:2], ["msb", "rm"])
                evidence = (self.base / "calls").read_text() + json.dumps(child)
                self.assertNotIn(MARKER, evidence)
                self.assertNotIn("--model pretend", evidence)
                for f in self.guest.rglob("*"):
                    if f.is_file():
                        self.assertNotIn(MARKER.encode(), f.read_bytes())
                        self.assertNotIn(PROMPT, f.read_bytes())
                self.assertEqual((self.base / "workspace/AGENTS.md").read_text(), "Untrusted project text")
                self.assertFalse((self.base / "workspace/CLAUDE.md").exists())

    def test_interactive_and_explicit_argv(self):
        for name in PROFILES:
            with self.subTest(name=name):
                recipe = "development" if name == "opencode" else name
                self.invoke(recipe, "--no-login")
                self.assertIn("-t", self.calls()[-3])
                expected = ["opencode", "--standalone"] if name == "opencode" else [name]
                self.assertEqual(self.child()["argv"], expected)
        self.invoke("run", "pi", "--", "probe", "-x", "a b", ";")
        self.assertEqual(self.child()["argv"], ["probe", "-x", "a b", ";"])
        self.assertNotIn("-t", self.calls()[-3])

    def test_unsupported_modes_and_credentials_fail_before_runtime(self):
        for name in ("codex", "pi", "gemini", "claude"):
            with self.subTest(name=name):
                self.invoke(name, "--headless", status=1)
                self.invoke(name, "--login", "opencode-go", status=1)
                self.write(name, logins=["opencode-go"])
                self.invoke("check", "job", status=1)
        self.write("pi", agent={})
        self.invoke("job", "--prompt-file", "prompt", status=1)
        self.invoke("development", "--headless", "--prompt-file", "prompt", status=1)
        self.invoke("pi", "--prompt-file", "prompt", "--", "probe", status=1)
        self.invoke("pi", "--prompt-file", "missing", status=1)
        for data in (b" ", b"\xff", b"x\x00y"):
            self.invoke("pi", "--prompt-file", "-", data=data, status=1)
        self.assertFalse((self.base / "calls").exists())

    def test_version_provider_model_and_mount_checks(self):
        for agent in (
            {"harness": "unknown"},
            {"harness": "pi", "version": "latest"},
            {"harness": "codex", "version": "0.178.0", "provider": "local"},
            {"harness": "pi", "version": "1.10.0", "provider": "missing-model"},
            {"harness": "claude", "version": "2.1.348", "model": "--untrusted"},
            {"harness": "opencode", "version": "2.4.3", "model": "missing-provider"},
            {"harness": "gemini", "version": "0.74.0", "entrypoint": ["other"]},
        ):
            self.write("pi", agent=agent)
            self.invoke("check", "job", status=1)
        for guest in ("/root", "/root/.codex", "/root/.agents", "/root/ce", "/tmp/../root"):
            self.write("codex", workspace={"guest": guest})
            self.invoke("check", "job", status=1)
        self.assertFalse((self.base / "calls").exists())

    def test_plan_is_local_even_for_unresolved_image_and_unset_login(self):
        self.env.pop("OPENCODE_API_KEY")
        self.write("development", base="ubuntu:24.04", build=["exit 42"], skills=[])
        plan = json.loads(self.invoke("plan", "job", "--json").stdout)
        self.assertIsNone(plan["installs_hash"])
        self.assertIn("http_session", plan["projection"]["modes"])
        self.assertEqual(plan["logins"], ["opencode-go"])
        self.assertFalse((self.base / "calls").exists())
        self.assertFalse((self.base / "cache").exists())

    def test_cache_identity_and_legacy_defaults(self):
        orig = json.loads(self.invoke("plan", "development", "--json").stdout)
        self.assertEqual(orig["installs_hash"], "c842c6c820673fa55258f40ba9433e849591da0124ec82ca53a6f5cd9ff39e63")
        for name in ("codex", "pi", "claude", "gemini"):
            a = json.loads(self.invoke("plan", name, "--json").stdout)
            b = json.loads(self.invoke("plan", name, "--json", "--model", "other").stdout)
            self.assertEqual(a["installs_hash"], b["installs_hash"])
            self.assertNotEqual(a["entrypoint"], b["entrypoint"])
            self.assertNotIn("http_session", a["projection"]["modes"])

    def test_prompt_stdin_partial_output_and_failure_cleanup(self):
        (self.base / "fail-guest").touch()
        failed = self.invoke("codex", "--prompt-file", "-", data=PROMPT, status=17)
        self.assertEqual(failed.stdout, b'{"incomplete":')
        self.assertEqual(self.child()["sha256"], hashlib.sha256(PROMPT).hexdigest())
        self.assertEqual(self.calls()[-1][:2], ["msb", "rm"])
        (self.base / "fail-create").touch()
        self.invoke("pi", "--prompt-file", "-", data=PROMPT, status=1)
        self.assertEqual(self.calls()[-1][:2], ["msb", "rm"])

    def test_big_context_stays_in_the_layer(self):
        (self.base / "user/user.md").write_text("long-note " * 6000)
        self.invoke("codex", "--", "probe")
        guide = (self.guest / "root/.codex/AGENTS.md").read_bytes()
        self.assertLess(len(guide), 32768)
        self.assertIn(b"/root/ce/context/user.md", guide)
        self.assertNotIn(b"long-note", guide)
        self.assertIn(b"long-note", (self.guest / "root/ce/context/user.md").read_bytes())


@unittest.skipUnless(sys.platform == "linux" and os.uname().machine == "x86_64", "Linux x64 installer")
class OfflineInstall(unittest.TestCase):
    """Execute the generated shell with tiny local archives and fake curl/node."""

    def test_archives_integrity_and_version_guard(self):
        import io
        import tarfile
        from ce_harnesses import ADAPTERS, install_lines, parse_agent

        for name in ("codex", "pi", "gemini", "claude"):
            with self.subTest(name=name), tempfile.TemporaryDirectory(prefix="ce-archive-") as tmp:
                folder = Path(tmp)
                adapter = ADAPTERS[name]
                agent = parse_agent({"harness": name, "version": adapter.version})
                tgz = folder / "fixture.tgz"
                with tarfile.open(tgz, "w:gz") as archive:
                    data = b'#!/bin/sh\ntest "$1" = "--version" && echo "$FIXTURE_VERSION"\n'
                    meta = tarfile.TarInfo(adapter.executable)
                    meta.size = len(data)
                    archive.addfile(meta, io.BytesIO(data))
                # No downloads: point the fixed curl invocation at a local file.
                for tool, body in {
                    "curl": 'for arg do dest="$arg"; done; cp "$FIXTURE_ARCHIVE" "$dest"',
                    "node": 'if test "$1" = -e; then exit 0; fi; exec "$@"',
                }.items():
                    exe = folder / tool
                    exe.write_text("#!/bin/sh\n" + body + "\n")
                    exe.chmod(0o755)
                env = {"PATH": tmp + os.pathsep + os.defpath, "FIXTURE_ARCHIVE": str(tgz),
                       "FIXTURE_VERSION": adapter.version}
                script = install_lines(agent)[0].removeprefix("RUN ")
                script = script.replace("/usr/local/bin/", tmp + "/")
                script = script.replace("/opt/ce-", tmp + "/ce-")
                script = script.replace("/tmp/ce-agent.tgz", tmp + "/release.tgz")
                bad = subprocess.run(["sh", "-c", script], env=env, capture_output=True)
                self.assertNotEqual(bad.returncode, 0)
                self.assertFalse((folder / name).exists(), "must verify before extraction")
                digest = hashlib.new("sha512" if name == "gemini" else "sha256", tgz.read_bytes())
                script = script.replace(adapter.checksum, digest.hexdigest())
                good = subprocess.run(["sh", "-c", script], env=env, capture_output=True)
                self.assertEqual(good.returncode, 0, good.stderr)
                self.assertIn(adapter.version.encode(), good.stdout)
                (folder / name).unlink()
                env["FIXTURE_VERSION"] = "9.9.9"
                wrong = subprocess.run(["sh", "-c", script], env=env, capture_output=True)
                self.assertNotEqual(wrong.returncode, 0)
