"""CE's closed adapter registry. Only CE (not the recipe) supplies install code.

No subprocesses, credentials, network or filesystem access in this module. A
recipe chooses an exact release; the runtime owns the VM and its lifetime.
"""

import re
from pathlib import PurePosixPath
from typing import Any, NamedTuple


class CeError(Exception):
    pass


class Adapter(NamedTuple):
    version: str
    url: str
    checksum: str
    executable: str  # relative to the unpacked release
    guide: str
    skills: str
    batch: tuple[str, ...]  # stdin only; no prompt in argv
    output: str
    env: tuple[str, ...] = ()
    http: bool = False


# Linux x86-64. Native archives include their bundled runtime/helpers. Gemini
# publishes a bundled JS entrypoint instead; its registry SRI is SHA-512.
ADAPTERS = {
    "opencode": Adapter(
        "2.4.3",
        "https://github.com/anomalyco/opencode/releases/download/v2.4.3/opencode-linux-x64.tar.gz",
        "1bf509e8055b00693bf14d1623fd74712a7c6c107565e2acf38044944e7535d7",
        "opencode",
        "/root/.config/opencode/AGENTS.md",
        "/root/.config/opencode/skills",
        ("run", "--standalone", "--format", "json"), "jsonl",
        http=True,
    ),
    "codex": Adapter(
        "0.178.0",
        "https://github.com/openai/codex/releases/download/rust-v0.178.0/codex-package-x86_64-unknown-linux-musl.tar.gz",
        "493626d618ba486c9322d273f475d28ab55d45301c4827f148b702a39377a84d",
        "bin/codex",
        "/root/.codex/AGENTS.md",
        "/root/.agents/skills",
        ("exec", "--json", "--ephemeral"), "jsonl",
        ("CODEX_HOME=/root/.codex",),
    ),
    "claude": Adapter(
        "2.1.348",
        "https://github.com/anthropics/claude-code/releases/download/v2.1.348/claude-linux-x64.tar.gz",
        "cbad4fd9a2d657e8af899831a7259fae24016aa88c3c8ccd0f67059c1fcfb42d",
        "claude",
        "/root/.claude/CLAUDE.md",
        "/root/.claude/skills",
        ("-p", "--output-format", "json", "--no-session-persistence"), "json",
        ("CLAUDE_CONFIG_DIR=/root/.claude", "DISABLE_AUTOUPDATER=1"),
    ),
    "pi": Adapter(
        "1.10.0",
        "https://github.com/earendil-works/pi/releases/download/v1.10.0/pi-linux-x64.tar.gz",
        "9d3ab63c88f9974b74526b206592f50b2ef6e5858a5016d174a0234b28a6bd82",
        "pi/pi",
        "/root/.pi/agent/AGENTS.md",
        "/root/.pi/agent/skills",
        ("--mode", "json", "--no-session"), "jsonl",
        ("PI_CODING_AGENT_DIR=/root/.pi/agent",),
    ),
    "gemini": Adapter(
        "0.74.0",
        "https://registry.npmjs.org/@google/gemini-cli/-/gemini-cli-0.74.0.tgz",
        "9ffeeaa68aa08dd607177b20925762627914cb443a1db85c5095d0771279e57f"
        "e5b95f0eb2b22bf9a1173f5dbe6e9e39b40c3a886a6b214f564e84d513e2d568",
        "package/bundle/gemini.js",
        "/root/.gemini/GEMINI.md",
        "/root/.gemini/skills",
        ("--output-format", "json"), "json",
    ),
}


def validate_model(harness: str | None, model: Any, field: str) -> None:
    if model is None:
        return
    if harness in (None, "opencode"):
        if not isinstance(model, str) or "/" not in model:
            raise CeError(f"{field} must be 'provider/model' (e.g. opencode-go/glm-5.3)")
    elif not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9./_:+-]*", model):
        raise CeError(f"{field} must be a native {harness} model identifier")


