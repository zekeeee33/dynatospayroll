import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from backend import main
from backend.biometric import _parse_standard_report, parse_biometric_file
from backend.main import (
    EmployeeRegistration,
    ImportEmployeeDecision,
    _attendance_metrics,
    _combine_overnight_rows,
    _hours_between,
)


class BiometricParsingTests(unittest.TestCase):
    def test_csv_events_are_grouped_without_losing_punch_direction(self):
        source = (
            "Employee ID,Employee Name,Date,Time,Direction\n"
            "B-14,Test Employee,2026-12-01,09:05,IN\n"
            "B-14,Test Employee,2026-12-01,17:15,OUT\n"
        ).encode()

        parsed = parse_biometric_file("report.csv", source)

        self.assertEqual(len(parsed["rows"]), 1)
        self.assertEqual(parsed["rows"][0]["time_in"], "09:05:00")
        self.assertEqual(parsed["rows"][0]["time_out"], "17:15:00")
        self.assertEqual(parsed["date_start"], "2026-12-01")
        self.assertEqual(parsed["date_end"], "2026-12-01")

    def test_single_punch_does_not_become_a_fabricated_clock_out(self):
        source = (
            "Employee ID,Date,Time\n"
            "B-15,2026-12-02,08:40\n"
        ).encode()

        parsed = parse_biometric_file("report.csv", source)

        self.assertEqual(parsed["rows"][0]["time_in"], "08:40:00")
        self.assertIsNone(parsed["rows"][0]["time_out"])

    def test_adjacent_report_punches_without_a_delimiter_are_both_parsed(self):
        source = (
            "Employee ID,Date,Time\n"
            "B-18,2026-12-04,09:1220:40\n"
        ).encode()

        parsed = parse_biometric_file("report.csv", source)

        self.assertEqual(parsed["rows"][0]["time_in"], "09:12:00")
        self.assertEqual(parsed["rows"][0]["time_out"], "20:40:00")

    def test_out_only_event_does_not_become_a_fabricated_clock_in(self):
        source = (
            "Employee ID,Date,Time,Direction\n"
            "B-17,2026-12-03,06:00,OUT\n"
        ).encode()

        parsed = parse_biometric_file("report.csv", source)

        self.assertIsNone(parsed["rows"][0]["time_in"])
        self.assertEqual(parsed["rows"][0]["time_out"], "06:00:00")

    def test_standard_report_daily_grid_is_parsed_by_employee_and_day(self):
        sheet = {
            "name": "Att.log report",
            "rows": [
                ["Attendance Record Report"],
                [],
                ["Att. Time", None, "2026-12-01 ~ 2026-12-02"],
                [1, 2],
                ["ID:", None, "B-16", None, None, None, None, None, "Name:", None, "Test Employee"],
                ["09:1220:40", "17:10"],
            ],
        }

        parsed = _parse_standard_report(sheet)

        self.assertIsNotNone(parsed)
        self.assertEqual(len(parsed["rows"]), 2)
        self.assertEqual(parsed["rows"][0]["work_date"], "2026-12-01")
        self.assertEqual(parsed["rows"][0]["employee_name"], "Test Employee")
        self.assertEqual(parsed["rows"][0]["biometric_id"], "B-16")
        self.assertEqual(parsed["rows"][0]["time_in"], "09:12:00")
        self.assertEqual(parsed["rows"][0]["time_out"], "20:40:00")
        self.assertEqual(parsed["rows"][1]["time_in"], "17:10:00")
        self.assertIsNone(parsed["rows"][1]["time_out"])


