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
  harness: opencode                        # default for generated recipes
  version: "2.4.3"
  model: opencode-go/deepseek-v4.1-flash

logins: [opencode-go]
skills: [./skills/frontend, ./skills/browser]
```

Recipes are found by name in the current directory, `~/.config/ce/recipes/`,
this repo's `recipes/`, and any directory in `$CE_RECIPE_PATH`.

The `user` and `role` layer contents are inlined into OpenCode's generated `AGENTS.md`
(`## User preferences` and `## Role rules`), so the agent follows them without
having to open a file. The `project` layer stays referenced because it is
untrusted input. See [harnesses](harnesses.md) for other profile layouts.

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

A copied recipe preserves YAML values, but uses normalized YAML formatting
rather than copying comments. Relative skill paths continue to point at the
original skills. The destination YAML is validated before publication.
`--force` replaces an existing valid recipe only after that validation and
does not overwrite customized destination role rules or skill files.

### Experimental frontend image

`ce build frontend-slim` is an opt-in to install Chromium Headless Shell without
the full Chromium browser. The regular `frontend` recipe is unchanged. The
slim variant uses the same browser skill, which launches Chromium headless
without a custom channel. It does not promise compatibility with headed or
custom-channel workflows.

To compare on a KVM-capable host, build both recipes with the same Docker and
Microsandbox versions and compare their resulting image sizes. Start a test
session with each and run the browser skill against the same fixture at the
mobile and desktop viewports. Check the PNG, fonts, images, and console-error
reporting. Keep the full `frontend` recipe if the slim image fails any required
workflow. A Playwright dry-run is not a measurement of image size or a visual
smoke test.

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
| `agent.harness` / `version` / `model` | adapter, pinned version, native model ID (`provider/model` on OpenCode) |
| `agent.provider` | Pi only; optional provider name, requires `agent.model` |
| `logins` | logins handed over as placeholders, e.g. `[opencode-go]` |
| `skills` | directories with a `SKILL.md`, relative to the recipe |

## Cache and lockfile

The image is cached by a hash of `base + tools.system + build + agent`, so
editing context, skills, model or network never triggers a rebuild.

After successful VM creation, `ce` writes its lockfile atomically (in a
writable mounted workspace or the session cache by default). Headless mode
also waits until the API is ready. A failed start does not replace a workspace
lock. Published layer hashes describe the bytes copied into the guest.

Cold builds of the same Installs key are coordinated within one CE cache
directory. A missing or invalid cache marker is reported with `--no-build`
and repaired on a normal build; a digest-pinned cache hit needs no Docker
daemon.
