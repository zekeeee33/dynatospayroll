# Dynatos Ventures Company Inc. Payroll System

A multi-company payroll management application built with React, TypeScript, FastAPI, SQLite, and REST APIs.

## Run locally

Terminal 1:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Terminal 2:

```powershell
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`.

Demo login:

- Email: `admin@payrollpro.ph`
- Password: `Admin@123`

The API documentation is available at `http://127.0.0.1:8000/docs`.

Use the moon/sun button in the top bar to switch between light and dark mode.
Your theme choice is saved in this browser.

## Vercel frontend deployment

The Supabase migration is in progress: sign-in and the dashboard use Supabase,
and company, employee, branch, and department workflows now use Supabase.
Payroll and biometric workflows still call FastAPI.
For now, Vercel must have both `VITE_SUPABASE_URL` and
`VITE_SUPABASE_ANON_KEY` configured, and the FastAPI backend must be deployed
separately. Set `VITE_API_BASE_URL` to the backend's public origin (for example,
`https://payroll-api.example.com`, without a trailing slash or `/api`), then
redeploy. The Vite development proxy to FastAPI only works locally.

The backend currently stores data in SQLite and attendance uploads on its local
filesystem. Host it somewhere with persistent storage, or migrate those workflows
to a persistent database and file store before using an ephemeral serverless
backend.

## Supabase migration (phased)

The direct Supabase migration is being done in phases so the current FastAPI
application remains usable while its workflows are ported. Phase 1 adds the
Postgres schema, admin-only RLS policies, a private `biometric-imports` Storage
bucket, and a client configuration module. The existing app still uses FastAPI
until later phases switch each workflow.

1. Create a Supabase project. In its SQL Editor, run
   `supabase/migrations/20261222150000_initial_schema.sql`.
2. In Authentication, create accounts for the users already in the local
   database, using the same email addresses. Existing SQLite password hashes
   cannot be reused; users need new Supabase passwords. Disable public sign-ups.
3. Copy `.env.example` to `.env.local` and fill in the project URL, publishable
   (or anon) key, and secret API key. The migration script also reads `.env` if
   that is where you keep these values; `.env.local` takes precedence, and
   values already set in the terminal take precedence over both. Legacy
   `service_role` keys are also accepted. Secret keys are only for the one-time
   migration script; never add them to frontend code or commit them.
4. With the current `payroll.db` and `backend/attendance_uploads/` in place, run:

   ```powershell
   python scripts\migrate_sqlite_to_supabase.py --dry-run
   python scripts\migrate_sqlite_to_supabase.py
   ```

   The script checks source files, matches Supabase Auth users by email, copies
   database rows, uploads original attendance files to private Storage, and
   resets migrated ID sequences. It is safe to rerun after an interrupted
   migration. Keep the local database and upload folder as a backup until the
   remaining frontend workflows have been ported and verified.

## Biometric attendance imports

After signing in, open **Biometric Import** in the sidebar. Select the company and
attendance file (`.csv`, `.xlsx`, or legacy `.xls`). The importer recognizes the
provided `StandardReport.xls` daily-punch layout and common tabular exports. For
other tabular exports, inspect and adjust the column mapping before staging.
Edit a company or add dropdown options from **Companies**: open a company’s row
menu and choose **Edit company** or **Manage branches & departments**. The same
menu can delete a company only when it has no linked records; payroll and audit
history are never cascade-deleted.
For each newly detected employee, choose the destination company before selecting
its branch and department; those lists update to match the chosen company. Each
employee also needs a unique payroll employee ID before the batch can be approved.
On **Employees**, the row menu can remove an employee when no attendance,
payroll, leave, loan, or import records are linked. Audit history is retained
after removal; deactivate the employee instead when business records are linked.
Use **Export PDF** on the Employees page to download the current filtered employee
records, including assignments, attendance tracking, status, email, and monthly salary.
Employee salary is stored as a monthly base. Set each employee's pay frequency
to **Weekly** or **Every 15 days**; weekly basic pay is monthly salary × 12 ÷ 52,
and every-15-days basic pay is monthly salary ÷ 2. Create payroll periods with
the corresponding frequency; processing includes only active employees assigned
to that frequency. Automatic statutory and loan deductions are disabled; new
payroll runs set deduction amounts to zero until manual deduction entry is added.
Select **Biometric** or **Not tracked** for each employee's attendance.
Not-tracked employees remain in scheduled payroll, but attendance metrics and
clock records are excluded from payroll, and their biometric rows are skipped
when an import is approved. Restart the FastAPI backend to apply schema updates
to an existing SQLite database. For an existing Supabase schema, run
`supabase/migrations/20261222153000_employee_pay_frequency.sql` and
`supabase/migrations/20261222160000_employee_attendance_tracking.sql` before
rerunning the SQLite-to-Supabase importer.
For an unapproved batch created before a parser fix, select it in import history
and choose **Refresh parsed report**. Refresh is available only before review
decisions or attendance corrections have been saved.

Configure the company's shift start/end, break, grace period, and (if applicable)
working-day and overtime settings before importing. New biometric IDs are never
registered automatically: complete the employee profile (email is optional) or
explicitly ignore the candidate, then review the attendance rows and approve the
batch. Approved records, import batches, source-file references, corrections, and
audit entries are stored in `payroll.db`; uploaded originals are kept under
`backend/attendance_uploads/`. Back up both the database and that upload folder
together.

A single punch is kept as an incomplete record; the importer will not invent a
clock-out, working hours, absence, or deduction. Overtime is included in payroll
only when an administrator configures the salary conversion inputs and explicitly
approves the overtime row. Late and undertime are recorded in the payroll
breakdown, but are not deducted. Automated statutory and loan deductions are
currently disabled and new payroll runs set them to zero.
Payroll rows expose per-day clock-in/out details from each attendance snapshot.
Approving attendance automatically refreshes matching prepared payroll periods.
Draft periods include approved attendance when processed; finalized payroll
periods remain locked.
Use **Export PDF** on the Payroll register to download a formatted landscape
register for the selected period, including employee totals and page numbering.
**Financial Reports** provides consolidated payroll, employee register, and
statutory summaries with company and pay-period filters, exportable as formatted
landscape PDFs.

Run the focused parser and attendance-calculation tests with:

```powershell
python -m unittest discover -s tests -v
```
