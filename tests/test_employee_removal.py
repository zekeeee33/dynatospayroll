import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from backend import main


class EmployeeRemovalTests(unittest.TestCase):
    def test_audit_only_history_is_preserved_when_employee_is_removed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            main, "DB_PATH", Path(folder) / "payroll-test.db"
        ):
            main.init_db()
            con = main.db()
            user_id = con.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
            employee = con.execute(
                "SELECT id,company_id FROM employees WHERE employee_no='EMP-001'"
            ).fetchone()
            con.execute(
                """INSERT INTO audit_logs(user_id,company_id,action,affected_record)
                   VALUES(?,?,?,?)""",
                (user_id, employee["company_id"], "Updated employee", "employee:%s" % employee["id"]),
            )
            con.commit()
            con.close()

            result = main.delete_employee(employee["id"], {"id": user_id})

            con = main.db()
            remaining_employee = con.execute(
                "SELECT id FROM employees WHERE id=?", (employee["id"],)
            ).fetchone()
            audit_actions = [
                row["action"]
                for row in con.execute(
                    "SELECT action FROM audit_logs WHERE affected_record=? ORDER BY id",
                    ("employee:%s" % employee["id"],),
                )
            ]
            con.close()
            self.assertTrue(result["deleted"])
            self.assertIsNone(remaining_employee)
            self.assertEqual(audit_actions, ["Updated employee", "Removed employee"])

    def test_attendance_history_still_blocks_employee_removal(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            main, "DB_PATH", Path(folder) / "payroll-test.db"
        ):
            main.init_db()
            con = main.db()
            user_id = con.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]
            employee = con.execute(
                "SELECT id FROM employees WHERE employee_no='EMP-002'"
            ).fetchone()
            con.execute(
                """INSERT INTO attendance(employee_id,work_date,status)
                   VALUES(?,?,?)""",
                (employee["id"], "2026-12-01", "Present"),
            )
            con.commit()
            con.close()

            with self.assertRaises(HTTPException) as blocked:
                main.delete_employee(employee["id"], {"id": user_id})

            self.assertEqual(blocked.exception.status_code, 409)
            self.assertIn("attendance record", blocked.exception.detail)


if __name__ == "__main__":
    unittest.main()