class AttendanceCalculationTests(unittest.TestCase):
    def test_worked_hours_require_both_punches_and_support_overnight(self):
        self.assertIsNone(_hours_between("08:00:00", None))
        self.assertEqual(_hours_between("22:00:00", "06:00:00"), 8.0)
        self.assertEqual(_hours_between("09:00:00", "17:00:00", 60), 7.0)

    def test_late_undertime_overtime_use_explicit_shift_and_grace(self):
        policy = {
            "shift_start": "09:00",
            "shift_end": "17:00",
            "grace_minutes": 5,
        }

        self.assertEqual(_attendance_metrics("09:08", "17:30", policy), (3, 0, 30))
        self.assertEqual(_attendance_metrics("08:55", "16:45", policy), (0, 15, 0))
        self.assertEqual(_attendance_metrics("22:15", "06:30", {
            "shift_start": "22:00",
            "shift_end": "06:00",
            "grace_minutes": 0,
        }), (15, 0, 30))

    def test_overnight_out_punch_is_attached_to_the_previous_work_date(self):
        rows = [
            {"employee_key": "id:1", "work_date": "2026-12-01",
             "time_in": "22:00:00", "time_out": None},
            {"employee_key": "id:1", "work_date": "2026-12-02",
             "time_in": None, "time_out": "06:00:00"},
        ]

        combined = _combine_overnight_rows(
            rows, {"shift_start": "22:00", "shift_end": "06:00"}
        )

        self.assertEqual(len(combined), 1)
        self.assertEqual(combined[0]["work_date"], "2026-12-01")
        self.assertEqual(combined[0]["time_out"], "06:00:00")


class EmployeeRegistrationTests(unittest.TestCase):
    def test_registration_does_not_require_email(self):
        registration = EmployeeRegistration(
            employee_no="EMP-18",
            company_id=1,
            branch_id=1,
            department_id=1,
            first_name="Test",
            last_name="Employee",
            position="Clerk",
            monthly_salary=18000,
        )

        self.assertEqual(registration.email, "")

    def test_registration_can_select_another_company_with_its_own_units(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            main, "DB_PATH", Path(folder) / "payroll-test.db"
        ):
            main.init_db()
            con = main.db()
            source_company_id = con.execute(
                "SELECT id FROM companies WHERE code='HOLD'"
            ).fetchone()["id"]
            destination_company_id = con.execute(
                "SELECT id FROM companies WHERE code='NORTH'"
            ).fetchone()["id"]
            branch_id = con.execute(
                "SELECT id FROM branches WHERE company_id=?", (destination_company_id,)
            ).fetchone()["id"]
            department_id = con.execute(
                "SELECT id FROM departments WHERE company_id=?", (destination_company_id,)
            ).fetchone()["id"]
            source_branch_id = con.execute(
                "SELECT id FROM branches WHERE company_id=?", (source_company_id,)
            ).fetchone()["id"]
            source_department_id = con.execute(
                "SELECT id FROM departments WHERE company_id=?", (source_company_id,)
            ).fetchone()["id"]
            user_id = con.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
            cursor = con.execute(
                """INSERT INTO biometric_imports
                   (batch_id,company_id,original_filename,stored_path,uploaded_by)
                   VALUES(?,?,?,?,?)""",
                ("company-choice-test", source_company_id, "report.csv", "unused", user_id),
            )
            import_id = cursor.lastrowid
            con.execute(
                """INSERT INTO attendance_import_employees
                   (import_id,employee_key,biometric_id,employee_name,classification)
                   VALUES(?,?,?,?,?)""",
                (import_id, "id:900", "900", "Test Employee", "new"),
            )
            con.execute(
                """INSERT INTO attendance_import_employees
                   (import_id,employee_key,biometric_id,employee_name,classification)
                   VALUES(?,?,?,?,?)""",
                (import_id, "id:901", "901", "Another Employee", "new"),
            )
            con.execute(
                """INSERT INTO attendance_import_rows
                   (import_id,employee_key,work_date,time_in,time_out,hours_worked,status)
                   VALUES(?,?,?,?,?,?,?)""",
                (import_id, "id:900", "2026-12-01", "09:00", "17:00", 8, "Present"),
            )
            con.commit()
            con.close()

            def payload(employee_key, employee_no, branch, department):
                return ImportEmployeeDecision(
                    employee_key=employee_key,
                    decision="register",
                    registration=EmployeeRegistration(
                        employee_no=employee_no,
                        company_id=destination_company_id,
                        branch_id=branch,
                        department_id=department,
                        first_name="Test",
                        last_name="Employee",
                        position="Clerk",
                        monthly_salary=18000,
                    ),
                )

            with self.assertRaises(HTTPException) as invalid_units:
                main.decide_import_employee(
                    "company-choice-test",
                    payload("id:900", "EMP-900", source_branch_id, source_department_id),
                    {"id": user_id},
                )
            self.assertEqual(invalid_units.exception.status_code, 422)

            with self.assertRaises(HTTPException) as duplicate_existing_id:
                main.decide_import_employee(
                    "company-choice-test",
                    payload("id:900", "EMP-001", branch_id, department_id),
                    {"id": user_id},
                )
            self.assertEqual(duplicate_existing_id.exception.status_code, 409)

            main.decide_import_employee(
                "company-choice-test",
                payload("id:900", "EMP-900", branch_id, department_id),
                {"id": user_id},
            )
            with self.assertRaises(HTTPException) as duplicate_queued_id:
                main.decide_import_employee(
                    "company-choice-test",
                    payload("id:901", "EMP-900", branch_id, department_id),
                    {"id": user_id},
                )
            self.assertEqual(duplicate_queued_id.exception.status_code, 409)
            main.decide_import_employee(
                "company-choice-test",
                ImportEmployeeDecision(employee_key="id:901", decision="reject"),
                {"id": user_id},
            )
            main.approve_attendance_import("company-choice-test", {"id": user_id})

            con = main.db()
            employee = con.execute(
                "SELECT company_id,branch_id,department_id FROM employees WHERE employee_no='EMP-900'"
            ).fetchone()
            attendance_count = con.execute(
                "SELECT COUNT(*) FROM attendance WHERE employee_id=(SELECT id FROM employees WHERE employee_no='EMP-900')"
            ).fetchone()[0]
            con.close()
            self.assertEqual(employee["company_id"], destination_company_id)
            self.assertEqual(employee["branch_id"], branch_id)
            self.assertEqual(employee["department_id"], department_id)
            self.assertEqual(attendance_count, 1)


