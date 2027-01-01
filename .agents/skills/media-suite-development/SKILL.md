---
name: media-suite-development
description: Plan focused verification and release scope for Media Suite source changes, overlapping app releases, publisher failures and update verification. Excludes draft artwork and advice-only design discussions.
---

# Suite changes

Read the main checkout's running list, shared decisions and project instructions. Inspect the current release configs, branch, release request and upstream head. Keep user changes and private evidence separate. For a partial checkout find the actual module the release uses. Never assemble an update by copying a generated payload into chat.

## Sharing verification

Start with the action the user should be able to complete. The specialist records the tested revision or input hashes, environment, fixture, exact check, result and remaining gap in the existing work record. Send a link and the decision needed when the next owner can act.

The integrator checks whether those inputs, dependencies, environment and requested behavior still match. Reuse a passing check only inside its proven scope. Rerun the affected checks for changed or uncertain inputs, conflicting results or an unexplained failure. Always test the integration boundary in the selected build. A passing isolated experiment cannot establish that a launcher, upgrade or saved state works. Retain required safety, recovery, CI and publication checks.

## Development and release

1. Reproduce the failure with the smallest relevant fixture. Locate the first point where inputs, saved state, UI or packaging diverge. Consider stale data and versions, alternate entry points, error exits, interrupted operations and identity changes before asking the user to diagnose. Resolve demonstrated causes. Preserve an example that would have failed before the fix.
2. Run `python tools/suite-review/review.py scope origin/main` from the isolated source checkout. Treat the result as a lower bound. Inspect shared assets, release dependencies, renamed files, actual config membership and any unclassified paths. A companion change can change the bundled Workbench ZIP. A skills-only change requires no application version bump.
3. Record the tested source commit or input hashes, fixture, command, observable result and boundary checked. Reuse prior passing evidence for identical inputs and conditions. Use a browser for affected UI. Exercise changed recovery boundaries on disposable data, including interrupted operations, linked identities and restored history. Give long jobs visible progress. Avoid repeating the release pipeline locally when CI owns it.
4. For an authorized release follow [publishing](../../../tools/PUBLISHING.md) and the current project rules. Check other publishers before pushing. Never force a branch or weaken a check. Distinguish failed build, successful push pending verification, and verified downloads. Keep the final receipt. For tooling alone compare the remote commit and exact file bytes, with no application publication. Report any unverified limit and update the running list.