def parse_agent(raw: dict[str, Any]) -> dict[str, Any]:
    name = raw.get("harness")
    if name is not None and (not isinstance(name, str) or name not in ADAPTERS):
        raise CeError(f"unsupported agent.harness: {name!r}")
    model = raw.get("model")
    validate_model(name, model, "agent.model")
    provider = raw.get("provider")
    if provider is not None and (
        name != "pi" or not model or not isinstance(provider, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", provider)
    ):
        raise CeError("agent.provider requires pi, a provider name and agent.model")
    if name is None:
        return {
            "harness": None, "version": None, "url": None, "sha256": None, "bin": None,
            "entrypoint": raw.get("entrypoint") or ["bash"], "model": None,
        }
    adapter = ADAPTERS[name]
    version = str(raw.get("version") or "").strip()
    if not version:
        raise CeError(f"agent.version is required for the {name} harness")
    if version != adapter.version:
        raise CeError(f"unsupported {name} version: {version} (known: {adapter.version})")
    agent = {
        "harness": name,
        "version": version,
        "url": adapter.url,
        "sha256": adapter.checksum if len(adapter.checksum) == 64 else None,
        "bin": name,
        "model": model,
    }
    if agent["sha256"] is None:
        agent["sha512"] = adapter.checksum
    if provider:
        agent["provider"] = provider
    if name == "opencode":
        agent["entrypoint"] = raw.get("entrypoint") or ["opencode", "--standalone"]
    else:
        if "entrypoint" in raw:
            raise CeError(f"{name} has a built-in entrypoint; use 'ce run <recipe> -- <command>'")
        agent["entrypoint"] = launch_argv(agent)
    return agent


def launch_argv(agent: dict[str, Any], *, batch: bool = False) -> list[str]:
    name = agent["harness"]
    if not batch and name in (None, "opencode"):
        return agent["entrypoint"]
    if not name:
        raise CeError("--prompt-file requires a supported agent.harness")
    args = [name]
    if batch:
        args.extend(ADAPTERS[name].batch)
    if agent.get("provider"):
        args.extend(["--provider", agent["provider"]])
    if name != "opencode" and agent.get("model"):
        args.extend(["--model", agent["model"]])
    if batch and name == "codex":
        args.append("-")
    return args


def validate_guest(name: str | None, guest: str) -> None:
    """Do not place a new profile or CE context on a host mount."""
    if name in (None, "opencode"):
        return
    adapter = ADAPTERS[name]
    path = PurePosixPath(guest)
    if ".." in path.parts or guest.startswith("//") or ":" in guest or "\x00" in guest:
        raise CeError("workspace.guest must be a normalized directory path")
    for directory in ("/root/ce", str(PurePosixPath(adapter.guide).parent), adapter.skills):
        other = PurePosixPath(directory)
        if path.is_relative_to(other) or other.is_relative_to(path):
            raise CeError(f"workspace.guest overlaps the {name} profile or CE context")


def install_lines(agent: dict[str, Any]) -> list[str]:
    """Return deterministic Dockerfile lines, also part of the image cache key."""
    name = agent["harness"]
    if name in (None, "opencode"):
        return []  # Keep the legacy OpenCode image and cache key.
    adapter = ADAPTERS[name]
    checksum = "sha512sum" if "sha512" in agent else "sha256sum"
    target = f"/opt/ce-{name}"
    exe = f"{target}/{adapter.executable}"
    binary = f"/usr/local/bin/{name}"
    link = f"ln -s {exe} {binary}"
    steps = [
        'test "$(uname -m)" = x86_64',
        'getconf GNU_LIBC_VERSION >/dev/null',
    ]
    if name == "gemini":
        steps.append("""node -e 'process.exit(+process.versions.node.split(".")[0] >= 20 ? 0 : 1)'""")
        # npm normally supplies its bin shim. No npm install, lifecycle scripts,
        # or floating optional dependencies are needed for this bundled CLI.
        link = f"""printf '%s\\n' '#!/bin/sh' 'exec node {exe} "$@"' > {binary} && chmod +x {binary}"""
    steps.extend([
        f'curl --proto "=https" --proto-redir "=https" -fsSL --retry 3 "{adapter.url}" -o /tmp/ce-agent.tgz',
        f'echo "{adapter.checksum}  /tmp/ce-agent.tgz" | {checksum} -c -',
        f'mkdir -p {target}',
        f'tar -xzf /tmp/ce-agent.tgz --no-same-owner -C {target}',
        f'chmod +x {exe}',
        link,
        'rm -f /tmp/ce-agent.tgz',
        f'version=$({binary} --version)',
        f"""echo "$version" | grep -E '(^|[^0-9.]){re.escape(adapter.version)}([^0-9.]|$)'""",
    ])
    return ["RUN " + " \\\n && ".join(steps), f'LABEL ce.agent="{name}@{adapter.version}"']


def projection(agent: dict[str, Any]) -> dict[str, Any]:
    """Planned destinations only. Discovery is the guest CLI's responsibility."""
    adapter = ADAPTERS.get(agent["harness"])
    if not adapter:
        return {"guide": "/root/AGENTS.md", "skills": None, "modes": ["tty"]}
    return {
        "guide": adapter.guide,
        "skills": adapter.skills,
        "modes": ["tty", "oneshot"] + (["http_session"] if adapter.http else []),
        "output": adapter.output,
    }
