# Local security and owner actions

Scope is f892007 and the uncommitted remediation. The GitHub connector reported public visibility. This repository is unsuitable for public API hosting. Historical access and credential validity are unknown.

## A01 · Reachable history

A metadata-only walk of 80 main revisions found the following classes. The endpoints identify the oldest and newest matching snapshots in traversal order. Counts include unchanged copies across commits.

| Class | First | Last | Snapshots |
|---|---|---|---:|
| Environment configuration | e79cfc5 | d34b2b3 | 22 |
| SQLite store | e79cfc5 | 74b77dd | 12 |
| Journal sidecars | e6e15ba | 74b77dd | 2 |
| Portable backup directory | 9d3a348 | a712763 | 12 |
| Saved browser source directory | 74b77dd | 36722de | 14 |

The [prior assessment](../SECURITY.md) identified six backup versions and populated tables in five. Prior signature matches indicate possible credential exposure. This pass did not extract private values. The current tip lacks these artifacts. Public history still exposes the older revisions. No evidence here establishes who accessed them.

Owner action is urgent. Restrict visibility if approved, invalidate affected sessions and rotate possible credentials privately, examine access logs and assess financial-data exposure. Follow the [coordinated recovery plan](../security/REMEDIATION.md) with current refs. Freeze writes, secure a recovery copy, rehearse in isolation, verify sanitized refs and rebuild, then obtain explicit approval before publishing rewritten history. Coordinate replacement clones, forks, pull request caches and retained artifacts with collaborators and GitHub. Re-scan after publication. No revocation, visibility change or history operation was authorized or performed.

## A05 · Branch rules

The public branch response reported protected=false. Ruleset and applied-rule lookups returned no entries on the successful query. Later calls were rate limited. No mandatory checks or branch-level force push and deletion restrictions were evident. Inherited permissions were not exercised.

Owner procedure in Settings → Rules → Rulesets → New branch ruleset

1. Target refs/heads/main and set enforcement to Active. Restrict deletion and block force pushes.
2. Require pull requests with zero required approvals for a sole maintainer. Require resolved conversations and current checks. Select the exact contexts published by GitHub Actions for Secret and backup guard, Backend tests and lint on all three operating systems, Frontend tests, types and build, all six Launcher installation and recovery combinations and Browser journeys.
3. Leave routine bypass empty. Restrict emergency exceptions to the owner with a recorded reason and remove the exception immediately afterward. Verify on a disposable pull request. Keep branch protection changes separate from any planned history rewrite.

## Current safeguards

The local hook path is .githooks. The two guards read index blobs and CI scans introduced commits using the full head history for a zero base. Existing tests exercise staged and intermediate revisions. New tests cover UTF-16 and mixed byte token detection, database sidecars, research exports and bundle naming. Ten representative paths matched git check-ignore. Vite checks the public directory against the existing route and two license files and rejects symlinks. Hooks can be bypassed and checks run after publication. Require passing CI and review changes to the scanner and workflow.

The loopback middleware verifies peer, Host and same-origin requests, denies WebSockets and uses separate concurrency budgets, a 256 KiB limit and a 10-second write-body timeout. The production document has a self-only script and connection CSP. Developer documentation endpoints differ. This is not a global request deadline. Backup endpoints constrain paths to configured roots and now replace exception details with generic errors. Research files use bounded reads, checksums and private temporary files. Windows inherits ACLs. Backups remain unencrypted.

The locked runtime pip-audit and npm audit found no known vulnerabilities during this run. Detection depends on available advisories. No dependency versions changed. Local processes with account access remain trusted.
