# Automation

`--headless` creates a persistent sandbox, starts the agent's HTTP server inside
and prints one JSON document on stdout for an outside agent or script.
Pull, build, and image import progress go to stderr, including on the first
run:

```bash
out=$(ce frontend --headless)
sandbox=$(jq -r .sandbox <<<"$out")
api=$(jq -r .api_url <<<"$out")
pass=$(jq -r .api_password <<<"$out")

curl -fsS -u "opencode:$pass" "$api/api/info" | jq .
curl -fsS -u "opencode:$pass" "$api/api/session" | jq .
```

Fields include `sandbox`, `api_url`, `api_user`, `api_password`, `api_job`,
`workspace`, `screenshots`, `artifacts`, `recipe`, `image` and `skills`.

- The API binds to `127.0.0.1` on the host and needs Basic auth.
- Use `--api-port 4099` to pick the host port; otherwise a free one is chosen.
- The password is also stored in `~/.cache/ce/sessions/<sandbox>.json` with mode
  `0600`; `ce ls --json` redacts it.
- `ce logs <sandbox>` includes the generated password — treat it as a secret.
- `ce ls --json` combines runtime sessions with local metadata for both
  headless and `--keep` runs. The `present` field means the sandbox exists
  (including stopped sandboxes), not that it is running. It can be `null`
  when an older or unavailable runtime cannot confirm existence.

## Operate a running sandbox

```bash
ce exec "$sandbox" -- sh -c 'node --version; pnpm --version'
ce exec "$sandbox" -- sh -c 'ls -la /root/projects'

ce cp "$sandbox:/root/screenshots/home.png" ./home.png
ce cp ./local.txt "$sandbox:/root/projects/local.txt"

ce stop "$sandbox"      # stop, keep metadata
ce rm "$sandbox"        # stop/force-remove and delete metadata
ce rm --all             # every ce-* sandbox
```

`ce exec` does not invoke a shell unless you pass `sh -c`; commands after `--`
are argv, so quoting is the caller's responsibility.

The API is experimental. With a provider login in the recipe, generation works
out of the box; the model itself is external — the VM contains the harness and
context, not the weights.

## From an agent

[`skills/ce/SKILL.md`](../skills/ce/SKILL.md) teaches an agent the full workflow:
recipe creation, headless sessions, exec, file copy, screenshots and cleanup.

If a headless session must not leak, clean it up even on failure:

```bash
sandbox=
cleanup() {
  if [ -n "$sandbox" ]; then
    ce rm "$sandbox" >/dev/null 2>&1 || msb rm -f "$sandbox" >/dev/null 2>&1
  fi
}
trap cleanup EXIT

out=$(ce frontend --headless)
sandbox=$(jq -r .sandbox <<<"$out")
# ... use sandbox ...
```
