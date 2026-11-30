# CE — Context Environments

**One command gives a coding agent a fresh, disposable microVM that already has
the right tools, your preferences, its skills, and a working model login, but
never sees your API key.**

```bash
ce login          # once: paste your OpenCode Go key (hidden, stored encrypted)
ce frontend       # OpenCode in a microVM with Node, pnpm, headless Chromium
```

## Why this exists

Running an AI coding agent directly on your machine has two problems that pull
in opposite directions:

- **It's too powerful.** The agent can read your SSH keys, browser profiles and
  `.env` files, and reach any host on the internet. One bad prompt injection
  in a README or issue, and that access works against you.
- **It's too blank.** A clean container fixes the blast radius, but then every
  session starts from zero: install the tools, re-explain your conventions, log
  in to the model provider again (which usually means copying the API key
  *into* the sandbox, where the agent can read it).

CE treats an agent environment as a **recipe**, a small YAML file that says
what the role needs, and turns it into an isolated microVM:

| You declare | CE provides |
|---|---|
| base image, packages, build steps | a cached OCI image (built once, reused by hash) |
| the agent harness and version | OpenCode installed from a pinned, SHA256-verified release |
| context layers and skills | `AGENTS.md` with your preferences, the role's rules, skills |
| network allowlist | everything else is blocked |
| `logins: [opencode-go]` | the agent can **use** your key but cannot **read** it |

Each session is disposable: when you exit, the VM and everything in it are
gone, unless you mounted a project directory.

### How the login stays secret

```
host                                  microVM
────                                  ───────
~/.config/ce/logins/opencode-go.cred  OPENCODE_API_KEY=$MSB_OPENCODE_API_KEY
  (systemd-creds, bound to                     │  (only a placeholder)
   this host and user)                         ▼
        │                              OpenCode → https://opencode.ai
        ▼                                      │
   ce ──env──► msb create --secret ─► TLS proxy swaps placeholder → real key
                                       only for opencode.ai; any other host
                                       gets "secret_policy_denied"
```

The key never enters the VM's memory, files or environment, never appears in a
command line, and is never written to a manifest or lockfile. A compromised
agent can spend your quota on `opencode.ai` while the session lives, but it
can't take the key with it.

## Setup

### 1. Requirements

- Linux x86-64 with KVM (microsandbox runs real microVMs)
- [Docker](https://docs.docker.com/engine/install/): your user must be in the
  `docker` group (log in again after `usermod -aG docker $USER`)
- [microsandbox](https://github.com/superradcompany/microsandbox) `msb`
  **0.8 or newer** (protected secrets need `msb create --secret`)
- Python 3.10+ with PyYAML (`pip install pyyaml`, or your distro's package)
- `systemd-creds` (systemd 256+) to encrypt logins. Optional: without it the
  key is stored in a `0600` file instead

### 2. Install

```bash
git clone https://github.com/GotinhaAzul/context-environments.git
cd context-environments
ln -s "$PWD/ce" ~/.local/bin/ce      # any directory on your PATH works
ce doctor
```

`ce doctor` checks Docker, msb, secret support, systemd-creds, your context
layer, logins and recipes, and tells you what to fix:

```
[ok ] docker: 29.9.2
[ok ] msb: msb 0.8.3
[ok ] msb --secret: segredos protegidos disponíveis
[ok ] systemd-creds: logins cifrados
[-- ] login opencode-go: ausente — `ce login opencode-go`
```

### 3. Log in to OpenCode Go

Get an API key from your [OpenCode Go](https://opencode.ai/auth) account, then:

```bash
ce login
```

The prompt doesn't echo what you type. CE checks the key against `opencode.ai`
(a rejected key is not saved), encrypts it with `systemd-creds --user`, and
stores it in `~/.config/ce/logins/`. For scripts:
`printf %s "$KEY" | ce login opencode-go --stdin`.

Other login commands:

```bash
ce logins            # state and source, never the key itself
ce logins --check    # test the stored key against the provider
ce logout opencode-go
```

If `OPENCODE_API_KEY` is set in your shell, it takes precedence over the stored
login.

### 4. Tell the agent about you (optional)

Put Markdown files in `~/.config/ce/user/` (for example `AGENTS.md` with "reply
in Portuguese, use Conventional Commits"). Every session loads them as the
**user** context layer. Until that directory exists, the example in `user/` is
used.

### 5. Run

```bash
ce recipes                        # what's available
ce development                    # OpenCode TUI: git, curl
ce frontend --workspace .         # mount the current directory at /root/projects
ce run development -- git --version            # one-off command, then destroy
ce frontend --model opencode-go/glm-5.3        # override the model
```

The first run of a recipe builds its image (a few minutes for `frontend`);
later runs start in seconds.

## Recipes

A recipe is the whole definition of a role. `recipes/frontend.yaml`, trimmed:

```yaml
spec_version: 1
name: frontend
version: 0.1.0
description: "Desenvolvimento frontend com Node, pnpm e Chromium headless"

base: node@sha256:49f7adaf…               # pinned base image
tools:
  system: [git, curl, ca-certificates, jq]
build:
  - npm install --global pnpm@12.23.0

workspace:
  guest: /root/projects
  dirs: [/root/screenshots, /root/artifacts]

context:                                   # higher precedence wins conflicts
  - { source: user,    precedence: 0 }     # ~/.config/ce/user
  - { source: role,    precedence: 1 }     # recipes/role/
  - { source: project, precedence: 2 }     # AGENTS.md in --workspace

limits:
  network: allowlist                       # none | allowlist | open
  network_allow: [github.com, registry.npmjs.org, opencode.ai]

agent:
  harness: opencode
  version: "2.4.3"
  model: opencode-go/deepseek-v4.1-flash

logins: [opencode-go]
skills: [./skills/frontend, ./skills/browser]
```

Recipes are found by name in the current directory, `~/.config/ce/recipes/`,
this repo's `recipes/`, and any directory in `$CE_RECIPE_PATH`. Copy one and
edit it to make a new role.

## Driving it from another agent

`--headless` starts the VM with the OpenCode server inside and prints JSON for
an outside agent or script:

```bash
out=$(ce frontend --headless)
sandbox=$(jq -r .sandbox <<<"$out")
curl -u "opencode:$(jq -r .api_password <<<"$out")" "$(jq -r .api_url <<<"$out")/api/session"

ce exec "$sandbox" -- sh -c 'cd /root/projects && pnpm test'
ce cp "$sandbox:/root/screenshots/home.png" ./home.png
ce rm "$sandbox"          # or: ce rm --all
```

The API listens only on `127.0.0.1`. [`skills/ce/SKILL.md`](skills/ce/SKILL.md)
teaches an agent the full workflow.

## Status and limits

This is an MVP: one harness (OpenCode 2.4.3) and one login provider (OpenCode
Go), and `apt`-based images only. Not done yet: git credentials (the same
secret mechanism will carry a `GH_TOKEN`), persistent volumes, recipe
imports/registry/signing, and exposing the API beyond loopback. Adding a login
provider means adding an entry to `LOGINS` in `ce` (environment variable,
allowed hosts, validation URL).

The CLI messages are in Portuguese. The full reference, in Portuguese, is in
[`docs/referencia.md`](docs/referencia.md).
