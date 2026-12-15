# Runbook: migrating the production database (ADR 0009)

After merging a pull request that adds a migration, the production deploy **stops on
purpose** until Neon has it, and the previous version stays live. You run the migration
from your laptop. It takes about five minutes.

**Before merging:** if the migration **removes or renames** a column, the old code still
running on Vercel breaks between `migrate` and the redeploy. Do steps 6 and 8 back to back,
or plan a quiet moment.

1. Open a **new** PowerShell window and go to the project:

   ```powershell
   cd C:\dev\sportec
   ```

2. Neon → your project → **Connect** → branch `production` → turn **Connection pooling
   off** → copy the connection string. Then paste it here (nothing shows on screen):

   ```powershell
   $s = Read-Host "Neon direct URL" -AsSecureString
   $env:DATABASE_URL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
   ```

3. Clean it: drop anything before `postgresql://`, any quotes, and `-pooler`:

   ```powershell
   $env:DATABASE_URL = $env:DATABASE_URL -replace '^.*?(postgres(ql)?://)', '$1' -replace "['""]", '' -replace '-pooler', ''
   ```

4. **Check the host.** It must end in `.neon.tech`, be the production branch's, and have
   no `-pooler`. If it says `localhost`, stop: the variable wasn't set.

   ```powershell
   ([uri]$env:DATABASE_URL).Host
   ```

5. See what will run. Only the new migrations should be listed:

   ```powershell
   .venv\Scripts\python.exe manage.py migrate --plan
   ```

6. Run them:

   ```powershell
   .venv\Scripts\python.exe manage.py migrate
   ```

7. Forget the address:

   ```powershell
   Remove-Item Env:DATABASE_URL
   ```

8. Vercel → **Deployments** → the failed production deployment → **⋯** → **Redeploy**.
   If the new deployment isn't marked **Current**, open its **⋯** → **Promote to
   Production**.

9. Neon → **Branches** → `preview` → **Reset from parent**, so preview links get the new
   tables too.

Use the plain local settings (no `--settings=config.settings.prod`): production settings
need the secret key, which only Vercel has. The database address you set wins over `.env`.
