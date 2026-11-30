# CE — Context Environments

> **This is an idea, not a product.** CE is a working prototype of what
> coding-agent environments could be. Expect rough edges; everything here — the
> recipe format, the context layers, the secret proxy — is meant to be changed.
> Fork it, rewrite it, make it yours.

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
  Run `msb` lifecycle commands (`ce stop`, `ce rm`, `ce exec`) in the same
  docker-group context that created the sandbox: if the shell started before the
  group was added, use `newgrp docker` or log in again, otherwise msb can fail
  with `cannot prove runtime ownership`.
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
[ok ] msb --secret: protected secrets available
[ok ] systemd-creds: encrypted logins
[-- ] login opencode-go: missing — `ce login opencode-go`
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
briefly, use Conventional Commits"). Every session loads them as the **user**
context layer. Until that directory exists, the example in
[`user/AGENTS.md`](user/AGENTS.md) is used; copy it as a starting point:

```bash
mkdir -p ~/.config/ce/user && cp user/AGENTS.md ~/.config/ce/user/
```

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
description: "Frontend development with Node, pnpm and headless Chromium"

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
this repo's `recipes/`, and any directory in `$CE_RECIPE_PATH`.

The `user` and `role` layer contents are inlined into the generated `AGENTS.md`
(`## User preferences` and `## Role rules`), so the agent follows them without
having to open a file. The `project` layer stays referenced because it is
untrusted input.

### Create your own

```bash
ce new data-tools
```

It asks a few questions, each with a default you can accept with Enter: a
description, a base image (`ubuntu`, `node`, `python` or any Debian/Ubuntu
image), extra packages, extra hosts the agent may reach, the model, and whether
to add a role-rules file or a skill. It pins the base image by digest, writes a
commented recipe to `~/.config/ce/recipes/data-tools.yaml`, and checks it.

```
~/.config/ce/recipes/
├── data-tools.yaml             # the recipe
├── roles/data-tools/AGENTS.md  # rules for this role (the "role" layer)
└── skills/data-tools/SKILL.md  # optional skill installed into OpenCode
```

Then edit, check, and run:

```bash
ce check data-tools           # summary + warnings (unpinned base, missing login, open network…)
ce check data-tools --build   # also build the image
ce data-tools --workspace ~/code/my-project
```

Other ways to start:

```bash
ce new my-frontend --from frontend      # copy an existing recipe and adapt it
ce new ci-runner -y --base node --package make --allow api.example.com --role
```

`-y` skips the questions and uses the flags plus defaults, which is handy for
scripts and for other agents.

### Recipe fields

| Field | Meaning |
|---|---|
| `spec_version`, `name`, `version`, `description` | identity; `name` is `a-z0-9-` |
| `base` | OCI image, ideally `image@sha256:…`; Debian/Ubuntu (packages use `apt`) |
| `tools.system` | apt packages baked into the image |
| `build` | shell steps baked into the image, in order |
| `workspace.guest` / `mode` / `dirs` | where the agent works, `rw`/`ro`, extra directories to create |
| `context` | layers `user`, `role`, `project` with a `precedence` (higher wins) |
| `limits.network` | `none`, `allowlist` (+ `network_allow`) or `open` |
| `agent.harness` / `version` / `model` | `opencode`, a pinned version, `provider/model` |
| `logins` | logins handed over as placeholders, e.g. `[opencode-go]` |
| `skills` | directories with a `SKILL.md`, relative to the recipe |

The image is cached by a hash of `base + tools.system + build + agent`, so
editing context, skills, model or network never triggers a rebuild. Every run
writes a `context-env.lock` (into the mounted workspace, or the session cache)
recording exactly which image, layers and skills the session got.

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

This is an early release: one harness (OpenCode 2.4.3), one login provider
(OpenCode Go), and Debian/Ubuntu images only. Not done yet: git credentials
(the same secret mechanism can carry a `GH_TOKEN`), persistent volumes, recipe
imports/registry/signing, and exposing the API beyond loopback. Adding a login
provider means adding an entry to `LOGINS` in `ce` (environment variable,
allowed hosts, validation URL).

Caveat on the login guarantee: the agent can't read the key, but if the
provider's API ever echoed the auth header back in a response, the key would
reach the VM. OpenCode Go's API doesn't.

## License

[MIT](LICENSE)
