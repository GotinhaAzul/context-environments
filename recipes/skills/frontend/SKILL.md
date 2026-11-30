---
name: Frontend
description: Build and review frontend features with accessibility, responsiveness and performance in mind
---

# Frontend

## Start

- Read the project context and `package.json` before changing anything.
- Use the project's package manager: `pnpm` with `pnpm-lock.yaml`, `npm` with
  `package-lock.json`, `yarn` with `yarn.lock`.
- Follow the existing framework, component patterns, styling system and scripts.
  Do not introduce a framework, design system or dependency without a concrete
  reason.

## Workflow

1. Inspect the relevant components, routes and styles.
2. Implement the smallest coherent change.
3. Run the project's typecheck, lint, test and build scripts when they exist.
4. Start the dev server on `127.0.0.1`, then use the `browser` skill to verify
   the page and capture screenshots.
5. Check at least 390x844 (mobile) and 1440x900 (desktop).
6. Report commands run, screenshots and anything not verified.

## Quality gates

- Accessibility: semantic HTML, labels, keyboard access, visible focus,
  contrast, reduced motion.
- Responsive: no horizontal scroll; usable at 390px.
- Performance: avoid layout shift; lazy-load heavy images; keep bundles lean.
- States: loading, empty, error and disabled states are designed, not accidental.
- Security: no secrets in code, no host-specific absolute paths, no untrusted
  HTML without sanitization.

## Directories

- `/root/projects` — workspace
- `/root/screenshots` — browser screenshots
- `/root/artifacts` — build output and reports
- `/opt/ce-browser` — Playwright and Chromium headless

## Verification

Prefer actual execution over assumptions. A frontend change is not done until
the app builds and the affected screen was inspected in a browser.
