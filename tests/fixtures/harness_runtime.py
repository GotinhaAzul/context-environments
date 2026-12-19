#!/usr/bin/env python3
"""Offline Docker/msb + guest executables, invoked through the actual CE CLI.

Only the explicit msb -e values cross into the synthetic guest. Copy the
materialized files while they exist, and retain them as evidence after 'rm'.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

tool = Path(sys.argv[0]).name
args = sys.argv[1:]
base = Path(sys.argv[0]).absolute().parent.parent
guest = base / "guest"


def append(record):
    with (base / "calls").open("a", encoding="utf-8") as stream:
        print(json.dumps(record), file=stream)


def values(key):
    return [args[i + 1] for i, v in enumerate(args[:-1]) if v == key]


def target(path):
    assert path.startswith("/") and ".." not in Path(path).parts
    return guest / path.lstrip("/")


if tool in ("msb", "docker"):
    append([tool, *args])
if tool == "docker":
    if args[0] == "build":
        shutil.copyfile(values("--file")[0], base / "Dockerfile")
    elif args[0] == "save":
        sys.stdout.buffer.write(b"fake-oci-image")
    else:
        assert args[0] == "info", args
elif tool == "msb":
    if args[:2] == ["image", "inspect"]:
        sys.exit(int(not (base / "loaded").exists()))
    elif args[:2] == ["image", "load"]:
        assert sys.stdin.buffer.read() == b"fake-oci-image"
        (base / "loaded").touch()
    elif args[0] == "create":
        if guest.exists():
            shutil.rmtree(guest)
        for path in values("--mkdir"):
            target(path).mkdir(parents=True, exist_ok=True)
        for flag in ("--copy-file", "--copy-dir"):
            for mapping in values(flag):
                src, dst = mapping.rsplit(":", 1)
                dst = target(dst)
                if flag == "--copy-dir":
                    shutil.copytree(src, dst)
                else:
                    shutil.copyfile(src, dst)
        if (base / "fail-create").exists():
            sys.exit(12)
        print("created a fixture sandbox", file=sys.stderr)
    elif args[0] == "exec":
        env = dict(pair.split("=", 1) for pair in values("-e"))
        cmd = args[args.index("--") + 1:]
        assert cmd[0] in ("opencode", "codex", "claude", "pi", "gemini", "probe")
        # Use a real child process, never a provider command from PATH.
        exe = base / "bin" / cmd[0]
        env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.defpath
        status = subprocess.run([exe, *cmd[1:]], cwd=target(values("-w")[0]), env=env)
        sys.exit(status.returncode)
    else:
        assert args[0] in ("stop", "rm"), args
else:
    data = sys.stdin.buffer.read()
    # Store digests, not the task itself, even in test evidence.
    record = {
        "argv": [tool, *args],
        "env": dict(os.environ),
        "cwd": "/" + str(Path.cwd().relative_to(guest)),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    (base / "child.json").write_text(json.dumps(record))
    if (base / "fail-guest").exists():
        print('{"incomplete":', end="")
        sys.exit(17)
    if tool == "claude":
        print('{"type":"result","result":"ok"}')
    elif tool == "gemini":
        print('{"response":"ok","stats":{}}')
    else:
        print('{"type":"start"}')
        print('{"type":"end"}')
