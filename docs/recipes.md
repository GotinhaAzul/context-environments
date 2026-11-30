# Recipes

A recipe is the whole definition of a role: base image, tools, context layers,
skills, network policy, harness and logins. `recipes/frontend.yaml`, trimmed:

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
  - { source: role,    precedence: 1 }     # recipes/roles/<name>/
  - { source: project, precedence: 2 }     # AGENTS.md in --workspace

limits:
  network: allowlist                       # none | allowlist | open
  network_allow: [github.com, registry.npmjs.org, opencode.ai]

agent:
  harness: opencode                        # native adapter today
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

## Create your own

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
└── skills/data-tools/SKILL.md  # optional skill installed into the agent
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

## Recipe fields

| Field | Meaning |
|---|---|
| `spec_version`, `name`, `version`, `description` | identity; `name` is `a-z0-9-` |
| `base` | OCI image, ideally `image@sha256:…`; Debian/Ubuntu (packages use `apt`) |
| `tools.system` | apt packages baked into the image |
| `build` | shell steps baked into the image, in order |
| `workspace.guest` / `mode` / `dirs` | where the agent works, `rw`/`ro`, extra directories to create |
| `context` | layers `user`, `role`, `project` with a `precedence` (higher wins) |
| `limits.network` | `none`, `allowlist` (+ `network_allow`) or `open` |
| `agent.harness` / `version` / `model` | the harness adapter, a pinned version, `provider/model` |
| `logins` | logins handed over as placeholders, e.g. `[opencode-go]` |
| `skills` | directories with a `SKILL.md`, relative to the recipe |

## Cache and lockfile

The image is cached by a hash of `base + tools.system + build + agent`, so
editing context, skills, model or network never triggers a rebuild.

Every run writes a `context-env.lock` (into the mounted workspace, or the
session cache) recording exactly which image, layers and skills the session got.
