---
name: Browser Review
description: Inspect a running page with headless Chromium, screenshots and console errors
---

# Browser Review

Chromium headless and Playwright are already installed. The microVM is the
isolation boundary; the script uses `--no-sandbox` because the guest runs as
root. Do not reuse that flag outside this environment.

## Screenshot

With the dev server listening on `127.0.0.1`:

```bash
node /root/.config/opencode/skills/browser/scripts/screenshot.cjs \
  http://127.0.0.1:5173 \
  /root/screenshots/home-desktop.png \
  1440 900
```

Mobile:

```bash
node /root/.config/opencode/skills/browser/scripts/screenshot.cjs \
  http://127.0.0.1:5173 \
  /root/screenshots/home-mobile.png \
  390 844
```

The script prints the screenshot path and any console/page errors. It exits 2
when it captured browser errors. Read the PNG with the `read` tool to inspect
the rendering.

## Dev server

Use the project's script, bound to loopback:

```bash
pnpm dev --host 127.0.0.1 >/tmp/dev.log 2>&1 &
# or: npm run dev -- --host 127.0.0.1
```

Wait for the server to print its URL, then screenshot. Check the log if the
page fails to load. Do not expose the dev server on `0.0.0.0` unless the task
requires it.

## What to verify

- Page loads without console errors or unhandled rejections.
- Layout at 390x844 and 1440x900; no horizontal scroll.
- Keyboard focus order and visible focus.
- Images and fonts load (or fail gracefully).
- Loading, empty and error states when applicable.

The browser cannot be opened headed in this VM; screenshots and the DOM are
the verification surface.
