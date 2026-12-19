# Harnesses and one-shot tasks

OpenCode is still the default for generated recipes. Omitting the harness
entirely still means a plain shell. **The four other adapters are experimental.**
Their sample recipes are offline and use a read-only project mount. They stage
the native profile and start the CLI; a successful model response is *not*
expected from an offline recipe.

## Inspect, then run

```sh
ce plan codex --json
ce plan claude --workspace ./fixture --json
ce plan pi --model local-model --json
ce plan gemini --json

# With KVM, Docker and msb 0.8+ (downloads a release on a cold build):
ce run codex -- codex --version
ce run pi -- pi --version
ce run claude -- claude --version
ce run gemini -- gemini --version

# Interactive OpenCode, or a single task on its configured provider:
ce development
ce run development --prompt-file ./task.txt
printf '%s\n' 'Describe the workspace.' | ce run development --prompt-file -
```

`ce plan` reads local recipe/context/skill files, never resolves image tags,
reads login values, executes build steps, or starts a VM. It reports the planned
guest paths, supported modes, layer sizes/hashes, policy, configured login
names and launch argv. A null image key means a tag still needs resolution.
A destination in this plan or the manifest is **not proof of discovery**.

To customize an experimental recipe, use `ce new review --from codex`, edit its
YAML and run `ce check review`. Use native model identifiers in `agent.model`
or `--model`; only OpenCode requires `provider/model`. Pi also accepts a separate
`agent.provider` with `agent.model`. Changing model, workspace or context does
not rebuild the image. Use `ce run <recipe> -- <command> ...` for explicit
arguments; the new adapters have fixed default entrypoints.

## Contracts

All entries target Linux x86-64. Paths below are relative to the guest's
`/root`; each skills path receives `<id>/SKILL.md` and its supporting files.
The links go to upstream releases with the pinned artifact or package metadata.

| Recipe / release | Guide | Skills | One-shot stdout |
|---|---|---|---|
| [OpenCode 2.4.3](https://github.com/anomalyco/opencode/releases/tag/v2.4.3) (`development`, `frontend`) | `.config/opencode/AGENTS.md` | `.config/opencode/skills` | JSONL |
| [codex 0.178.0](https://github.com/openai/codex/releases/tag/rust-v0.178.0) | `.codex/AGENTS.md` | `.agents/skills` | JSONL |
| [claude 2.1.348](https://github.com/anthropics/claude-code/releases/tag/v2.1.348) | `.claude/CLAUDE.md` | `.claude/skills` | JSON |
| [pi 1.10.0](https://github.com/earendil-works/pi/releases/tag/v1.10.0) | `.pi/agent/AGENTS.md` | `.pi/agent/skills` | JSONL |
| [gemini 0.74.0](https://registry.npmjs.org/@google/gemini-cli/0.74.0) | `.gemini/GEMINI.md` | `.gemini/skills` | JSON |

The adapter registry is closed: no Python plugins or custom release URLs in
YAML. The new installers require glibc, curl, ca-certificates, tar and gzip.
Each checks the release archive **before** extraction and verifies the reported
version. Codex, Claude and Pi use SHA-256 from release metadata. Gemini uses
the npm bundle's SHA-512 integrity and requires Node 20+ in its image, not
on the host. It does not run npm lifecycle scripts or install optional packages.
The install plan is hashed for new adapters; the legacy OpenCode cache key is
unchanged. Pinning an archive does not pin apt or arbitrary recipe build steps.

All new adapters receive a guest-only profile. Their guides reference the
project instead of inlining it. User and role text above 16 KiB combined
stays in the referenced layer files rather than inflating the guide. Native
workspace discovery, trust prompts and permission rules still apply. A
Markdown preference is not an access control: review any custom image, build
steps, skills and mount contents before use.

## Transport, authentication and limits

`--prompt-file PATH` (or `-` for stdin) accepts nonempty UTF-8 up to 8 MiB,
not NUL bytes. It is exclusive with `--headless`, `--api-port` and a trailing
command. CE uses [msb exec --stream](https://github.com/superradcompany/microsandbox/blob/v0.8.0/crates/cli/lib/commands/exec.rs)
without a PTY. The prompt is not interpolated, passed in host argv or written
to the lock. Treat CLI output, VM logs and retained sessions as sensitive.
Check both the process exit status and the native final event; CE forwards
partial output unchanged and does not synthesize completion records.

- [OpenCode](https://opencode.ai/docs/cli/commands/) runs standalone. Only its
  `--headless` path opens the existing HTTP session and prints session JSON.
- [Codex](https://developers.openai.com/codex/noninteractive/) uses
  `exec --json --ephemeral -`. Mount a disposable **Git repository**; CE never
  skips the repository check or grants project trust. See the native
  [guide](https://developers.openai.com/codex/guides/agents-md/) and
  [skills](https://developers.openai.com/codex/skills/).
- [Claude](https://code.claude.com/docs/en/cli-reference) uses print mode with
  JSON and no session persistence. Native [memory](https://code.claude.com/docs/en/memory)
  and [skills](https://code.claude.com/docs/en/skills) remain distinct.
- [Pi](https://github.com/earendil-works/pi/blob/v1.10.0/packages/coding-agent/docs/cli.md)
  uses JSON events without a session. Its [profile](https://github.com/earendil-works/pi/blob/v1.10.0/packages/coding-agent/docs/configuration.md)
  is not the host agent directory, and CE does not auto-trust project extensions.
- [Gemini](https://geminicli.com/docs/cli/headless/) uses non-TTY stdin with JSON.
  Its [guide](https://geminicli.com/docs/cli/gemini-md/) and
  [skills](https://geminicli.com/docs/cli/skills/) use the guest home.

OpenCode Go is the only integrated provider. The new adapters reject recipe
logins and `--login` before loading credentials; CE does not import host
harness profiles. Do not mount your home, credential files or Docker socket,
disable a sandbox, or grant blanket permissions to make a smoke test pass.

## Verification boundary

`python3 -m unittest discover -s tests -v` exercises the CLI with executable
doubles, actual piped input, temporary files, and tiny synthetic archives.
No model account or live microVM is involved. For a real smoke test, use an
isolated KVM host and inspect version, guest paths, native discovery, trust,
stream termination, interruption and cleanup with a disposable project.
Only enable a new provider after separately validating its proxy and egress
contract. Do not infer authenticated compatibility from `--version`.
