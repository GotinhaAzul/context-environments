"""Recipe authoring and bootstrap checks through the executable CLI."""

from __future__ import annotations

import subprocess
import sys

from test_ce import ROOT, VALID_RECIPE, RecipeTestCase, ce


class AuthoringCliTests(RecipeTestCase):
    def cli(self, *argv: str, no_site: bool = False) -> subprocess.CompletedProcess[str]:
        env = {
            "HOME": str(self.tmp),
            "CE_CACHE": str(self.tmp / "cache"),
            "CE_CONFIG": str(self.tmp / "config"),
            "CE_USER_CONTEXT": str(self.tmp / "user"),
            "PYTHONUTF8": "1",
            "PATH": str(self.tmp / "empty-bin"),
            "TMPDIR": str(self.tmp),
        }
        opts = ["-S"] if no_site else []
        return subprocess.run(
            [sys.executable, "-B", *opts, str(ROOT / "ce"), *argv],
            cwd=self.tmp, env=env, input="", capture_output=True, text=True, timeout=10,
        )

    def test_copy_preserves_build_and_rebases_only_skills(self) -> None:
        directory = self.tmp / "skills" / "local"
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text("Local skill\n", encoding="utf-8")
        variants = (" [./skills/local]", "\n  - ./skills/local",
                    '\n  - "./skills/local"', "\n  - skills/local")
        for i, value in enumerate(variants):
            with self.subTest(value=value):
                source = self.write_recipe(
                    VALID_RECIPE + "build:\n  - ./configure --prefix=/opt/tool\nskills:" + value + "\n")
                destination = self.tmp / str(i)
                r = self.cli(
                    "new", "copy", "--from", str(source), "--dir", str(destination),
                    "--description", "Automação local 🎬", "-y",
                )
                self.assertEqual(r.returncode, 0, r.stderr)
                result = ce.load_recipe(destination / "copy.yaml")
                self.assertEqual(result["build"], ["./configure --prefix=/opt/tool"])
                self.assertEqual(result["skills"][0]["source"], directory)
                self.assertEqual(result["description"], "Automação local 🎬")

    def test_generator_round_trips_colons_hashes_and_string_names(self) -> None:
        destination = self.tmp / "out"
        commands = ['echo "value: 1" # keep comment', "printf '# test'"]
        r = self.cli(
            "new", "on", "--base", "ubuntu@sha256:" + "9" * 64, "--dir", str(destination),
            "--description", "Vídeo e chá #1", "--role", "--skill", "-y",
            "--build", commands[0], "--build", commands[1],
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        result = ce.load_recipe(destination / "on.yaml")
        self.assertEqual(result["name"], "on")
        self.assertEqual(result["build"], commands)
        self.assertEqual(result["description"], "Vídeo e chá #1")
        self.assertTrue((destination / "roles/on/AGENTS.md").is_file())
        self.assertTrue((destination / "skills/on/SKILL.md").is_file())

    def test_invalid_generation_leaves_no_destination_and_force_preserves_existing(self) -> None:
        destination = self.tmp / "out"
        target = destination / "demo.yaml"
        argv = [
            "new", "demo", "--base", "ubuntu@sha256:" + "9" * 64,
            "--dir", str(destination), "--model", "missing-provider",
            "--role", "--skill", "-y",
        ]
        r = self.cli(*argv)
        self.assertEqual(r.returncode, 1)
        self.assertIn("agent.model", r.stderr)
        self.assertFalse(destination.exists())
        destination.mkdir()
        target.write_text(VALID_RECIPE, encoding="utf-8")
        before = target.read_bytes()
        r = self.cli(*argv, "--force")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(target.read_bytes(), before)
        self.assertFalse((destination / "roles").exists())
        self.assertFalse((destination / "skills").exists())

    def test_help_version_and_doctor_with_no_site_packages(self) -> None:
        for flag in ("--help", "--version"):
            r = self.cli(flag, no_site=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        r = self.cli("doctor", "--cached", no_site=True)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("[ERR] PyYAML", r.stdout)
        self.assertIn("pip install pyyaml", r.stdout)
        self.assertIn("KVM (local VM runtime)", r.stdout)
        self.assertIn("Docker (image builds): not checked", r.stdout)
        fixture = self.write_recipe(VALID_RECIPE)
        r = self.cli("check", str(fixture), no_site=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("PyYAML is required", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_slim_frontend_is_opt_in_and_differs_only_in_browser_install(self) -> None:
        load = ce.require_yaml().safe_load
        base = load((ROOT / "recipes/frontend.yaml").read_bytes())
        slim = load((ROOT / "recipes/frontend-slim.yaml").read_bytes())
        self.assertEqual(slim.pop("name"), "frontend-slim")
        base.pop("name")
        self.assertIn("Experimental", slim.pop("description"))
        base.pop("description")
        baseline_build = base.pop("build")
        expected = [x.replace("install --with-deps chromium",
                              "install --with-deps --only-shell chromium") for x in baseline_build]
        self.assertNotEqual(baseline_build, expected)
        self.assertEqual(slim.pop("build"), expected)
        self.assertEqual(base, slim)
        self.assertEqual(ce.load_recipe(ROOT / "recipes/frontend-slim.yaml")["name"],
                         "frontend-slim")

    def test_skill_id_collision_reports_both_origins(self) -> None:
        for parent in ("a", "b"):
            skill = self.tmp / parent / "same"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(f"Fixture {parent}")
        fixture = self.write_recipe(VALID_RECIPE + "skills: [./a/same, ./b/same]\n")
        fail = self.cli("check", str(fixture))
        self.assertEqual(fail.returncode, 1)
        self.assertIn("duplicate skill id 'same'", fail.stderr)
        self.assertIn("a/same", fail.stderr)
        self.assertIn("b/same", fail.stderr)
        fixture.write_text(VALID_RECIPE + "skills: [./a/same, a/same]\n")
        self.assertEqual(self.cli("check", str(fixture)).returncode, 0)

    def test_check_explains_logins_for_offline_recipe(self) -> None:
        fixture = self.write_recipe(VALID_RECIPE + "logins: [opencode-go]\n")
        result = self.cli("check", str(fixture))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("use --no-login for an offline session", result.stdout)
