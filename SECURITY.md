# Security policy

Tradely is a local application. Keep the backend and development server on loopback. Store provider credentials only in the local backend environment. Browser variables and frontend bundles are public. Never share a browser profile, screenshots, a database, exports or backups in a pull request or issue.

## Before committing

Use a GitHub no-reply address from your account email settings. Run the following commands from the repository root.

```sh
git config core.hooksPath .githooks
git update-index --chmod=+x .githooks/pre-commit run.sh
python scripts/check_backup_limits.py --staged
python scripts/check_secrets.py --staged
```

Review the staged paths and changes locally. Both guards inspect the complete index. CI repeats these checks and scans changes from each introduced revision, including content removed in a later commit. Use synthetic test data. Review new JSON assets before adding their exact paths to the guard. Keep private backups outside the checkout.

## Repository settings

In GitHub repository settings, open the security features and enable secret scanning and push protection. Review alerts and restrict bypass permissions. Under Rules, create an active branch ruleset for the default branch. Require pull requests, reviews and passing status checks. Select Secret and backup guard, Frontend tests, types and build, Browser journeys and all backend and launcher matrix checks after CI first runs. Block force pushes and deletions. Require a trusted reviewer for changes to workflow files and guard scripts.

## Reporting an incident

Use private vulnerability reporting in the repository Security tab if enabled. Send only the affected version, a description and synthetic reproduction steps. Never post sensitive values, captures or dumps. For suspected exposure, invalidate affected sessions, rotate or revoke credentials at the provider, inspect access records and keep evidence in restricted storage. Removing a file from Git does not invalidate copies or credentials.
