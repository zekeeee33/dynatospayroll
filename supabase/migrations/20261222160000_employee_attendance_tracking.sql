alter table public.employees
  add column if not exists attendance_tracked boolean not null default true;

alter table public.payroll_runs
  add column if not exists attendance_tracked boolean not null default true;
