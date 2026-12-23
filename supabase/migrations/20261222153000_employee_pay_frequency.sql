alter table public.employees
  add column if not exists pay_frequency text not null default 'Semi-monthly';

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'employees_pay_frequency_check'
      and conrelid = 'public.employees'::regclass
  ) then
    alter table public.employees
      add constraint employees_pay_frequency_check
      check (pay_frequency in ('Weekly', 'Semi-monthly'));
  end if;
end
$$;
