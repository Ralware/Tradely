# Private recovery and proposed history remediation

The starting branch repository-cleanup matches GitHub at 23e077c. GitHub main is 9d33042. Local main is 2eb16bc. Do not publish local main over the remote. No tags were advertised. Both remote branches, local main and pull/4/head reach .env, SQLite and its sidecars, six portable archives including populated transaction tables, saved browser content, downloaded archives and generated research outputs. PR heads 1 through 3 also reach .env and an archive. A populated table does not establish ownership, authenticity, public visibility or actual access. Treat these records as private. See [paths](purge-paths.txt) and [original findings](README.md).

Immediately restrict access. Privately revoke any live session cookies, TradingView session or signature, provider keys or tokens that could have accompanied saved pages and exports. Review access logs, CI artifacts, caches, releases and forks. No active credential was established by the scan. Do not paste values into tickets. Preserve recovery files with owner-only permissions outside Git.

## Isolated rehearsal only

Use an isolated bare mirror with no writable upstream. The trial used Git filter-repo 2.47.0, a nonlocal mirror of the local repository and an explicit fetch of GitHub PR heads into that mirror. For an owner-approved fresh rehearsal against the remote, use PowerShell from the repository with git-filter-repo installed and a new empty private location. Keep the source URL free of embedded credentials.

```powershell
$paths = (Resolve-Path docs/security/purge-paths.txt).Path
$remote = git remote get-url origin
$mirror = Join-Path $env:USERPROFILE 'Tradely-clean-review.git'
git clone --mirror --no-local $remote $mirror
if ($LASTEXITCODE) { throw 'clone failed' }
git -C $mirror filter-repo --sensitive-data-removal --no-fetch --invert-paths --paths-from-file $paths
if ($LASTEXITCODE) { throw 'filter failed' }
git -C $mirror fsck --full
git -C $mirror log --all --format=%H -- .env data/tradely.sqlite3 backups/
```

Stop for review. Removing the listed trees also drops old generated or third-party files. Keep .env.example, hand-written research source and the golden test fixture. Inspect all renamed paths and blob IDs, including duplicated blobs. Compare both branch tip trees with the remote snapshots, retain filter-repo's commit map and first changed commits privately, verify every new ref and scan all objects and archives. Rebuild and run tests from a clean checkout.

## Publication requires separate authorization

Freeze writes and compare fresh advertised refs against the reviewed IDs. Arrange temporary branch protection changes if required. Only after owner authorization, with the reviewed remote-derived mirror and exact original full hashes captured before filtering, the proposed update is

```powershell
git -C $mirror push --atomic "--force-with-lease=refs/heads/main:$oldMain" "--force-with-lease=refs/heads/repository-cleanup:$oldCleanup" $remote refs/heads/main:refs/heads/main refs/heads/repository-cleanup:refs/heads/repository-cleanup
```

Never push the local trial. Rewriting changes descendant commit IDs, may prune empty commits and invalidates or strips signatures. Re-sign affected tags if any appear. Update pinned SHAs and reviews. Restore branch protections. Ask GitHub Support about removing cached views, PR references 1–4, server garbage collection and orphaned LFS objects. PR refs are read-only. Coordinate fork owners and require collaborators to reclone or carefully transplant clean work. Merging old branches can restore the exposure. Verify again from an independent remote mirror including PRs, compare the full sensitive blob denylist and review Support outcomes. No rewrite can retract existing copies. See [GitHub sensitive data removal guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).