class AutomaticPayrollRefreshTests(unittest.TestCase):
    def test_approval_refreshes_prepared_payroll_but_keeps_finalized_locked(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            main, "DB_PATH", Path(folder) / "payroll-test.db"
        ):
            main.init_db()
            con = main.db()
            user_id = con.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
            employee = con.execute(
                "SELECT id FROM employees WHERE employee_no='EMP-001'"
            ).fetchone()
            company_id = con.execute(
                "SELECT company_id FROM employees WHERE id=?", (employee["id"],)
            ).fetchone()["company_id"]
            finalized_period_id = con.execute(
                """INSERT INTO payroll_periods
                   (company_id,name,start_date,end_date,frequency,status)
                   VALUES(?,?,?,?,?,'Draft')""",
                (company_id, "Finalized test", "2026-12-01", "2026-12-15", "Semi-monthly"),
            ).lastrowid
            draft_period_id = con.execute(
                """INSERT INTO payroll_periods
                   (company_id,name,start_date,end_date,frequency,status)
                   VALUES(?,?,?,?,?,'Draft')""",
                (company_id, "Draft test", "2026-12-01", "2026-12-15", "Semi-monthly"),
            ).lastrowid
            con.execute(
                """INSERT INTO biometric_imports
                   (batch_id,company_id,original_filename,stored_path,uploaded_by,
                    date_start,date_end)
                   VALUES(?,?,?,?,?,?,?)""",
                ("automatic-payroll-test", company_id, "report.csv", "unused",
                 user_id, "2026-12-12", "2026-12-12"),
            )
            import_id = con.execute(
                "SELECT id FROM biometric_imports WHERE batch_id='automatic-payroll-test'"
            ).fetchone()["id"]
            con.execute(
                """INSERT INTO attendance_import_employees
                   (import_id,employee_key,biometric_id,employee_name,employee_id,
                    classification,decision)
                   VALUES(?,?,?,?,?,'existing','matched')""",
                (import_id, "id:1", "1", "Juan Dela Cruz", employee["id"]),
            )
            con.execute(
                """INSERT INTO attendance_import_rows
                   (import_id,employee_key,work_date,time_in,time_out,hours_worked,status)
                   VALUES(?,?,?,?,?,?,?)""",
                (import_id, "id:1", "2026-12-12", "09:00:00", "17:00:00", 8, "Present"),
            )
            con.commit()
            con.close()

            main.process_payroll(1, {"id": user_id})
            main.process_payroll(finalized_period_id, {"id": user_id})
            main.finalize_payroll(finalized_period_id, {"id": user_id})
            result = main.approve_attendance_import(
                "automatic-payroll-test", {"id": user_id}
            )

            con = main.db()
            prepared_run = con.execute(
                "SELECT * FROM payroll_runs WHERE period_id=1 AND employee_id=?",
                (employee["id"],),
            ).fetchone()
            finalized_run = con.execute(
                "SELECT * FROM payroll_runs WHERE period_id=? AND employee_id=?",
                (finalized_period_id, employee["id"]),
            ).fetchone()
            draft_period = con.execute(
                "SELECT status FROM payroll_periods WHERE id=?", (draft_period_id,)
            ).fetchone()
            draft_runs = con.execute(
                "SELECT COUNT(*) FROM payroll_runs WHERE period_id=?", (draft_period_id,)
            ).fetchone()[0]
            con.close()

            self.assertEqual(result["payroll_periods_updated"], [1])
            self.assertEqual(prepared_run["attendance_days"], 1)
            self.assertEqual(
                json.loads(prepared_run["attendance_snapshot"])[0]["time_in"], "09:00:00"
            )
            payroll_register = main.payroll_runs(period_id=1, user={"id": user_id})
            employee_register = next(
                run for run in payroll_register if run["employee_no"] == "EMP-001"
            )
            self.assertEqual(
                employee_register["attendance_records"][0]["time_out"], "17:00:00"
            )
            self.assertEqual(finalized_run["attendance_days"], 0)
            self.assertEqual(finalized_run["status"], "Finalized")
            self.assertEqual(draft_period["status"], "Draft")
            self.assertEqual(draft_runs, 0)


