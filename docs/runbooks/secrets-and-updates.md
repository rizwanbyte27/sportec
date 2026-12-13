# Runbook: leaked secrets and package updates (P7-04)

## If the "Secret scan" check fails

The repository is **public**. Once a secret is pushed, treat it as stolen, even if it was
up for a minute. Deleting the line or the commit does **not** undo that.

1. **Replace the secret where it is used, first.** Then worry about the code.

   | What leaked | Replace it at |
   |---|---|
   | Neon password or connection string | Neon → Roles → the role → Reset password, then update `DATABASE_URL` in Vercel (or `BACKUP_DATABASE_URL` in GitHub secrets) and redeploy |
   | `DJANGO_SECRET_KEY` | Vercel → Environment Variables → a new random value → redeploy (everyone is signed out) |
   | The backup's private GPG key | Make a new key pair, replace `BACKUP_GPG_PUBLIC_KEY`, delete the old backups ([backup runbook](backup-restore.md)) |
   | A GitHub, Vercel or Sentry token | Revoke it in that account's settings and make a new one |

2. **Remove it from the code** and read it from an environment variable instead.
3. **The check stays red**, because the old commit still holds it. If the branch isn't
   merged, start a clean branch from `main` with only the good changes, and close the old
   pull request. If it already reached `main`, the old value is useless after step 1: put
   the finding's *fingerprint* (shown in the scan's output) in `.gitleaksignore`.

**It's only a made-up test value?** Add that exact value to the list in `.gitleaks.toml`.
Never allow a folder or a loose pattern: it would hide a real password too.

### Run the scan on your own computer

Download gitleaks (the version in `.github/workflows/ci.yml`) from its GitHub releases
page, then in Git Bash: `scripts/secret_scan.sh path/to/gitleaks.exe`

The scan first plants a made-up secret of each kind and checks it catches them all. Its
standard rules don't know database addresses or Django keys, so `.gitleaks.toml` adds those.

## Update pull requests from Dependabot

They arrive on Monday mornings: one for small Python updates, one for GitHub Actions, and
separate ones for major versions.

1. **CI green?** If not, leave it: the update breaks something. Close it or ask for help.
2. **Small update, green:** squash-merge it, then check the live site as after any merge.
3. **Major version:** read its release notes first. Don't merge one just because it's green.
4. **`sentry-sdk`, any version:** the privacy test (`config/test_monitoring.py`) must be
   green. New versions can start collecting personal data; never loosen that test to merge.
5. **From a week before the meet until it ends:** merge nothing except a security fix.

Django stays on 5.2, its long-term version; its security fixes still arrive. Moving to a
newer one is a planned task, not a Monday merge.

## Switched on in GitHub (the owner, once)

- Settings → Rules or Branches → the rule for `main` → required checks: **Lint and test**
  and **Secret scan**.
- Settings → Advanced Security: **Dependabot alerts**, **Dependabot security updates**,
  **Secret scanning** and **Push protection** (which stops many leaks before they are public).
