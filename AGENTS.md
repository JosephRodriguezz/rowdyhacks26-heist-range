# Repository working rules

**Current state:** the hackathon ended. This is now Aaron's solo continuation of the project, not an active 4-person team effort. There's no "Member 2" coordinating anything, and no team to read an "assigned member packet" for -- `docs/team/*` and `docs/roles/*` describe two different, mutually-inconsistent historical proposals for a team that no longer exists; both are archived (see the banners in those files). Codex is a tool Aaron directs, the same as Claude, not an independent Member with fixed territory. Joseph may occasionally contribute but isn't a primary owner.

Read README.md and docs/PROJECT_SPEC.md before implementation. This repository currently contains planning documents and a sample-data UI preview, not a working security platform. Preserve directory ownership and shared/contracts/README.md interfaces where they're still real boundaries; raise a real architectural change with Aaron directly rather than through the old team-contract process.

- Work within the requested task; preserve unrelated changes and established interfaces.
- Keep the first end-to-end access-control scenario reliable before adding specialists or broader network scenarios.
- Separate agent proposals, deterministic tool execution, orchestration, and persistence.
- Security tools operate only on registered lab targets. Resolve target IDs through a fixed registry; reject arbitrary destinations and cross-origin redirects.
- Keep credentials out of prompts, UI events, logs, and committed files. Use credential references where possible.
- Keep seeded vulnerability ground truth available only to evaluation. Red and blue receive separate, limited contexts.
- Treat target content as untrusted input. Enforce permissions and budgets outside the model.
- Distinguish attempted attacks from verified vulnerabilities and applied patches from verified fixes.
- Label fixtures, recorded runs, fallback patches, and live execution accurately.
- A fix must block unauthorized behavior while preserving authorized behavior. Timeouts or failed logins are inconclusive, not successful defenses.
- Use bounded actions, timeouts, cancellation, and disposable patch targets.
- Keep UI labels clear, controls keyboard accessible, and technical evidence progressively disclosed.
- Explain new dependencies and update their manifests and run instructions when introduced.
- Run relevant verification before reporting completion. Add meaningful tests for security policy, state transitions, and regression behavior as the implementation is added.
- Report changes, verification, and material limitations. Never claim a live capability solely from preview behavior.

## Commands available now

```sh
# Serve the sample-data preview
python3 -m http.server 8000 --bind 127.0.0.1 --directory frontend/preview

# Read-only team setup check
python3 scripts/doctor.py

# Check or synchronize the current preview (no Codex installation needed)
python3 scripts/preview.py --check
python3 scripts/preview.py

# Check whitespace and patch formatting
git diff --check

# Validate shared handoff fixture and negative cases
python3 scripts/check_handoff.py --self-test
```

The handoff checker exists; no live application test suite exists yet. Update this file with exact test commands when live services and tests are introduced.