class PayrollFrequencyTests(unittest.TestCase):
    def test_weekly_and_every_fifteen_days_payroll_use_matching_employees_and_amounts(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            main, "DB_PATH", Path(folder) / "payroll-frequency-test.db"
        ):
            main.init_db()
            con = main.db()
            user_id = con.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
            employee = con.execute(
                "SELECT id,company_id FROM employees WHERE employee_no='EMP-001'"
            ).fetchone()
            con.execute(
                "UPDATE employees SET pay_frequency='Weekly' WHERE id=?",
                (employee["id"],),
            )
            weekly_period_id = con.execute(
                """INSERT INTO payroll_periods
                   (company_id,name,start_date,end_date,frequency,status)
                   VALUES(?,?,?,?,?,'Draft')""",
                (employee["company_id"], "Weekly test", "2026-12-01",
                 "2026-12-07", "Weekly"),
            ).lastrowid
            con.commit()
            con.close()

            semi_monthly_result = main.process_payroll(1, {"id": user_id})
            weekly_result = main.process_payroll(weekly_period_id, {"id": user_id})

            con = main.db()
            weekly_run = con.execute(
                "SELECT * FROM payroll_runs WHERE period_id=?",
                (weekly_period_id,),
            ).fetchone()
            semi_monthly_run = con.execute(
                "SELECT * FROM payroll_runs WHERE period_id=1"
            ).fetchone()
            con.close()

            self.assertEqual(semi_monthly_result["processed"], 1)
            self.assertEqual(weekly_result["processed"], 1)
            self.assertEqual(weekly_result["frequency"], "Weekly")
            self.assertEqual(weekly_run["basic_pay"], 21923.08)
            self.assertEqual(weekly_run["sss"], 0)
            self.assertEqual(weekly_run["philhealth"], 0)
            self.assertEqual(weekly_run["pagibig"], 0)
            self.assertEqual(weekly_run["withholding_tax"], 0)
            self.assertEqual(weekly_run["total_deductions"], 0)
            self.assertEqual(weekly_run["net_pay"], weekly_run["gross_pay"])
            self.assertEqual(semi_monthly_run["basic_pay"], 36000)
            self.assertEqual(semi_monthly_run["sss"], 0)
            self.assertEqual(semi_monthly_run["pagibig"], 0)

    def test_not_tracked_employee_keeps_pay_but_has_no_attendance_snapshot_or_deductions(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            main, "DB_PATH", Path(folder) / "payroll-not-tracked-test.db"
        ):
            main.init_db()
            con = main.db()
            user_id = con.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
            employee = con.execute(
                "SELECT id,company_id FROM employees WHERE employee_no='EMP-001'"
            ).fetchone()
            con.execute(
                "UPDATE employees SET attendance_tracked=0 WHERE id=?",
                (employee["id"],),
            )
            con.execute(
                """INSERT INTO attendance(employee_id,work_date,time_in,time_out,hours_worked,status)
                   VALUES(?,?,?,?,?,?)""",
                (employee["id"], "2026-12-03", "09:00", "17:00", 8, "Present"),
            )
            con.execute(
                """INSERT INTO payroll_periods
                   (company_id,name,start_date,end_date,frequency,status)
                   VALUES(?,?,?,?,?,'Draft')""",
                (employee["company_id"], "No attendance tracking",
                 "2026-12-01", "2026-12-15", "Semi-monthly"),
            )
            period_id = con.execute(
                "SELECT id FROM payroll_periods WHERE name='No attendance tracking'"
            ).fetchone()["id"]
            con.commit()
            con.close()

            main.process_payroll(period_id, {"id": user_id})

            con = main.db()
            run = con.execute(
                "SELECT * FROM payroll_runs WHERE period_id=?", (period_id,)
            ).fetchone()
            con.close()
            self.assertEqual(run["attendance_tracked"], 0)
            self.assertEqual(run["attendance_days"], 0)
            self.assertEqual(json.loads(run["attendance_snapshot"]), [])
            self.assertEqual(run["total_deductions"], 0)
            self.assertEqual(run["net_pay"], run["gross_pay"])


