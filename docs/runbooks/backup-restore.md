# Runbook: backups and restore (P9-01, NFR-06)

Production data lives in Neon (free plan). This page says how it is backed up, how to
get it back, and how to prove a backup works. Keep it short enough to follow under
pressure on a meet day.

## What protects the data

| Layer | Covers | Kept for | Where |
|---|---|---|---|
| **Neon instant restore** | A mistake noticed the same day (a bad bulk delete, a wrong edit) | **6 hours** (free plan, up to 1 GB of changes) | Neon Console → the branch → Backup & Restore |
| **Nightly backup** | Anything older than 6 hours, or Neon itself losing the project | **14 days** | GitHub → Actions → **Backup** → a run → Artifacts |
| **Manual snapshot** | A known-good starting point | Until replaced (the free plan allows **one**) | Neon Console → Backup & Restore → snapshots |

The nightly backup (`.github/workflows/backup.yml`) runs at **02:00 IST**. Signed-in sessions
(`django_session` rows) are left out: they are live login keys, and after a restore everyone
simply signs in again. It uses a
**read-only** database role, so the job can't change data. It saves the exact row count
of every table next to the dump, and **encrypts both with the owner's GPG public key**
before uploading. The repository is public, so a plain backup must never be uploaded.
Only the private key decrypts, and it stays on the owner's laptop.

GitHub emails the owner when a scheduled run fails. GitHub also **switches scheduled
workflows off after 60 days without a commit** in a public repository. After a quiet
spell, check Actions → Backup is still enabled.

## One-time setup (the owner, ~15 minutes)

### 1. GPG key pair (on the owner's laptop)

Git for Windows ships GnuPG. In **Git Bash**:

```bash
gpg --quick-gen-key "Sportec backups <your-email>" rsa4096 encrypt 2y
```

gpg asks for a **passphrase**. Choose a long one and store it in a password manager.
Then export the **public** key to paste into GitHub:

```bash
gpg --armor --export "Sportec backups"
```

Back up the **private** key too, or every backup becomes unreadable if the laptop dies:

```bash
gpg --armor --export-secret-keys "Sportec backups" > sportec-backup-private.asc
```

Move `sportec-backup-private.asc` to a USB stick or the password manager, then delete
the copy on disk. Never commit it, email it or upload it.

### 2. Read-only database role (Neon)

1. In the Neon Console, go to Branches → **production** → Roles → **New role**. Name it `sportec_backup` and copy the password it shows.
2. In the SQL Editor, on the production branch as the owner role, run:

   ```sql
   GRANT USAGE ON SCHEMA public TO sportec_backup;
   GRANT SELECT ON ALL TABLES IN SCHEMA public TO sportec_backup;
   GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO sportec_backup;
   -- Tables that future migrations create are readable too:
   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO sportec_backup;
   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON SEQUENCES TO sportec_backup;
   -- Belt and braces: every session of this role is read-only.
   ALTER ROLE sportec_backup SET default_transaction_read_only = on;
   ```

3. Get the role's connection string: Connect → role `sportec_backup` → **turn connection pooling off**. `pg_dump` needs the direct host, not the one with `-pooler`.

### 3. Repository secrets (GitHub)

Go to Settings → Secrets and variables → Actions → **New repository secret**, twice:

| Name | Value |
|---|---|
| `BACKUP_DATABASE_URL` | The `sportec_backup` connection string from step 2 |
| `BACKUP_GPG_PUBLIC_KEY` | The whole public key block from step 1, `-----BEGIN PGP PUBLIC KEY BLOCK-----` included |

Then go to Actions → **Backup** → **Run workflow**, and check the run is green with one
artifact.

## Before each meet day

1. Run the **Backup** workflow by hand (Run workflow). It gives a fresh copy before scoring starts.
2. On the first morning, take Neon's **manual snapshot** (Backup & Restore → Create snapshot).

## Practice restore (do it once now, and after any change to the backup)

Restore a real backup into a **local scratch database** and prove it is complete:

```bash
createdb -U sportec sportec_restore_check            # once
RESTORE_DATABASE_URL=postgres://sportec:PASSWORD@localhost:5432/sportec_restore_check \
  scripts/backup/restore_check.sh ~/Downloads/sportec-YYYYMMDD-HHMM.tar.gpg
```

Download the artifact from the Actions run first; GitHub gives you a `.zip` containing
the `.tar.gpg`. The script:

1. decrypts the backup (gpg asks for the passphrase);
2. replaces the scratch database's `public` schema with the backup;
3. compares every table's row count with the counts saved at backup time;
4. runs `manage.py check_scores`, which checks every stored score against its events;
5. empties the scratch database again, because it held real student data. Set `KEEP_RESTORE=1` to keep it for a look, then empty it yourself.

It ends with **PASS** or says exactly what failed. It refuses any database that isn't on
`localhost` or whose name lacks `restore`, so it cannot touch production.

Record each practice restore in the PROJECT_TRACKER decision log: the date, the backup
used, and the result.

## Emergency: getting production data back

**Stop scoring first.** Tell the sport admins to pause, so nothing new is lost or mixed in.

### A. The mistake happened in the last 6 hours: use Neon's instant restore

1. Neon Console → Branches → **production** → Backup & Restore → **Restore from history**.
2. Pick a time just **before** the mistake. Time Travel Assist lets you query that moment first to make sure.
3. Restore. Neon keeps the pre-restore state as a branch named `production_old_<time>`, so you can undo the restore. The connection string doesn't change, and the site keeps working after a few seconds' blip.
4. Open the site and check the affected event. Run `manage.py check_scores` against production, entering the URL as in [Entering the production URL safely](#entering-the-production-url-safely).
5. Delete the `_old_` branch once you're sure: the free plan allows 10 branches.

### B. Older than 6 hours: restore the nightly backup

1. Do a **practice restore** of the chosen backup first (above), and make sure it says PASS.
2. In Neon, create a **new branch** from production (it's a safety copy of the current state).
3. Restore into production. Enter the owner role's URL [safely](#entering-the-production-url-safely), then:

   ```bash
   psql "$DATABASE_URL" -c "DROP SCHEMA public CASCADE;"
   pg_restore --dbname="$DATABASE_URL" --no-owner --no-privileges --exit-on-error sportec.dump
   ```

   `sportec.dump` comes from the decrypted backup: `gpg -d backup.tar.gpg | tar -xf -`.
4. Re-run the role grants from setup step 2. A schema rebuilt from a dump loses them.
5. Check the site, then run `check_scores`. Anything scored after the backup was taken has to be re-entered from the paper score sheets.

## Entering the production URL safely

The production connection string is a password. Type it only into a hidden prompt, in
one PowerShell window, and clear it in that same window when done:

```powershell
$secure = Read-Host "Neon production URL" -AsSecureString
$env:DATABASE_URL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
([uri]($env:DATABASE_URL -replace '^postgres(ql)?://', 'http://')).Host   # check the host before running anything
# ... the commands ...
Remove-Item Env:DATABASE_URL; Remove-Variable secure
```

Never paste it into a chat, a file or a command line.

## Known limits

- Up to 24 hours of scoring can be lost if Neon's 6-hour window has passed and the last nightly backup is the newest copy. Running the workflow by hand after each meet day narrows that.
- Backups are kept 14 days. Older ones are gone, so the end-of-meet results should also be exported or kept as a final manual snapshot.
- The row counts are taken a moment before the dump. A write in between would show as a mismatch. At 02:00 nothing is being scored, and a manual run during scoring may need re-running.
