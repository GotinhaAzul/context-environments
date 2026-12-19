<p align="center">
  <img src="docs/hero.jpg" alt="One YAML file defines the whole role: base image, tools, context and agent" width="860">
</p>

<h1 align="center">CE — Context Environments</h1>

<p align="center">
  <b>Disposable microVMs for coding agents. Your context inside; the model key outside.</b>
</p>

> **This is an idea, not a product.** CE is a working prototype of what
> coding-agent environments could be. Expect rough edges; everything here — the
> recipe format, the context layers, the secret proxy — is meant to be changed.
> Fork it, rewrite it, make it yours.

<p align="center">
  <a href="https://github.com/GotinhaAzul/context-environments/actions/workflows/tests.yml"><img src="https://github.com/GotinhaAzul/context-environments/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-blue.svg" alt="Python 3.10+">
  <a href="https://github.com/superradcompany/microsandbox"><img src="https://img.shields.io/badge/isolation-microVM-ff7a59.svg" alt="Isolation: microVM"></a>
  <a href="#contributing"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg" alt="PRs welcome"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#let-your-agent-set-it-up">Let your agent set it up</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#recipes">Recipes</a> ·
  <a href="#harnesses">Harnesses</a> ·
  <a href="#documentation">Docs</a>
</p>

## What is CE?

A coding agent on your machine can read `~/.ssh`, every `.env` and reach any
host. A blank container fixes the blast radius — and forgets everything that
makes the agent useful.

CE is the middle. A **recipe** declares the role: base image, tools, context,
skills, network and login. `ce` turns it into a cached image and a disposable
microVM. The agent gets what the role needs; your files and keys stay outside.

- **Reproducible** — recipe → hash → cached OCI image; a lockfile records what ran.
- **Context on boot** — user, role and project layers land in `AGENTS.md`.
- **Small blast radius** — allowlisted egress; no host mounts unless you ask.
- **A login it can't read** — the VM sees a placeholder; the proxy swaps in the
  real key only for the provider's hosts.

## Quick start

```bash
git clone https://github.com/GotinhaAzul/context-environments.git
cd context-environments
ln -s "$PWD/ce" ~/.local/bin/ce
ce doctor
ce login          # store your model key (hidden, encrypted)
ce frontend       # agent + Node, pnpm and Chromium in a disposable microVM
```

Linux x86-64 with KVM, Docker, [microsandbox](https://github.com/superradcompany/microsandbox)
`msb` 0.8+ and Python 3.10+. `ce doctor` tells you what is missing. Full setup:
[docs/setup.md](docs/setup.md).

## Let your agent set it up

Your agent can install the tooling; the key stays with you. Paste this into a
coding agent with shell access:

```text
Set up CE (Context Environments) on this machine:
1. Clone https://github.com/GotinhaAzul/context-environments.
2. Symlink ./ce into a directory on PATH (e.g. ~/.local/bin/ce).
3. Run `ce doctor` and fix what it reports: Docker access, msb, PyYAML, systemd-creds.
4. Create a recipe for this project with `ce new <role> --from development` and show me the YAML.

Stop before `ce login`: I will enter the model key myself.
Never read ~/.ssh, .env files or credential stores.
```

## How it works

1. **Recipe.** A YAML file declares the role: base image, packages, build steps,
   context layers, skills, network policy, harness and logins.
2. **Installs.** The first run builds an OCI image and caches it by a hash of
   base + tools + build + harness. Editing context, skills, model or network
   never triggers a rebuild.
3. **Work.** Each session boots a microVM with the prepared `AGENTS.md`, skills
   and an empty workspace. Exit and it is gone, unless you mounted a project.

### The key never enters the VM

```mermaid
sequenceDiagram
    participant H as Host
    participant C as ce
    participant M as msb
    participant V as microVM
    participant X as msb proxy
    participant P as Provider
    H->>C: encrypted login (systemd-creds)
    C->>M: msb create --secret KEY@provider
    M->>V: placeholder only
    V->>X: request to the provider host
    X->>P: real key substituted
    P-->>V: response
    Note over X: any other host gets secret_policy_denied
```

The key never enters the VM's memory, files or environment, and is never
written to a manifest or lockfile. A compromised agent can spend your quota
while the session lives; it cannot take the key with it.

Caveat: if the provider's API echoed the auth header back in a response, the key
would reach the VM. The current provider does not.

## Recipes

```yaml
spec_version: 1
name: frontend
base: node@sha256:49f7adaf…
tools:
  system: [git, curl, jq]
build:
  - npm install --global pnpm@12.23.0
context:
  - { source: user,    precedence: 0 }   # ~/.config/ce/user
  - { source: role,    precedence: 1 }   # roles/frontend/
  - { source: project, precedence: 2 }   # AGENTS.md in --workspace
limits:
  network: allowlist
  network_allow: [github.com, registry.npmjs.org]
skills: [./skills/frontend]
```

`ce new <name>` writes a commented recipe; `ce check <name>` validates it and
reports warnings. The same file also pins the harness, model and logins.
Full field reference: [docs/recipes.md](docs/recipes.md).

## Harnesses

CE is harness-agnostic by design: a harness is a pinned binary, an entrypoint
and an optional HTTP surface, declared in the recipe.

**OpenCode remains the default** for `ce new`, `development` and `frontend`.
Only OpenCode supports the login proxy and HTTP sessions. Four experimental
recipes add **Codex CLI, Claude Code, Pi and Gemini CLI** with isolated guest
profiles. They start offline, with no provider login and read-only mounts.

```bash
ce plan codex --json                         # local only: no build, VM or login
ce run pi -- pi --version                    # requires Docker/msb/KVM
ce run development --prompt-file task.txt    # native one-shot JSONL, not HTTP
```

See [harnesses](docs/harnesses.md) for exact versions, context and skill
paths, provider limitations and what has been verified.

## Automation

`--headless` starts a persistent sandbox and prints JSON with the API URL,
password and sandbox name:

```bash
out=$(ce frontend --headless)
sandbox=$(jq -r .sandbox <<<"$out")
```

`ce exec`, `ce cp`, `ce logs` and `ce rm` operate on it. Details:
[docs/automation.md](docs/automation.md).

## Status

Early prototype. Five CLI adapters, one login provider (OpenCode Go),
Debian/Ubuntu bases. Not done yet: git credentials, persistent volumes,
recipe registry/signing, and exposing the API beyond loopback.

The idea is the point: fork it and change the parts that do not fit.

## Contributing

Contributions are welcome, especially:

- **harness adapters** — verify guest discovery for the experimental adapters or add your own.
- **login providers** — add an entry to `LOGINS` in `ce` with the environment
  variable, allowed hosts and validation URL.
- **recipes** — real roles, small and reproducible.
- **docs** — the setup, recipe and automation guides.

Run the tests before opening a PR:

```bash
python3 -m unittest discover -s tests -v
```

For a large change, open an issue first so we can agree on the shape.

## Documentation

- [Setup](docs/setup.md) — requirements, install, login, context, run.
- [Recipes](docs/recipes.md) — fields, `ce new`, cache and lockfile.
- [Automation](docs/automation.md) — headless API, exec, copy, cleanup.
- [Agent skill](skills/ce/SKILL.md) — the workflow an agent follows.

## License

[MIT](LICENSE)