class BiometricTrackingPreferenceTests(unittest.TestCase):
    def test_biometric_rows_for_not_tracked_employee_are_skipped_on_approval(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            main, "DB_PATH", Path(folder) / "payroll-not-tracked-import-test.db"
        ):
            main.init_db()
            con = main.db()
            user_id = con.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
            employee = con.execute(
                "SELECT id,company_id FROM employees WHERE employee_no='EMP-001'"
            ).fetchone()
            con.execute(
                """UPDATE employees
                   SET attendance_tracked=0,biometric_id='NO-BIOMETRIC' WHERE id=?""",
                (employee["id"],),
            )
            con.execute(
                """INSERT INTO biometric_imports
                   (batch_id,company_id,original_filename,stored_path,uploaded_by)
                   VALUES(?,?,?,?,?)""",
                ("not-tracked-import-test", employee["company_id"],
                 "report.csv", "unused", user_id),
            )
            import_id = con.execute(
                "SELECT id FROM biometric_imports WHERE batch_id='not-tracked-import-test'"
            ).fetchone()["id"]
            main._stage_parsed_import(
                con, import_id, employee["company_id"], {
                    "rows": [{
                        "employee_key": "id:NO-BIOMETRIC",
                        "biometric_id": "NO-BIOMETRIC",
                        "employee_name": "Test Employee",
                        "work_date": "2026-12-01",
                        "time_in": "09:00:00",
                        "time_out": "17:00:00",
                    }]
                },
            )
            con.commit()
            con.close()

            result = main.approve_attendance_import(
                "not-tracked-import-test", {"id": user_id}
            )

            con = main.db()
            count = con.execute(
                "SELECT COUNT(*) FROM attendance WHERE employee_id=?", (employee["id"],)
            ).fetchone()[0]
            con.close()
            self.assertEqual(result["imported_count"], 0)
            self.assertEqual(result["rejected_count"], 1)
            self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
