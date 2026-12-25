# Private recovery and proposed history remediation

The current public repository advertises `main` at `057d8629def463dc5a49d2fa3966e34aa9c9f3ad`, four pull-request heads, and no tags. The earlier cleanup branch is gone. Main and PR 4 still reach environment files, SQLite databases and sidecars, portable backups, saved browser content and generated research outputs. An authenticated metadata check reported zero GitHub forks and 69 active Actions artifacts, all named as OS-specific coverage reports. Artifact bodies, cached views and third-party clones need separate review. See [candidate paths](purge-paths.txt) and the [original findings](README.md).

Immediately restrict access. Privately revoke any live session cookies, TradingView session or signature, provider keys or tokens that could have accompanied saved pages and exports. Review access logs, CI artifacts, caches, releases and forks. No active credential was established by the scan. Do not paste values into tickets. Preserve recovery files with owner-only permissions outside Git.

## Isolated rehearsal only

Use a new owner-only directory outside Git and an isolated bare repository without a configured remote. Preserve a separate encrypted, access-controlled recovery copy and record the original ref IDs before filtering. The PR reference copies are for audit and verification. GitHub controls the upstream PR refs. Keep the source URL free of embedded credentials.

The checked-in path list is a starting point. The initial rehearsal left historical files that the current guards reject. The second rehearsal used a private `candidate-paths.txt` with 50 additional literal paths. Use the expanded list after reviewing the private findings, and repeat both guards across every candidate ref. Keep the expanded list and commit map in the owner-restricted audit directory.

```powershell
$approvedPrivatePathList = Read-Host 'Absolute path to the reviewed private path list'
$paths = (Resolve-Path -LiteralPath $approvedPrivatePathList).Path
$remote = git remote get-url origin
$mirror = Join-Path $env:LOCALAPPDATA 'Tradely-clean-review.git'
if (Test-Path -LiteralPath $mirror) { throw 'Choose a new isolated path' }
git init --bare $mirror
if ($LASTEXITCODE) { throw 'init failed' }
git -C $mirror fetch --no-tags $remote '+refs/heads/main:refs/heads/main' '+refs/pull/*/head:refs/audit/pull/*'
if ($LASTEXITCODE) { throw 'fetch failed' }
git -C $mirror symbolic-ref HEAD refs/heads/main
git -C $mirror for-each-ref --format='%(refname) %(objectname)'
git -C $mirror filter-repo --force --sensitive-data-removal --no-fetch --invert-paths --paths-from-file $paths
if ($LASTEXITCODE) { throw 'filter failed' }
git -C $mirror fsck --full
git -C $mirror log --all --format=%H -- .env data/tradely.sqlite3 backups/
```

Stop for review. Preserve .env.example, hand-written research source and the golden test fixture. Inspect renamed paths and duplicate blobs. Compare the rewritten main tree with the reviewed remote tip. Keep the commit map and first changed commits privately, verify all ref tips and scan all reachable objects and archives. Rebuild and run the complete verification suite from the candidate.

## Publication requires separate authorization

Freeze writes and compare fresh advertised refs against the reviewed IDs. Arrange temporary branch protection changes if required. Only after owner authorization, with the reviewed remote-derived mirror and exact original full hashes captured before filtering, the proposed update is

```powershell
git -C $mirror push "--force-with-lease=refs/heads/main:$oldMain" $remote refs/heads/main:refs/heads/main
```

Use only the separately approved production candidate. Rewriting changes descendant commit IDs, can prune empty commits and invalidates commit signatures. Update pinned SHAs and reviews, re-sign affected releases and restore branch protections. Ask GitHub Support about cached views, PR refs 1–4, server garbage collection and orphaned LFS objects. Coordinate fork owners, external mirrors and collaborators who need to reclone or transplant clean work. Verify from an independent remote mirror with PR refs included and review the Support outcome. Public copies may remain elsewhere. See [GitHub sensitive data removal guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

## Main branch governance

An authenticated check found `main` unprotected, with zero active branch rules and zero repository rulesets. The workflow token defaults to read access and workflows cannot approve pull requests. The workflow itself declares `contents: read`. Preserve those workflow permissions.

After the remediation jobs have reported on a review branch, open **Settings → Rules → Rulesets → New branch ruleset**. Target exactly `refs/heads/main`, choose **Active**, require a pull request and the checks below, require the branch to be up to date before merging, and enable **Restrict deletions** and **Block force pushes**. Choose GitHub Actions as the status source where offered. Keep bypasses limited to a documented owner recovery procedure. If the repository plan only offers classic branch protection, use **Settings → Branches** and apply the same requirements to `main`. [GitHub ruleset setup](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository)

- `Backend tests and lint (ubuntu-latest)`
- `Backend tests and lint (windows-latest)`
- `Backend tests and lint (macos-latest)`
- `Frontend tests, types and build`
- `Browser journeys`
- `Secret and backup guard`
- `Launcher installation and recovery (windows-latest, 3.12)`
- `Launcher installation and recovery (macos-latest, 3.12)`
- `Launcher installation and recovery (ubuntu-latest, 3.11)`
- `Launcher installation and recovery (ubuntu-latest, 3.12)`
- `Launcher installation and recovery (ubuntu-latest, 3.13)`
- `Launcher installation and recovery (ubuntu-latest, 3.14)`
