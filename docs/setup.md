# Setup

## Requirements

- Linux x86-64 with KVM. microsandbox runs real microVMs, not containers.
- [Docker](https://docs.docker.com/engine/install/), with your user in the
  `docker` group (log in again after `usermod -aG docker $USER`).
- [microsandbox](https://github.com/superradcompany/microsandbox) `msb` **0.8 or
  newer** — protected secrets need `msb create --secret`.
- Python 3.10+ with PyYAML (`pip install pyyaml`, or your distro's package).
- `systemd-creds` (systemd 256+) to encrypt logins. Optional: without it the key
  is stored in a `0600` file instead.

Run `msb` lifecycle commands (`ce stop`, `ce rm`, `ce exec`) in the same
docker-group context that created the sandbox. If the shell started before the
group was added, use `newgrp docker` or log in again; otherwise msb can fail with
`cannot prove runtime ownership`.

## Install

```bash
git clone https://github.com/GotinhaAzul/context-environments.git
cd context-environments
ln -s "$PWD/ce" ~/.local/bin/ce      # any directory on your PATH works
ce doctor
```

`ce doctor` checks Docker, msb, secret support, systemd-creds, your context
layer, logins and recipes, and tells you what to fix. It also checks whether
the user running CE can access `/dev/kvm`. If you are only running
digest-pinned recipes whose images are already cached, use `ce doctor --cached`
to check the local runtime without requiring Docker:

```
[ok ] KVM (local VM runtime): /dev/kvm
[ok ] Docker (image builds): 29.9.2
[ok ] msb: msb 0.8.3
[ok ] msb --secret: protected secrets available
[ok ] systemd-creds: encrypted logins
[-- ] login opencode-go: missing — `ce login opencode-go`
```

## Log in

The only built-in login today is **OpenCode Go**. Get a key from your
[OpenCode Go](https://opencode.ai/auth) account, then:

```bash
ce login
```

The prompt doesn't echo what you type. CE checks the key against `opencode.ai`
(a rejected key is not saved), encrypts it with `systemd-creds --user`, and
stores it in `~/.config/ce/logins/`. For scripts:

```bash
printf %s "$KEY" | ce login opencode-go --stdin
```

Other login commands:

```bash
ce logins            # state and source, never the key itself
ce logins --check    # test the stored key against the provider
ce logout opencode-go
```

If `OPENCODE_API_KEY` is set in your shell, it takes precedence over the stored
login. Adding another provider means adding an entry to `LOGINS` in `ce`: the
environment variable, the hosts that may receive the key, and a validation URL.

## Tell the agent about you (optional)

Put Markdown files in `~/.config/ce/user/` (for example `AGENTS.md` with "reply
briefly, use Conventional Commits"). Every session loads them as the **user**
context layer. Until that directory exists, the example in
[`user/AGENTS.md`](../user/AGENTS.md) is used:

```bash
mkdir -p ~/.config/ce/user && cp user/AGENTS.md ~/.config/ce/user/
```

## Run

```bash
ce recipes                        # what's available
ce development                    # an agent TUI with git and curl
ce frontend --workspace .         # mount the current directory at /root/projects
ce run development -- git --version            # one-off command, then destroy
ce frontend --model <provider>/<model>         # override the recipe's model
```

The first run of a recipe builds its image (a few minutes for `frontend`);
later runs start in seconds.
