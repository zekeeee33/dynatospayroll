import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.biometric import inspect_biometric_columns, parse_biometric_file

DB_PATH = Path(__file__).resolve().parent.parent / "payroll.db"
UPLOAD_DIR = Path(__file__).resolve().parent / "attendance_uploads"
MAX_ATTENDANCE_UPLOAD = 15 * 1024 * 1024
ADMIN_ROLES = {"Super Administrator", "Administrator", "Payroll Administrator"}
app = FastAPI(title="Integrated Group Payroll API", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE,
      password_hash TEXT, role TEXT, company_id INTEGER);
    CREATE TABLE IF NOT EXISTS companies(id INTEGER PRIMARY KEY, code TEXT UNIQUE, name TEXT,
      registered_name TEXT, address TEXT, tin TEXT, status TEXT DEFAULT 'Active');
    CREATE TABLE IF NOT EXISTS branches(id INTEGER PRIMARY KEY, company_id INTEGER, name TEXT,
      address TEXT, status TEXT DEFAULT 'Active');
    CREATE TABLE IF NOT EXISTS departments(id INTEGER PRIMARY KEY, company_id INTEGER,
      name TEXT, status TEXT DEFAULT 'Active');
    CREATE TABLE IF NOT EXISTS employees(id INTEGER PRIMARY KEY, employee_no TEXT UNIQUE,
      company_id INTEGER, branch_id INTEGER, department_id INTEGER, first_name TEXT,
      last_name TEXT, email TEXT, position TEXT, employment_type TEXT, monthly_salary REAL,
      pay_frequency TEXT NOT NULL DEFAULT 'Semi-monthly',
      status TEXT DEFAULT 'Active', bank_account TEXT, biometric_id TEXT,
      attendance_tracked INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY, employee_id INTEGER,
      work_date TEXT, time_in TEXT, time_out TEXT, hours_worked REAL, status TEXT);
    CREATE TABLE IF NOT EXISTS payroll_periods(id INTEGER PRIMARY KEY, company_id INTEGER,
      name TEXT, start_date TEXT, end_date TEXT, frequency TEXT, status TEXT DEFAULT 'Draft');
    CREATE TABLE IF NOT EXISTS payroll_runs(id INTEGER PRIMARY KEY, period_id INTEGER,
      company_id INTEGER, employee_id INTEGER, basic_pay REAL, overtime_pay REAL DEFAULT 0,
      allowances REAL DEFAULT 0, gross_pay REAL, sss REAL, philhealth REAL, pagibig REAL,
      withholding_tax REAL, loan_deductions REAL DEFAULT 0, total_deductions REAL,
      net_pay REAL, status TEXT DEFAULT 'Draft', attendance_tracked INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS loans(id INTEGER PRIMARY KEY, employee_id INTEGER,
      loan_type TEXT, principal REAL, balance REAL, monthly_amortization REAL, status TEXT);
    CREATE TABLE IF NOT EXISTS leaves(id INTEGER PRIMARY KEY, employee_id INTEGER,
      leave_type TEXT, start_date TEXT, end_date TEXT, days REAL, reason TEXT, status TEXT);
    CREATE TABLE IF NOT EXISTS audit_logs(id INTEGER PRIMARY KEY, user_id INTEGER,
      company_id INTEGER, action TEXT, affected_record TEXT, old_value TEXT, new_value TEXT,
      ip_address TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS auth_sessions(
      id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), token_hash TEXT UNIQUE NOT NULL,
      expires_at TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS attendance_policies(
      company_id INTEGER PRIMARY KEY REFERENCES companies(id), shift_start TEXT, shift_end TEXT,
      break_minutes INTEGER, grace_minutes INTEGER, workdays_json TEXT,
      standard_daily_hours REAL, overtime_multiplier REAL, monthly_working_days REAL,
      updated_by INTEGER, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS biometric_imports(
      id INTEGER PRIMARY KEY, batch_id TEXT UNIQUE NOT NULL, company_id INTEGER NOT NULL REFERENCES companies(id),
      original_filename TEXT NOT NULL, stored_path TEXT NOT NULL, uploaded_by INTEGER NOT NULL REFERENCES users(id),
      date_start TEXT, date_end TEXT, status TEXT NOT NULL DEFAULT 'Review',
      total_records INTEGER NOT NULL DEFAULT 0, matched_count INTEGER NOT NULL DEFAULT 0,
      new_count INTEGER NOT NULL DEFAULT 0, imported_count INTEGER NOT NULL DEFAULT 0,
      duplicate_count INTEGER NOT NULL DEFAULT 0, rejected_count INTEGER NOT NULL DEFAULT 0,
      review_count INTEGER NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
      approved_at TEXT, approved_by INTEGER REFERENCES users(id), column_mapping_json TEXT, sheet_name TEXT);
    CREATE TABLE IF NOT EXISTS attendance_import_employees(
      import_id INTEGER NOT NULL REFERENCES biometric_imports(id), employee_key TEXT NOT NULL, biometric_id TEXT,
      employee_name TEXT NOT NULL, employee_id INTEGER REFERENCES employees(id), classification TEXT NOT NULL,
      decision TEXT NOT NULL DEFAULT 'pending', registration_json TEXT,
      PRIMARY KEY(import_id, employee_key));
    CREATE TABLE IF NOT EXISTS attendance_import_rows(
      id INTEGER PRIMARY KEY, import_id INTEGER NOT NULL REFERENCES biometric_imports(id),
      employee_key TEXT NOT NULL,
      work_date TEXT NOT NULL, time_in TEXT, time_out TEXT, hours_worked REAL,
      minutes_late INTEGER NOT NULL DEFAULT 0, minutes_undertime INTEGER NOT NULL DEFAULT 0,
      overtime_minutes INTEGER NOT NULL DEFAULT 0, overtime_approved INTEGER NOT NULL DEFAULT 0,
      status TEXT NOT NULL, review_flags TEXT NOT NULL DEFAULT '[]',
      row_decision TEXT NOT NULL DEFAULT 'import', existing_attendance_id INTEGER,
      correction_reason TEXT, source_row INTEGER,
      UNIQUE(import_id, employee_key, work_date),
      FOREIGN KEY(import_id,employee_key)
        REFERENCES attendance_import_employees(import_id,employee_key));
    """)
    _ensure_column(con, "biometric_imports", "source_sha256", "TEXT")
    _ensure_column(con, "biometric_imports", "column_mapping_json", "TEXT")
    _ensure_column(con, "biometric_imports", "sheet_name", "TEXT")
    for column in ("minutes_late", "minutes_undertime", "overtime_minutes", "overtime_approved"):
        _ensure_column(con, "attendance_import_rows", column, "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(con, "employees", "biometric_id", "TEXT")
    _ensure_column(
        con, "employees", "pay_frequency",
        "TEXT NOT NULL DEFAULT 'Semi-monthly'",
    )
    _ensure_column(
        con, "employees", "attendance_tracked", "INTEGER NOT NULL DEFAULT 1"
    )
    for column, definition in (
        ("import_id", "INTEGER"),
        ("biometric_id", "TEXT"),
        ("minutes_late", "INTEGER NOT NULL DEFAULT 0"),
        ("minutes_undertime", "INTEGER NOT NULL DEFAULT 0"),
        ("overtime_minutes", "INTEGER NOT NULL DEFAULT 0"),
        ("overtime_approved", "INTEGER NOT NULL DEFAULT 0"),
        ("review_notes", "TEXT"),
    ):
        _ensure_column(con, "attendance", column, definition)
    for column, definition in (
        ("attendance_days", "INTEGER NOT NULL DEFAULT 0"),
        ("attendance_tracked", "INTEGER NOT NULL DEFAULT 1"),
        ("late_minutes", "INTEGER NOT NULL DEFAULT 0"),
        ("undertime_minutes", "INTEGER NOT NULL DEFAULT 0"),
        ("overtime_minutes", "INTEGER NOT NULL DEFAULT 0"),
        ("attendance_snapshot", "TEXT"),
        ("employee_no_snapshot", "TEXT"),
        ("employee_name_snapshot", "TEXT"),
        ("employee_first_name_snapshot", "TEXT"),
        ("employee_last_name_snapshot", "TEXT"),
        ("position_snapshot", "TEXT"),
        ("monthly_salary_snapshot", "REAL"),
    ):
        _ensure_column(con, "payroll_runs", column, definition)
    con.execute("CREATE INDEX IF NOT EXISTS idx_attendance_employee_date ON attendance(employee_id, work_date)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_import_rows_batch ON attendance_import_rows(import_id)")
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_employee_company_biometric "
        "ON employees(company_id,biometric_id) WHERE biometric_id IS NOT NULL AND biometric_id<>''"
    )
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_import_company_hash "
        "ON biometric_imports(company_id,source_sha256) WHERE source_sha256 IS NOT NULL"
    )
    con.execute(
        "UPDATE companies SET name='Dynatos Ventures Company Inc.', registered_name='Dynatos Ventures Company Inc.' WHERE code='HOLD'"
    )
    count = con.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
    if count == 0:
        con.executemany("INSERT INTO companies(code,name,registered_name,address,tin,status) VALUES(?,?,?,?,?,?)", [
            ("HOLD", "Dynatos Ventures Company Inc.", "Dynatos Ventures Company Inc.", "Makati City", "000-111-222-000", "Active"),
            ("NORTH", "North Trading Company", "North Trading Company Inc.", "Cebu City", "111-222-333-000", "Active"),
            ("SUN", "Sunrise Services", "Sunrise Services Philippines Corp.", "Davao City", "222-333-444-000", "Active"),
        ])
        con.executemany("INSERT INTO departments(company_id,name) VALUES(?,?)", [
            (1,"Executive"),(1,"Finance"),(1,"Human Resources"),(2,"Operations"),(2,"Sales"),
            (2,"Accounting"),(3,"Operations"),(3,"IT"),(3,"Administration")])
        con.executemany("INSERT INTO branches(company_id,name,address) VALUES(?,?,?)", [
            (1,"Head Office","Makati City"),(2,"Cebu Branch","Cebu City"),(2,"Tacloban Branch","Tacloban City"),
            (3,"Davao Branch","Davao City")])
        con.execute("INSERT INTO users(name,email,password_hash,role,company_id) VALUES(?,?,?,?,?)",
                    ("Maria Santos","admin@payrollpro.ph",hash_password("Admin@123"),"Super Administrator",None))
        employees = [
            ("EMP-001",1,1,1,"Juan","Dela Cruz","juan.delacruz@group.ph","Chief Financial Officer","Regular",95000),
            ("EMP-002",1,1,2,"Ana","Reyes","ana.reyes@group.ph","HR Manager","Regular",72000),
            ("EMP-003",2,2,4,"Mark","Villanueva","mark.v@north.ph","Operations Supervisor","Regular",48000),
            ("EMP-004",2,2,5,"Liza","Garcia","liza.g@north.ph","Sales Executive","Regular",39000),
            ("EMP-005",3,4,7,"Paolo","Lim","paolo.l@sunrise.ph","IT Specialist","Regular",56000),
            ("EMP-006",3,4,9,"Sofia","Tan","sofia.t@sunrise.ph","HR Officer","Regular",38000),
        ]
        con.executemany("""INSERT INTO employees(employee_no,company_id,branch_id,department_id,first_name,last_name,
          email,position,employment_type,monthly_salary,status) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
          [(*e,"Active") for e in employees])
        con.execute("""INSERT INTO payroll_periods(company_id,name,start_date,end_date,frequency,status)
          VALUES(1,'December 1-15, 2026','2026-12-01','2026-12-15','Semi-monthly','Draft')""")
    con.commit()
    con.close()


def _ensure_column(con: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row["name"] for row in con.execute("PRAGMA table_info(%s)" % table)}
    if column not in columns:
        con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, definition))


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def rows(con, sql, params=()):
    return [dict(r) for r in con.execute(sql, params).fetchall()]


@app.on_event("startup")
def startup():
    init_db()


@app.get("/api/health")
def health():
    return {"status": "ok", "database": "connected"}


class LoginRequest(BaseModel):
    email: str
    password: str


@app.post("/api/auth/login")
def login(payload: LoginRequest):
    con = db()
    user = con.execute("SELECT * FROM users WHERE email=? AND password_hash=?",
                       (payload.email, hash_password(payload.password))).fetchone()
    if not user:
        con.close()
        raise HTTPException(401, "Invalid email or password")
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    con.execute("DELETE FROM auth_sessions WHERE expires_at<=?", (datetime.now(timezone.utc).isoformat(),))
    con.execute(
        "INSERT INTO auth_sessions(user_id,token_hash,expires_at) VALUES(?,?,?)",
        (user["id"], hash_password(token), expires_at),
    )
    con.commit()
    con.close()
    return {"access_token": token, "user": dict(user) | {"password_hash": "********"}}


def require_admin(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Administrator sign-in is required")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(401, "Administrator sign-in is required")
    con = db()
    try:
        row = con.execute(
            """SELECT u.id,u.name,u.email,u.role,u.company_id
               FROM auth_sessions s JOIN users u ON u.id=s.user_id
               WHERE s.token_hash=? AND s.expires_at>?""",
            (hash_password(token), datetime.now(timezone.utc).isoformat()),
        ).fetchone()
    finally:
        con.close()
    if not row:
        raise HTTPException(401, "Session expired. Please sign in again.")
    if row["role"] not in ADMIN_ROLES:
        raise HTTPException(403, "Administrator access is required")
    return dict(row)


@app.post("/api/auth/logout")
def logout(authorization: Optional[str] = Header(default=None), user=Depends(require_admin)):
    token = authorization[7:].strip()
    con = db()
    con.execute("DELETE FROM auth_sessions WHERE token_hash=?", (hash_password(token),))
    con.commit()
    con.close()
    return {"status": "signed out"}


@app.get("/api/dashboard")
def dashboard(user=Depends(require_admin)):
    con = db()
    company_count = con.execute("SELECT COUNT(*) FROM companies WHERE status='Active'").fetchone()[0]
    employee_count = con.execute("SELECT COUNT(*) FROM employees WHERE status='Active'").fetchone()[0]
    payroll = con.execute("SELECT COALESCE(SUM(net_pay),0) FROM payroll_runs").fetchone()[0]
    pending = con.execute("SELECT COUNT(*) FROM payroll_runs WHERE status!='Finalized'").fetchone()[0]
    return {
        "companies": company_count, "employees": employee_count,
        "monthlyPayroll": float(payroll), "pendingApprovals": pending,
        "companySummary": rows(con, "SELECT c.name, COUNT(e.id) employees, COALESCE(SUM(e.monthly_salary),0) monthly_cost "
                                     "FROM companies c LEFT JOIN employees e ON e.company_id=c.id "
                                     "WHERE c.status='Active' GROUP BY c.id"),
        "recentActivity": rows(con, "SELECT action, affected_record, created_at FROM audit_logs ORDER BY id DESC LIMIT 8")
    }


@app.get("/api/companies")
def companies(user=Depends(require_admin)):
    con = db(); result = rows(con, "SELECT c.*, (SELECT COUNT(*) FROM branches b WHERE b.company_id=c.id) branches,"
                                  "(SELECT COUNT(*) FROM employees e WHERE e.company_id=c.id) employees FROM companies c")
    con.close(); return result


class CompanyRequest(BaseModel):
    code: str
    name: str
    registered_name: str
    address: str
    tin: str


@app.post("/api/companies")
def create_company(payload: CompanyRequest, user=Depends(require_admin)):
    con = db()
    try:
        cur = con.execute("INSERT INTO companies(code,name,registered_name,address,tin) VALUES(?,?,?,?,?)",
                          (payload.code,payload.name,payload.registered_name,payload.address,payload.tin))
        con.commit(); company_id = cur.lastrowid
    except sqlite3.IntegrityError:
        con.close(); raise HTTPException(409, "Company code already exists")
    con.close(); return {"id": company_id}


@app.put("/api/companies/{company_id}")
def update_company(company_id: int, payload: CompanyRequest, user=Depends(require_admin)):
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        existing = con.execute(
            "SELECT * FROM companies WHERE id=?", (company_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(404, "Company not found")
        con.execute(
            """UPDATE companies SET code=?,name=?,registered_name=?,address=?,tin=?
               WHERE id=?""",
            (payload.code, payload.name, payload.registered_name,
             payload.address, payload.tin, company_id),
        )
        _write_audit(
            con, user["id"], company_id, "Updated company",
            "company:%s" % company_id, dict(existing), payload.model_dump(),
        )
        con.commit()
        return {"id": company_id}
    except HTTPException:
        con.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        con.rollback()
        raise HTTPException(409, "Company code already exists.") from exc
    finally:
        con.close()


@app.delete("/api/companies/{company_id}")
def delete_company(company_id: int, user=Depends(require_admin)):
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        company = con.execute(
            "SELECT * FROM companies WHERE id=?", (company_id,)
        ).fetchone()
        if not company:
            raise HTTPException(404, "Company not found")
        dependencies = (
            ("employees", "employee", "employees"),
            ("branches", "branch", "branches"),
            ("departments", "department", "departments"),
            ("payroll_periods", "payroll period", "payroll periods"),
            ("payroll_runs", "payroll record", "payroll records"),
            ("attendance_policies", "attendance policy", "attendance policies"),
            ("biometric_imports", "attendance import", "attendance imports"),
            ("users", "user account", "user accounts"),
            ("audit_logs", "audit record", "audit records"),
        )
        linked = [
            (singular, plural, con.execute(
                "SELECT COUNT(*) FROM %s WHERE company_id=?" % table,
                (company_id,),
            ).fetchone()[0])
            for table, singular, plural in dependencies
        ]
        linked = [(singular, plural, count) for singular, plural, count in linked if count]
        if linked:
            details = ", ".join(
                "%s %s" % (count, singular if count == 1 else plural)
                for singular, plural, count in linked
            )
            raise HTTPException(
                409, "Cannot delete this company while it has linked records: %s." % details
            )
        con.execute("DELETE FROM companies WHERE id=?", (company_id,))
        _write_audit(
            con, user["id"], None, "Deleted company",
            "company:%s" % company_id,
            {"id": company_id, "name": company["name"], "code": company["code"]},
            {"deleted": True},
        )
        con.commit()
        return {"id": company_id, "deleted": True}
    except HTTPException:
        con.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        con.rollback()
        raise HTTPException(
            409, "Cannot delete this company while it has linked records."
        ) from exc
    finally:
        con.close()


@app.get("/api/employees")
def employees(
    company_id: Optional[int] = None,
    status: Optional[str] = None,
    user=Depends(require_admin),
):
    con = db()
    where, params = [], []
    if company_id: where.append("e.company_id=?"); params.append(company_id)
    if status: where.append("e.status=?"); params.append(status)
    sql = """SELECT e.*, c.name company_name, b.name branch_name, d.name department_name
      FROM employees e JOIN companies c ON c.id=e.company_id LEFT JOIN branches b ON b.id=e.branch_id
      LEFT JOIN departments d ON d.id=e.department_id"""
    if where: sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY e.last_name, e.first_name"
    result = rows(con, sql, params)
    for item in result:
        item["attendance_tracked"] = bool(item["attendance_tracked"])
    con.close()
    return result


class EmployeeRequest(BaseModel):
    employee_no: str
    company_id: int
    branch_id: int
    department_id: int
    first_name: str
    last_name: str
    email: str = ""
    position: str
    employment_type: str = "Regular"
    monthly_salary: float = Field(gt=0)
    pay_frequency: Literal["Weekly", "Semi-monthly"] = "Semi-monthly"
    attendance_tracked: bool = True
    biometric_id: Optional[str] = None


class EmployeeStatusRequest(BaseModel):
    status: str


@app.post("/api/employees")
def create_employee(payload: EmployeeRequest, user=Depends(require_admin)):
    con = db()
    try:
        cur = con.execute("""INSERT INTO employees(employee_no,company_id,branch_id,department_id,first_name,last_name,email,
          position,employment_type,monthly_salary,pay_frequency,status,biometric_id,attendance_tracked)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          (payload.employee_no,payload.company_id,payload.branch_id,payload.department_id,payload.first_name,
           payload.last_name,payload.email,payload.position,payload.employment_type,payload.monthly_salary,
           payload.pay_frequency,"Active",payload.biometric_id,int(payload.attendance_tracked)))
        con.commit()
    except sqlite3.IntegrityError as exc:
        con.close(); raise HTTPException(409, str(exc))
    con.close(); return {"id": cur.lastrowid}


@app.put("/api/employees/{employee_id}")
def update_employee(employee_id: int, payload: EmployeeRequest, user=Depends(require_admin)):
    con = db()
    try:
        existing = con.execute(
            "SELECT * FROM employees WHERE id=?", (employee_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(404, "Employee not found")
        if not con.execute(
            "SELECT id FROM companies WHERE id=?", (payload.company_id,)
        ).fetchone():
            raise HTTPException(422, "Choose a valid company.")
        if not con.execute(
            "SELECT id FROM branches WHERE id=? AND company_id=?",
            (payload.branch_id, payload.company_id),
        ).fetchone():
            raise HTTPException(422, "Choose a branch belonging to the selected company.")
        if not con.execute(
            "SELECT id FROM departments WHERE id=? AND company_id=?",
            (payload.department_id, payload.company_id),
        ).fetchone():
            raise HTTPException(422, "Choose a department belonging to the selected company.")
        con.execute(
            """UPDATE employees SET employee_no=?,company_id=?,branch_id=?,department_id=?,
               first_name=?,last_name=?,email=?,position=?,employment_type=?,monthly_salary=?,pay_frequency=?,
               attendance_tracked=?
               WHERE id=?""",
            (payload.employee_no, payload.company_id, payload.branch_id,
             payload.department_id, payload.first_name, payload.last_name,
             payload.email, payload.position, payload.employment_type,
             payload.monthly_salary, payload.pay_frequency,
             int(payload.attendance_tracked), employee_id),
        )
        _write_audit(
            con, user["id"], payload.company_id, "Updated employee",
            "employee:%s" % employee_id, dict(existing), payload.model_dump(),
        )
        con.commit()
        return {"id": employee_id}
    except HTTPException:
        con.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        con.rollback()
        raise HTTPException(409, str(exc)) from exc
    finally:
        con.close()


@app.put("/api/employees/{employee_id}/status")
def update_employee_status(
    employee_id: int, payload: EmployeeStatusRequest, user=Depends(require_admin)
):
    if payload.status not in {"Active", "Inactive"}:
        raise HTTPException(422, "Employee status must be Active or Inactive.")
    con = db()
    try:
        employee = con.execute(
            "SELECT company_id,status FROM employees WHERE id=?", (employee_id,)
        ).fetchone()
        if not employee:
            raise HTTPException(404, "Employee not found")
        con.execute(
            "UPDATE employees SET status=? WHERE id=?", (payload.status, employee_id)
        )
        _write_audit(
            con, user["id"], employee["company_id"], "Changed employee status",
            "employee:%s" % employee_id, {"status": employee["status"]},
            {"status": payload.status},
        )
        con.commit()
        return {"id": employee_id, "status": payload.status}
    except HTTPException:
        con.rollback()
        raise
    finally:
        con.close()


@app.delete("/api/employees/{employee_id}")
def delete_employee(employee_id: int, user=Depends(require_admin)):
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        employee = con.execute(
            "SELECT id,employee_no,company_id FROM employees WHERE id=?",
            (employee_id,),
        ).fetchone()
        if not employee:
            raise HTTPException(404, "Employee not found")
        dependencies = (
            ("attendance", "attendance record", "attendance records"),
            ("payroll_runs", "payroll record", "payroll records"),
            ("loans", "loan or advance", "loans or advances"),
            ("leaves", "leave record", "leave records"),
            ("attendance_import_employees", "attendance import", "attendance imports"),
        )
        linked = [
            (singular, plural, con.execute(
                "SELECT COUNT(*) FROM %s WHERE employee_id=?" % table,
                (employee_id,),
            ).fetchone()[0])
            for table, singular, plural in dependencies
        ]
        linked = [(singular, plural, count) for singular, plural, count in linked if count]
        if linked:
            details = ", ".join(
                "%s %s" % (count, singular if count == 1 else plural)
                for singular, plural, count in linked
            )
            raise HTTPException(
                409, "Cannot remove this employee while linked records exist: %s. Deactivate the employee instead."
                % details,
            )
        con.execute("DELETE FROM employees WHERE id=?", (employee_id,))
        _write_audit(
            con, user["id"], employee["company_id"], "Removed employee",
            "employee:%s" % employee_id,
            {"id": employee_id, "employee_no": employee["employee_no"]},
            {"removed": True},
        )
        con.commit()
        return {"id": employee_id, "deleted": True}
    except HTTPException:
        con.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        con.rollback()
        raise HTTPException(
            409, "Cannot remove this employee while linked records exist. Deactivate the employee instead."
        ) from exc
    finally:
        con.close()


@app.get("/api/departments")
def departments(company_id: Optional[int] = None, user=Depends(require_admin)):
    con = db(); sql = "SELECT * FROM departments"; params = ()
    if company_id: sql += " WHERE company_id=?"; params=(company_id,)
    result=rows(con,sql,params); con.close(); return result


class OrganizationUnitRequest(BaseModel):
    company_id: int
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(default="", max_length=250)


@app.post("/api/departments")
def create_department(payload: OrganizationUnitRequest, user=Depends(require_admin)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, "Department name cannot be blank.")
    con = db()
    try:
        if not con.execute(
            "SELECT id FROM companies WHERE id=?", (payload.company_id,)
        ).fetchone():
            raise HTTPException(404, "Company not found")
        if con.execute(
            """SELECT id FROM departments WHERE company_id=?
               AND lower(trim(name))=lower(?)""",
            (payload.company_id, name),
        ).fetchone():
            raise HTTPException(409, "That department already exists for this company.")
        cursor = con.execute(
            "INSERT INTO departments(company_id,name) VALUES(?,?)",
            (payload.company_id, name),
        )
        _write_audit(
            con, user["id"], payload.company_id, "Added department",
            "department:%s" % cursor.lastrowid, None, {"name": name},
        )
        con.commit()
        return {"id": cursor.lastrowid, "name": name}
    except HTTPException:
        con.rollback()
        raise
    finally:
        con.close()


@app.get("/api/branches")
def branches(company_id: Optional[int] = None, user=Depends(require_admin)):
    con = db(); sql="SELECT * FROM branches"; params=()
    if company_id: sql += " WHERE company_id=?"; params=(company_id,)
    result=rows(con,sql,params); con.close(); return result


@app.post("/api/branches")
def create_branch(payload: OrganizationUnitRequest, user=Depends(require_admin)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, "Branch name cannot be blank.")
    con = db()
    try:
        if not con.execute(
            "SELECT id FROM companies WHERE id=?", (payload.company_id,)
        ).fetchone():
            raise HTTPException(404, "Company not found")
        if con.execute(
            """SELECT id FROM branches WHERE company_id=?
               AND lower(trim(name))=lower(?)""",
            (payload.company_id, name),
        ).fetchone():
            raise HTTPException(409, "That branch already exists for this company.")
        cursor = con.execute(
            "INSERT INTO branches(company_id,name,address) VALUES(?,?,?)",
            (payload.company_id, name, payload.address.strip()),
        )
        _write_audit(
            con, user["id"], payload.company_id, "Added branch",
            "branch:%s" % cursor.lastrowid, None, {"name": name},
        )
        con.commit()
        return {"id": cursor.lastrowid, "name": name}
    except HTTPException:
        con.rollback()
        raise
    finally:
        con.close()


def _write_audit(con, user_id, company_id, action, affected_record, old_value=None, new_value=None):
    con.execute(
        """INSERT INTO audit_logs(user_id,company_id,action,affected_record,old_value,new_value)
           VALUES(?,?,?,?,?,?)""",
        (user_id, company_id, action, affected_record,
         json.dumps(old_value, default=str) if old_value is not None else None,
         json.dumps(new_value, default=str) if new_value is not None else None),
    )


def _parse_clock(value: Optional[str]) -> Optional[time]:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%H:%M:%S").time()
    except ValueError:
        try:
            return datetime.strptime(value, "%H:%M").time()
        except ValueError:
            raise HTTPException(422, "Times must use HH:MM or HH:MM:SS format")


def _hours_between(time_in: Optional[str], time_out: Optional[str], break_minutes: int = 0):
    start, end = _parse_clock(time_in), _parse_clock(time_out)
    if not start or not end:
        return None
    start_at = datetime.combine(date.min, start)
    end_at = datetime.combine(date.min, end)
    if end_at < start_at:
        end_at += timedelta(days=1)
    return round(max(0, (end_at - start_at).total_seconds() / 3600 - break_minutes / 60), 2)


def _attendance_metrics(time_in: Optional[str], time_out: Optional[str], policy):
    if not time_in or not time_out or not policy:
        return 0, 0, 0
    if not policy.get("shift_start") or not policy.get("shift_end"):
        return 0, 0, 0
    start_clock = _parse_clock(policy["shift_start"])
    end_clock = _parse_clock(policy["shift_end"])
    actual_start_clock, actual_end_clock = _parse_clock(time_in), _parse_clock(time_out)
    if not start_clock or not end_clock or not actual_start_clock or not actual_end_clock:
        return 0, 0, 0
    scheduled_start = datetime.combine(date.min, start_clock)
    scheduled_end = datetime.combine(date.min, end_clock)
    actual_start = datetime.combine(date.min, actual_start_clock)
    actual_end = datetime.combine(date.min, actual_end_clock)
    if scheduled_end <= scheduled_start:
        scheduled_end += timedelta(days=1)
    if actual_end < actual_start:
        actual_end += timedelta(days=1)
    grace = int(policy.get("grace_minutes") or 0)
    late = max(0, int((actual_start - scheduled_start).total_seconds() // 60) - grace)
    undertime = max(0, int((scheduled_end - actual_end).total_seconds() // 60))
    overtime = max(0, int((actual_end - scheduled_end).total_seconds() // 60))
    return late, undertime, overtime


def _policy(con, company_id):
    result = con.execute(
        "SELECT * FROM attendance_policies WHERE company_id=?", (company_id,)
    ).fetchone()
    return dict(result) if result else None


def _match_import_employee(con, company_id, biometric_id):
    key = str(biometric_id or "").strip()
    if not key:
        return None, "new"
    matched = con.execute(
        """SELECT * FROM employees WHERE company_id=? AND
           (lower(trim(COALESCE(biometric_id,'')))=lower(?) OR
            lower(trim(COALESCE(employee_no,'')))=lower(?)) LIMIT 1""",
        (company_id, key, key),
    ).fetchone()
    if matched:
        return matched, (
            "existing" if matched["attendance_tracked"] else "not_tracked"
        )
    other_company = con.execute(
        "SELECT id FROM employees WHERE lower(trim(employee_no))=lower(?) LIMIT 1",
        (key,),
    ).fetchone()
    if other_company:
        return None, "company_mismatch"
    return None, "new"


def _attendance_status(time_in, time_out, policy):
    flags = []
    if not time_in:
        flags.append("missing_time_in")
    if not time_out:
        flags.append("missing_time_out")
    if not policy or not policy.get("shift_start") or not policy.get("shift_end"):
        flags.append("schedule_not_configured")
    status = "Incomplete" if not time_in or not time_out else (
        "For Review" if flags else "Present"
    )
    return status, flags


def _status_with_metrics(status, minutes_late, minutes_undertime, overtime_minutes):
    if status != "Present":
        return status
    labels = []
    if minutes_late:
        labels.append("Late")
    if minutes_undertime:
        labels.append("Undertime")
    if overtime_minutes:
        labels.append("Overtime")
    return " / ".join(labels) if labels else status


def _combine_overnight_rows(parsed_rows, policy):
    if not policy or not policy.get("shift_start") or not policy.get("shift_end"):
        return parsed_rows
    shift_start = _parse_clock(policy["shift_start"])
    shift_end = _parse_clock(policy["shift_end"])
    if not shift_start or not shift_end or shift_end > shift_start:
        return parsed_rows
    by_employee_date = {
        (item["employee_key"], item["work_date"]): item for item in parsed_rows
    }
    consumed = set()
    for item in parsed_rows:
        if not item.get("time_in") or item.get("time_out"):
            continue
        work_date = date.fromisoformat(item["work_date"])
        following_date = (work_date + timedelta(days=1)).isoformat()
        next_item = by_employee_date.get((item["employee_key"], following_date))
        if not next_item or next_item.get("time_in") or not next_item.get("time_out"):
            continue
        out_clock = _parse_clock(next_item["time_out"])
        if out_clock and out_clock <= shift_end:
            item["time_out"] = next_item["time_out"]
            consumed.add((next_item["employee_key"], next_item["work_date"]))
    return [
        item for item in parsed_rows
        if (item["employee_key"], item["work_date"]) not in consumed
    ]


def _stage_parsed_import(con, import_id, company_id, parsed):
    policy = _policy(con, company_id)
    parsed_rows = _combine_overnight_rows(parsed["rows"], policy)
    match_count = 0
    new_count = 0
    review_count = 0
    for item in parsed_rows:
        employee_key = item["employee_key"]
        candidate = con.execute(
            "SELECT * FROM attendance_import_employees WHERE import_id=? AND employee_key=?",
            (import_id, employee_key),
        ).fetchone()
        if not candidate:
            matched, classification = _match_import_employee(
                con, company_id, item.get("biometric_id")
            )
            employee_name = item.get("employee_name") or "Unnamed employee"
            employee_id = matched["id"] if matched else None
            decision = "matched" if matched else "pending"
            con.execute(
                """INSERT INTO attendance_import_employees
                   (import_id,employee_key,biometric_id,employee_name,employee_id,classification,decision)
                   VALUES(?,?,?,?,?,?,?)""",
                (import_id, employee_key, item.get("biometric_id") or None,
                 employee_name, employee_id, classification, decision),
            )
            candidate = con.execute(
                "SELECT * FROM attendance_import_employees WHERE import_id=? AND employee_key=?",
                (import_id, employee_key),
            ).fetchone()
            if classification in {"existing", "not_tracked"}:
                match_count += 1
            else:
                new_count += 1

        flags = []
        time_in, time_out = item.get("time_in"), item.get("time_out")
        status, flags = _attendance_status(time_in, time_out, policy)
        if candidate["classification"] == "company_mismatch":
            flags.append("employee_id_belongs_to_another_company")
            status = "For Review"
        if candidate["classification"] == "new":
            flags.append("new_employee_requires_registration_or_rejection")
            status = "For Review"
        if candidate["classification"] == "not_tracked":
            status = "Not tracked"
        hours = _hours_between(
            time_in, time_out, policy.get("break_minutes") or 0 if policy else 0
        )
        minutes_late, minutes_undertime, overtime_minutes = _attendance_metrics(
            time_in, time_out, policy
        )
        status = _status_with_metrics(
            status, minutes_late, minutes_undertime, overtime_minutes
        )
        existing_attendance = None
        if candidate["employee_id"] and candidate["classification"] != "not_tracked":
            existing_attendance = con.execute(
                "SELECT id,time_in,time_out FROM attendance WHERE employee_id=? AND work_date=?",
                (candidate["employee_id"], item["work_date"]),
            ).fetchone()
        row_decision = (
            "ignore" if candidate["classification"] == "not_tracked" else "import"
        )
        if existing_attendance:
            if (existing_attendance["time_in"] or "") == (time_in or "") and (
                existing_attendance["time_out"] or ""
            ) == (time_out or ""):
                row_decision = "duplicate"
                flags.append("already_imported")
            else:
                row_decision = "review"
                flags.append("existing_record_differs")
                status = "For Review"
        if flags:
            review_count += 1
        con.execute(
            """INSERT INTO attendance_import_rows
               (import_id,employee_key,work_date,time_in,time_out,hours_worked,
                minutes_late,minutes_undertime,overtime_minutes,status,
                review_flags,row_decision,existing_attendance_id,source_row)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (import_id, employee_key, item["work_date"], time_in, time_out, hours,
             minutes_late, minutes_undertime, overtime_minutes,
             status, json.dumps(flags), row_decision,
             existing_attendance["id"] if existing_attendance else None,
             item.get("source_row")),
        )
    con.execute(
        """UPDATE biometric_imports SET total_records=?,matched_count=?,new_count=?,review_count=?
           WHERE id=?""",
        (len(parsed_rows), match_count, new_count, review_count, import_id),
    )


def _import_details(con, batch):
    employees = rows(
        con,
        """SELECT employee_key,biometric_id,employee_name,employee_id,classification,decision,
                  registration_json
           FROM attendance_import_employees WHERE import_id=? ORDER BY employee_name""",
        (batch["id"],),
    )
    for employee in employees:
        employee["registration"] = json.loads(employee.pop("registration_json") or "null")
    attendance_rows = rows(
        con,
        """SELECT r.*,e.employee_name,e.biometric_id,e.classification,e.decision,e.employee_id,
                  p.attendance_tracked employee_attendance_tracked,d.name department_name
           FROM attendance_import_rows r
           JOIN attendance_import_employees e
             ON e.import_id=r.import_id AND e.employee_key=r.employee_key
           LEFT JOIN employees p ON p.id=e.employee_id
           LEFT JOIN departments d ON d.id=p.department_id
           WHERE r.import_id=? ORDER BY r.work_date,e.employee_name""",
        (batch["id"],),
    )
    for item in attendance_rows:
        item["review_flags"] = json.loads(item["review_flags"] or "[]")
    result = dict(batch)
    result.pop("stored_path", None)
    result.pop("source_sha256", None)
    result["column_mapping"] = json.loads(result.pop("column_mapping_json") or "{}")
    result["employees"] = employees
    result["rows"] = attendance_rows
    result["duplicate_upload"] = False
    return result


def _validate_import_employee_no(con, employee_no, import_id, employee_key, candidate_name):
    normalized_employee_no = employee_no.strip()
    if not normalized_employee_no:
        raise HTTPException(422, "Enter a payroll employee ID.")
    if con.execute(
        "SELECT id FROM employees WHERE employee_no=?", (normalized_employee_no,)
    ).fetchone():
        raise HTTPException(
            409,
            "Payroll employee ID '%s' for '%s' is already assigned. Choose a unique ID."
            % (normalized_employee_no, candidate_name),
        )
    queued_candidates = rows(
        con,
        """SELECT employee_key,employee_name,registration_json
           FROM attendance_import_employees
           WHERE import_id=? AND employee_key<>? AND decision='register'""",
        (import_id, employee_key),
    )
    for other in queued_candidates:
        other_registration = json.loads(other["registration_json"] or "{}")
        other_employee_no = (other_registration.get("employee_no") or "").strip()
        if other_employee_no == normalized_employee_no:
            raise HTTPException(
                409,
                "Payroll employee ID '%s' is already queued for '%s'. Give '%s' a unique ID."
                % (normalized_employee_no, other["employee_name"], candidate_name),
            )
    return normalized_employee_no


class AttendancePolicyRequest(BaseModel):
    shift_start: Optional[str] = None
    shift_end: Optional[str] = None
    break_minutes: int = Field(default=0, ge=0, le=720)
    grace_minutes: int = Field(default=0, ge=0, le=240)
    workdays: list[int] = Field(default_factory=list)
    standard_daily_hours: Optional[float] = Field(default=None, gt=0, le=24)
    overtime_multiplier: Optional[float] = Field(default=None, gt=0, le=5)
    monthly_working_days: Optional[float] = Field(default=None, gt=0, le=31)


class EmployeeRegistration(BaseModel):
    employee_no: str = Field(min_length=1, max_length=50)
    company_id: int
    branch_id: int
    department_id: int
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str = Field(default="", max_length=254)
    position: str = Field(min_length=1, max_length=120)
    employment_type: str = "Regular"
    monthly_salary: float = Field(gt=0)
    pay_frequency: Literal["Weekly", "Semi-monthly"] = "Semi-monthly"
    attendance_tracked: bool = True


class ImportEmployeeDecision(BaseModel):
    employee_key: str
    decision: str
    registration: Optional[EmployeeRegistration] = None


class AttendanceRowReview(BaseModel):
    time_in: Optional[str] = None
    time_out: Optional[str] = None
    decision: str
    reason: Optional[str] = Field(default=None, max_length=500)
    overtime_approved: bool = False


@app.get("/api/attendance/policies/{company_id}")
def get_attendance_policy(company_id: int, user=Depends(require_admin)):
    con = db()
    result = _policy(con, company_id)
    con.close()
    if result:
        result["workdays"] = json.loads(result.pop("workdays_json") or "[]")
        result["configured"] = bool(result.get("shift_start") and result.get("shift_end"))
        return result
    return {
        "company_id": company_id,
        "shift_start": None,
        "shift_end": None,
        "break_minutes": 0,
        "grace_minutes": 0,
        "workdays": [],
        "standard_daily_hours": None,
        "overtime_multiplier": None,
        "monthly_working_days": None,
        "configured": False,
    }


@app.put("/api/attendance/policies/{company_id}")
def save_attendance_policy(
    company_id: int, payload: AttendancePolicyRequest, user=Depends(require_admin)
):
    if (payload.shift_start is None) != (payload.shift_end is None):
        raise HTTPException(422, "Configure both shift start and shift end, or leave both blank.")
    if payload.shift_start:
        _parse_clock(payload.shift_start)
        _parse_clock(payload.shift_end)
    if any(day < 0 or day > 6 for day in payload.workdays):
        raise HTTPException(422, "Workdays must be integers from 0 (Monday) to 6 (Sunday).")
    con = db()
    company = con.execute("SELECT id FROM companies WHERE id=?", (company_id,)).fetchone()
    if not company:
        con.close()
        raise HTTPException(404, "Company not found")
    try:
        old_policy = _policy(con, company_id)
        con.execute(
            """INSERT INTO attendance_policies
               (company_id,shift_start,shift_end,break_minutes,grace_minutes,workdays_json,
                standard_daily_hours,overtime_multiplier,monthly_working_days,updated_by,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
               ON CONFLICT(company_id) DO UPDATE SET shift_start=excluded.shift_start,
                 shift_end=excluded.shift_end,break_minutes=excluded.break_minutes,
                 grace_minutes=excluded.grace_minutes,workdays_json=excluded.workdays_json,
                 standard_daily_hours=excluded.standard_daily_hours,
                 overtime_multiplier=excluded.overtime_multiplier,
                 monthly_working_days=excluded.monthly_working_days,
                 updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP""",
            (company_id, payload.shift_start, payload.shift_end, payload.break_minutes,
             payload.grace_minutes, json.dumps(sorted(set(payload.workdays))),
             payload.standard_daily_hours, payload.overtime_multiplier,
             payload.monthly_working_days, user["id"]),
        )
        current_policy = _policy(con, company_id)
        pending_rows = rows(
            con,
            """SELECT r.id,r.time_in,r.time_out,r.row_decision,r.existing_attendance_id,
                      r.review_flags,e.classification
               FROM attendance_import_rows r
               JOIN biometric_imports i ON i.id=r.import_id
               JOIN attendance_import_employees e
                 ON e.import_id=r.import_id AND e.employee_key=r.employee_key
               WHERE i.company_id=? AND i.status='Review'""",
            (company_id,),
        )
        for item in pending_rows:
            status, flags = _attendance_status(
                item["time_in"], item["time_out"], current_policy
            )
            previous_flags = json.loads(item["review_flags"] or "[]")
            for flag in (
                "new_employee_requires_registration_or_rejection",
                "employee_id_belongs_to_another_company",
                "already_imported",
                "existing_record_differs",
            ):
                if flag in previous_flags:
                    flags.append(flag)
            if item["classification"] == "new":
                flags.append("new_employee_requires_registration_or_rejection")
                status = "For Review"
            if item["classification"] == "company_mismatch":
                flags.append("employee_id_belongs_to_another_company")
                status = "For Review"
            if item["row_decision"] == "review":
                flags.append("existing_record_differs")
                status = "For Review"
            hours = _hours_between(
                item["time_in"], item["time_out"], current_policy.get("break_minutes") or 0
            )
            late, undertime, overtime = _attendance_metrics(
                item["time_in"], item["time_out"], current_policy
            )
            status = _status_with_metrics(status, late, undertime, overtime)
            con.execute(
                """UPDATE attendance_import_rows SET hours_worked=?,minutes_late=?,
                   minutes_undertime=?,overtime_minutes=?,status=?,review_flags=? WHERE id=?""",
                (hours, late, undertime, overtime, status, json.dumps(sorted(set(flags))),
                 item["id"]),
            )
        con.execute(
            """UPDATE biometric_imports SET review_count=(
                 SELECT COUNT(*) FROM attendance_import_rows r
                 WHERE r.import_id=biometric_imports.id AND r.status IN ('Incomplete','For Review'))
               WHERE company_id=? AND status='Review'""",
            (company_id,),
        )
        _write_audit(
            con, user["id"], company_id, "Updated attendance policy",
            "company:%s" % company_id, old_policy, payload.model_dump(),
        )
        con.commit()
    except Exception:
        con.rollback()
        con.close()
        raise
    con.close()
    return get_attendance_policy(company_id, user)


@app.get("/api/attendance/summary")
def attendance_summary(
    company_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    user=Depends(require_admin),
):
    con = db()
    clauses, params = [], []
    if company_id:
        clauses.append("e.company_id=?")
        params.append(company_id)
    if start_date:
        clauses.append("a.work_date>=?")
        params.append(start_date)
    if end_date:
        clauses.append("a.work_date<=?")
        params.append(end_date)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    totals = con.execute(
        """SELECT COUNT(*) total_records,
             SUM(CASE WHEN a.status IN ('Present','Late','Undertime','Overtime')
                        OR a.status LIKE '% / %' THEN 1 ELSE 0 END) present,
             SUM(CASE WHEN a.status='Incomplete' THEN 1 ELSE 0 END) incomplete,
             SUM(CASE WHEN a.status='For Review' THEN 1 ELSE 0 END) for_review,
             SUM(CASE WHEN a.minutes_late>0 THEN 1 ELSE 0 END) late,
             SUM(CASE WHEN a.overtime_minutes>0 THEN 1 ELSE 0 END) overtime,
             COALESCE(SUM(a.minutes_late),0) late_minutes,
             COALESCE(SUM(a.minutes_undertime),0) undertime_minutes,
             COALESCE(SUM(a.overtime_minutes),0) overtime_minutes
           FROM attendance a JOIN employees e ON e.id=a.employee_id""" + where,
        params,
    ).fetchone()
    con.close()
    return dict(totals)


@app.get("/api/attendance/records")
def attendance_records(
    company_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
    employee_id: Optional[int] = None,
    user=Depends(require_admin),
):
    clauses, params = [], []
    if company_id:
        clauses.append("e.company_id=?")
        params.append(company_id)
    if start_date:
        clauses.append("a.work_date>=?")
        params.append(start_date)
    if end_date:
        clauses.append("a.work_date<=?")
        params.append(end_date)
    if status:
        clauses.append("a.status=?")
        params.append(status)
    if employee_id:
        clauses.append("e.id=?")
        params.append(employee_id)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    con = db()
    result = rows(
        con,
        """SELECT a.*,e.employee_no,e.first_name,e.last_name,e.company_id,
                  d.name department_name,i.batch_id,i.original_filename
           FROM attendance a JOIN employees e ON e.id=a.employee_id
           LEFT JOIN departments d ON d.id=e.department_id
           LEFT JOIN biometric_imports i ON i.id=a.import_id""" + where +
        " ORDER BY a.work_date DESC,e.last_name,e.first_name",
        params,
    )
    con.close()
    return result


@app.get("/api/attendance/imports")
def list_attendance_imports(user=Depends(require_admin)):
    con = db()
    result = rows(
        con,
        """SELECT i.batch_id,i.company_id,c.name company_name,i.original_filename,
                  i.date_start,i.date_end,i.status,i.total_records,i.matched_count,i.new_count,
                  i.imported_count,i.duplicate_count,i.rejected_count,i.review_count,
                  i.created_at,i.approved_at,u.name uploaded_by_name
           FROM biometric_imports i JOIN companies c ON c.id=i.company_id
           LEFT JOIN users u ON u.id=i.uploaded_by ORDER BY i.id DESC""",
    )
    con.close()
    return result


@app.post("/api/attendance/imports/columns")
async def inspect_attendance_columns(
    file: UploadFile = File(...), user=Depends(require_admin)
):
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if Path(filename).suffix.lower() not in {".xls", ".xlsx", ".csv"}:
        raise HTTPException(415, "Upload an .xls, .xlsx, or .csv attendance report.")
    content = await file.read(MAX_ATTENDANCE_UPLOAD + 1)
    if len(content) > MAX_ATTENDANCE_UPLOAD:
        raise HTTPException(413, "Attendance reports must be 15 MB or smaller.")
    try:
        return inspect_biometric_columns(filename, content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/attendance/imports")
async def create_attendance_import(
    company_id: int = Form(...),
    file: UploadFile = File(...),
    mapping: str = Form("{}"),
    user=Depends(require_admin),
):
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if Path(filename).suffix.lower() not in {".xls", ".xlsx", ".csv"}:
        raise HTTPException(415, "Upload an .xls, .xlsx, or .csv attendance report.")
    content = await file.read(MAX_ATTENDANCE_UPLOAD + 1)
    if len(content) > MAX_ATTENDANCE_UPLOAD:
        raise HTTPException(413, "Attendance reports must be 15 MB or smaller.")
    try:
        mapping_value = json.loads(mapping)
        if not isinstance(mapping_value, dict):
            raise ValueError("Column mapping must be a JSON object.")
        parsed = parse_biometric_file(filename, content, mapping_value or None)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    con = db()
    stored_path = None
    try:
        con.execute("BEGIN IMMEDIATE")
        company = con.execute(
            "SELECT id FROM companies WHERE id=?", (company_id,)
        ).fetchone()
        if not company:
            raise HTTPException(404, "Company not found")
        source_sha256 = hashlib.sha256(content).hexdigest()
        existing_batch = con.execute(
            "SELECT * FROM biometric_imports WHERE company_id=? AND source_sha256=?",
            (company_id, source_sha256),
        ).fetchone()
        if existing_batch:
            result = _import_details(con, existing_batch)
            result["duplicate_upload"] = True
            con.rollback()
            return result

        batch_id = str(uuid.uuid4())
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        stored_path = UPLOAD_DIR / (batch_id + Path(filename).suffix.lower())
        stored_path.write_bytes(content)
        cursor = con.execute(
            """INSERT INTO biometric_imports
               (batch_id,company_id,original_filename,stored_path,uploaded_by,date_start,date_end,
                source_sha256,status,column_mapping_json,sheet_name)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (batch_id, company_id, filename, str(stored_path), user["id"],
             parsed["date_start"], parsed["date_end"], source_sha256, "Review",
             json.dumps(parsed["mapping"]), parsed["sheet_name"]),
        )
        import_id = cursor.lastrowid
        _stage_parsed_import(con, import_id, company_id, parsed)
        _write_audit(
            con, user["id"], company_id, "Uploaded biometric attendance report",
            "import:%s" % batch_id, None,
            {"filename": filename, "records": len(parsed["rows"]),
             "date_start": parsed["date_start"], "date_end": parsed["date_end"]},
        )
        con.commit()
        batch = con.execute("SELECT * FROM biometric_imports WHERE id=?", (import_id,)).fetchone()
        result = _import_details(con, batch)
    except Exception:
        con.rollback()
        if stored_path and stored_path.exists():
            stored_path.unlink()
        raise
    finally:
        con.close()
    result["columns"] = parsed["headers"]
    return result


@app.get("/api/attendance/imports/{batch_id}")
def get_attendance_import(batch_id: str, user=Depends(require_admin)):
    con = db()
    batch = con.execute(
        "SELECT * FROM biometric_imports WHERE batch_id=?", (batch_id,)
    ).fetchone()
    if not batch:
        con.close()
        raise HTTPException(404, "Import batch not found")
    result = _import_details(con, batch)
    con.close()
    return result


@app.post("/api/attendance/imports/{batch_id}/reparse")
def reparse_attendance_import(batch_id: str, user=Depends(require_admin)):
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        batch = con.execute(
            "SELECT * FROM biometric_imports WHERE batch_id=?", (batch_id,)
        ).fetchone()
        if not batch:
            raise HTTPException(404, "Import batch not found")
        if batch["status"] != "Review" or batch["approved_at"]:
            raise HTTPException(409, "Only an unapproved import can be reprocessed.")
        employee_decisions = con.execute(
            """SELECT COUNT(*) FROM attendance_import_employees
               WHERE import_id=? AND
                 (decision NOT IN ('pending','matched') OR registration_json IS NOT NULL)""",
            (batch["id"],),
        ).fetchone()[0]
        row_decisions = con.execute(
            """SELECT COUNT(*) FROM attendance_import_rows
               WHERE import_id=? AND
                 (correction_reason IS NOT NULL OR overtime_approved<>0
                  OR row_decision IN ('replace','ignore'))""",
            (batch["id"],),
        ).fetchone()[0]
        if employee_decisions or row_decisions:
            raise HTTPException(
                409, "Resolve or undo review decisions before reprocessing this import."
            )

        stored_path = Path(batch["stored_path"]).resolve()
        if stored_path.parent != UPLOAD_DIR.resolve() or not stored_path.is_file():
            raise HTTPException(410, "The original uploaded report is no longer available.")
        content = stored_path.read_bytes()
        try:
            mapping = json.loads(batch["column_mapping_json"] or "{}")
            parsed = parse_biometric_file(
                batch["original_filename"], content, mapping or None
            )
        except (ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(422, str(exc)) from exc

        old_value = {
            "records": batch["total_records"],
            "date_start": batch["date_start"],
            "date_end": batch["date_end"],
        }
        con.execute("DELETE FROM attendance_import_rows WHERE import_id=?", (batch["id"],))
        con.execute(
            "DELETE FROM attendance_import_employees WHERE import_id=?", (batch["id"],)
        )
        con.execute(
            """UPDATE biometric_imports SET date_start=?,date_end=?,sheet_name=?,
               column_mapping_json=?,imported_count=0,duplicate_count=0,rejected_count=0
               WHERE id=?""",
            (parsed["date_start"], parsed["date_end"], parsed["sheet_name"],
             json.dumps(parsed["mapping"]), batch["id"]),
        )
        _stage_parsed_import(con, batch["id"], batch["company_id"], parsed)
        _write_audit(
            con, user["id"], batch["company_id"], "Reprocessed biometric attendance report",
            "import:%s" % batch_id, old_value,
            {"records": len(parsed["rows"]), "date_start": parsed["date_start"],
             "date_end": parsed["date_end"]},
        )
        con.commit()
        refreshed = con.execute(
            "SELECT * FROM biometric_imports WHERE id=?", (batch["id"],)
        ).fetchone()
        result = _import_details(con, refreshed)
    except HTTPException:
        con.rollback()
        raise
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return result


@app.put("/api/attendance/imports/{batch_id}/employees/decision")
def decide_import_employee(
    batch_id: str, payload: ImportEmployeeDecision, user=Depends(require_admin)
):
    if payload.decision not in {"register", "reject", "pending"}:
        raise HTTPException(422, "Decision must be register, reject, or pending.")
    if payload.decision == "register" and payload.registration is None:
        raise HTTPException(422, "Complete the employee profile before registering.")
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        batch = con.execute(
            "SELECT * FROM biometric_imports WHERE batch_id=?", (batch_id,)
        ).fetchone()
        if not batch:
            raise HTTPException(404, "Import batch not found")
        if batch["status"] != "Review":
            raise HTTPException(409, "This import is no longer editable.")
        candidate = con.execute(
            """SELECT * FROM attendance_import_employees
               WHERE import_id=? AND employee_key=?""",
            (batch["id"], payload.employee_key),
        ).fetchone()
        if not candidate or candidate["classification"] != "new":
            raise HTTPException(404, "Newly detected employee not found")
        registration_json = None
        if payload.decision == "register":
            registration = payload.registration
            employee_no = _validate_import_employee_no(
                con, registration.employee_no, batch["id"],
                payload.employee_key, candidate["employee_name"],
            )
            if not con.execute(
                "SELECT id FROM companies WHERE id=?", (registration.company_id,)
            ).fetchone():
                raise HTTPException(422, "Choose a valid company for the new employee.")
            branch = con.execute(
                "SELECT id FROM branches WHERE id=? AND company_id=?",
                (registration.branch_id, registration.company_id),
            ).fetchone()
            department = con.execute(
                "SELECT id FROM departments WHERE id=? AND company_id=?",
                (registration.department_id, registration.company_id),
            ).fetchone()
            if not branch or not department:
                raise HTTPException(422, "Choose a branch and department belonging to the selected company.")
            registration_data = registration.model_dump()
            registration_data["employee_no"] = employee_no
            registration_json = json.dumps(registration_data)
        audit_company_id = (
            payload.registration.company_id
            if payload.decision == "register" and payload.registration
            else batch["company_id"]
        )
        con.execute(
            """UPDATE attendance_import_employees SET decision=?,registration_json=?
               WHERE import_id=? AND employee_key=?""",
            (payload.decision, registration_json, batch["id"], payload.employee_key),
        )
        _write_audit(
            con, user["id"], audit_company_id,
            ("Approved new employee registration" if payload.decision == "register"
             else "Rejected newly detected employee" if payload.decision == "reject"
             else "Reopened newly detected employee review"),
            "import:%s employee:%s" % (batch_id, payload.employee_key),
            {"decision": candidate["decision"]},
            {"decision": payload.decision, "registration": registration_json},
        )
        con.commit()
    except HTTPException:
        con.rollback()
        raise
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_attendance_import(batch_id, user)


@app.put("/api/attendance/imports/{batch_id}/rows/{row_id}")
def review_import_row(
    batch_id: str, row_id: int, payload: AttendanceRowReview, user=Depends(require_admin)
):
    if payload.decision not in {"import", "replace", "ignore"}:
        raise HTTPException(422, "Decision must be import, replace, or ignore.")
    _parse_clock(payload.time_in)
    _parse_clock(payload.time_out)
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        batch = con.execute(
            "SELECT * FROM biometric_imports WHERE batch_id=?", (batch_id,)
        ).fetchone()
        if not batch:
            raise HTTPException(404, "Import batch not found")
        if batch["status"] != "Review":
            raise HTTPException(409, "This import is no longer editable.")
        record = con.execute(
            """SELECT * FROM attendance_import_rows WHERE id=? AND import_id=?""",
            (row_id, batch["id"]),
        ).fetchone()
        if not record:
            raise HTTPException(404, "Attendance review row not found")
        old_value = dict(record)
        changed_times = (record["time_in"] or "") != (payload.time_in or "") or (
            record["time_out"] or ""
        ) != (payload.time_out or "")
        if (changed_times or payload.decision in {"replace", "ignore"}) and not (
            payload.reason and payload.reason.strip()
        ):
            raise HTTPException(422, "Enter a reason for a correction or review decision.")
        policy = _policy(con, batch["company_id"])
        status, flags = _attendance_status(payload.time_in, payload.time_out, policy)
        if payload.decision == "replace" and not record["existing_attendance_id"]:
            raise HTTPException(422, "Only an existing attendance record can be replaced.")
        if payload.decision == "import" and record["existing_attendance_id"]:
            raise HTTPException(422, "Choose replace or ignore for an existing attendance record.")
        hours = _hours_between(
            payload.time_in, payload.time_out,
            policy.get("break_minutes") or 0 if policy else 0,
        )
        minutes_late, minutes_undertime, overtime_minutes = _attendance_metrics(
            payload.time_in, payload.time_out, policy
        )
        status = _status_with_metrics(
            status, minutes_late, minutes_undertime, overtime_minutes
        )
        con.execute(
            """UPDATE attendance_import_rows SET time_in=?,time_out=?,hours_worked=?,status=?,
               minutes_late=?,minutes_undertime=?,overtime_minutes=?,overtime_approved=?,
               review_flags=?,row_decision=?,correction_reason=? WHERE id=?""",
            (payload.time_in, payload.time_out, hours, status,
             minutes_late, minutes_undertime, overtime_minutes,
             int(payload.overtime_approved), json.dumps(flags),
             payload.decision, payload.reason.strip() if payload.reason else None, row_id),
        )
        _write_audit(
            con, user["id"], batch["company_id"], "Corrected biometric attendance entry",
            "import:%s row:%s" % (batch_id, row_id), old_value,
            {"time_in": payload.time_in, "time_out": payload.time_out,
             "decision": payload.decision, "reason": payload.reason},
        )
        con.commit()
    except HTTPException:
        con.rollback()
        raise
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_attendance_import(batch_id, user)


@app.post("/api/attendance/imports/{batch_id}/approve")
def approve_attendance_import(batch_id: str, user=Depends(require_admin)):
    con = db()
    imported_count = duplicate_count = rejected_count = 0
    payroll_periods_updated = []
    try:
        con.execute("BEGIN IMMEDIATE")
        batch = con.execute(
            "SELECT * FROM biometric_imports WHERE batch_id=?", (batch_id,)
        ).fetchone()
        if not batch:
            raise HTTPException(404, "Import batch not found")
        if batch["status"] != "Review":
            raise HTTPException(409, "This import has already been processed.")
        candidates = rows(
            con, "SELECT * FROM attendance_import_employees WHERE import_id=?",
            (batch["id"],),
        )
        for candidate in candidates:
            if candidate["classification"] == "company_mismatch":
                raise HTTPException(
                    409, "Employee %s exists under a different company; resolve the company assignment first."
                    % candidate["employee_name"],
                )
            if candidate["classification"] == "new":
                if candidate["decision"] == "pending":
                    raise HTTPException(
                        409, "Choose Register or Ignore for every newly detected employee before approval."
                    )
                if candidate["decision"] == "register":
                    registration = json.loads(candidate["registration_json"] or "{}")
                    registration["employee_no"] = _validate_import_employee_no(
                        con, registration.get("employee_no", ""), batch["id"],
                        candidate["employee_key"], candidate["employee_name"],
                    )
                    registration_company_id = registration.get("company_id", batch["company_id"])
                    if not con.execute(
                        "SELECT id FROM companies WHERE id=?", (registration_company_id,)
                    ).fetchone():
                        raise HTTPException(409, "A new employee's selected company is no longer available.")
                    branch = con.execute(
                        "SELECT id FROM branches WHERE id=? AND company_id=?",
                        (registration.get("branch_id"), registration_company_id),
                    ).fetchone()
                    department = con.execute(
                        "SELECT id FROM departments WHERE id=? AND company_id=?",
                        (registration.get("department_id"), registration_company_id),
                    ).fetchone()
                    if not branch or not department:
                        raise HTTPException(409, "A new employee's branch or department is no longer valid.")
                    cur = con.execute(
                        """INSERT INTO employees
                           (employee_no,company_id,branch_id,department_id,first_name,last_name,email,
                            position,employment_type,monthly_salary,pay_frequency,status,biometric_id,
                            attendance_tracked)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (registration["employee_no"], registration_company_id,
                         registration["branch_id"], registration["department_id"],
                         registration["first_name"], registration["last_name"],
                         registration["email"], registration["position"],
                         registration["employment_type"], registration["monthly_salary"],
                         registration.get("pay_frequency", "Semi-monthly"),
                         "Active", candidate["biometric_id"],
                         int(registration.get("attendance_tracked", True))),
                    )
                    con.execute(
                        """UPDATE attendance_import_employees SET employee_id=?,classification='existing'
                           WHERE import_id=? AND employee_key=?""",
                        (cur.lastrowid, batch["id"], candidate["employee_key"]),
                    )
                else:
                    rejected_count += 1

        staged = rows(
            con,
            """SELECT r.*,e.employee_id,e.biometric_id,e.decision employee_decision,
                      m.attendance_tracked employee_attendance_tracked
               FROM attendance_import_rows r JOIN attendance_import_employees e
                 ON e.import_id=r.import_id AND e.employee_key=r.employee_key
               LEFT JOIN employees m ON m.id=e.employee_id
               WHERE r.import_id=?""",
            (batch["id"],),
        )
        for item in staged:
            if item["employee_attendance_tracked"] == 0:
                rejected_count += 1
                continue
            if item["employee_decision"] == "reject":
                continue
            if not item["employee_id"]:
                raise HTTPException(409, "Attendance row has no registered or matched employee.")
            if item["row_decision"] == "review":
                raise HTTPException(
                    409, "Resolve changed attendance rows by choosing Replace or Ignore before approval."
                )
            if item["row_decision"] == "duplicate":
                duplicate_count += 1
                continue
            existing = item["existing_attendance_id"]
            if existing and item["row_decision"] == "replace":
                previous = con.execute(
                    "SELECT * FROM attendance WHERE id=?", (existing,)
                ).fetchone()
                if not previous:
                    raise HTTPException(409, "The attendance record selected for replacement no longer exists.")
                con.execute(
                    """UPDATE attendance SET time_in=?,time_out=?,hours_worked=?,status=?,import_id=?,
                         biometric_id=?,minutes_late=?,minutes_undertime=?,overtime_minutes=?,
                         overtime_approved=?,review_notes=? WHERE id=?""",
                    (item["time_in"], item["time_out"], item["hours_worked"], item["status"],
                     batch["id"], item["biometric_id"], item["minutes_late"],
                     item["minutes_undertime"], item["overtime_minutes"],
                     item["overtime_approved"], item["correction_reason"], existing),
                )
                _write_audit(
                    con, user["id"], batch["company_id"], "Replaced imported attendance record",
                    "attendance:%s" % existing, dict(previous),
                    {"time_in": item["time_in"], "time_out": item["time_out"],
                     "reason": item["correction_reason"]},
                )
                imported_count += 1
                continue
            if existing:
                duplicate_count += 1
                continue
            con.execute(
                """INSERT INTO attendance
                   (employee_id,work_date,time_in,time_out,hours_worked,status,import_id,
                    biometric_id,minutes_late,minutes_undertime,overtime_minutes,
                    overtime_approved,review_notes)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (item["employee_id"], item["work_date"], item["time_in"], item["time_out"],
                 item["hours_worked"], item["status"], batch["id"], item["biometric_id"],
                 item["minutes_late"], item["minutes_undertime"], item["overtime_minutes"],
                 item["overtime_approved"],
                 item["correction_reason"]),
            )
            imported_count += 1
        review_count = con.execute(
            """SELECT COUNT(*) FROM attendance_import_rows
               WHERE import_id=? AND status IN ('Incomplete','For Review')""",
            (batch["id"],),
        ).fetchone()[0]
        con.execute(
            """UPDATE biometric_imports SET status='Approved',imported_count=?,
                 duplicate_count=?,rejected_count=?,review_count=?,approved_at=CURRENT_TIMESTAMP,
                 approved_by=? WHERE id=?""",
            (imported_count, duplicate_count, rejected_count, review_count, user["id"], batch["id"]),
        )
        affected_periods = rows(
            con,
            """SELECT DISTINCT p.* FROM payroll_periods p
               JOIN employees e ON e.company_id=p.company_id
               JOIN attendance a ON a.employee_id=e.id
               WHERE p.status='Prepared' AND a.import_id=?
                 AND a.work_date BETWEEN p.start_date AND p.end_date
               ORDER BY p.id""",
            (batch["id"],),
        )
        for period in affected_periods:
            _process_payroll_period(
                con, period, user["id"],
                "Automatically refreshed payroll after attendance approval",
            )
            payroll_periods_updated.append(period["id"])
        _write_audit(
            con, user["id"], batch["company_id"], "Approved biometric attendance import",
            "import:%s" % batch_id, {"status": batch["status"]},
            {"status": "Approved", "imported": imported_count,
             "duplicates": duplicate_count, "rejected": rejected_count,
             "payroll_periods_updated": payroll_periods_updated},
        )
        con.commit()
    except HTTPException:
        con.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        con.rollback()
        raise HTTPException(409, "Could not register or import these records: %s" % exc) from exc
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    result = get_attendance_import(batch_id, user)
    result["payroll_periods_updated"] = payroll_periods_updated
    return result


@app.get("/api/payroll/periods")
def payroll_periods(company_id: Optional[int] = None, user=Depends(require_admin)):
    con=db(); sql="SELECT * FROM payroll_periods"; params=()
    if company_id: sql += " WHERE company_id=?"; params=(company_id,)
    result=rows(con,sql,params); con.close(); return result


class PayrollRequest(BaseModel):
    company_id: int
    period_id: Optional[int] = None
    name: str
    start_date: str
    end_date: str
    frequency: Literal["Weekly", "Semi-monthly"] = "Semi-monthly"


@app.post("/api/payroll/periods")
def create_payroll_period(payload: PayrollRequest, user=Depends(require_admin)):
    try:
        start = date.fromisoformat(payload.start_date)
        end = date.fromisoformat(payload.end_date)
    except ValueError as exc:
        raise HTTPException(422, "Enter valid payroll period dates.") from exc
    if end < start:
        raise HTTPException(422, "Payroll period end date must be on or after its start date.")
    con=db()
    cur=con.execute("""INSERT INTO payroll_periods(company_id,name,start_date,end_date,frequency,status)
      VALUES(?,?,?,?,?,?)""",(payload.company_id,payload.name,payload.start_date,payload.end_date,payload.frequency,"Draft"))
    con.commit(); con.close(); return {"id":cur.lastrowid}


def _process_payroll_period(con, period, user_id, audit_action="Processed payroll"):
    period_id = period["id"]
    frequency = period["frequency"] or "Semi-monthly"
    employees = rows(
        con, """SELECT * FROM employees
                WHERE company_id=? AND status='Active' AND pay_frequency=?""",
        (period["company_id"], frequency),
    )
    if not employees:
        raise HTTPException(
            409,
            "There are no active employees assigned to the %s pay schedule."
            % ("every-15-days" if frequency == "Semi-monthly" else frequency.lower()),
        )
    con.execute("DELETE FROM payroll_runs WHERE period_id=?", (period_id,))
    policy = _policy(con, period["company_id"])
    can_pay_overtime = bool(
        policy
        and policy.get("standard_daily_hours")
        and policy.get("monthly_working_days")
        and policy.get("overtime_multiplier")
    )
    for employee in employees:
        monthly = Decimal(str(employee["monthly_salary"]))
        periods_per_year = Decimal("52") if frequency == "Weekly" else Decimal("24")
        basic = (
            monthly * Decimal("12") / periods_per_year
            if frequency == "Weekly"
            else monthly / Decimal("2")
        ).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        sss = philhealth = pagibig = tax = Decimal("0.00")
        attendance_tracked = bool(employee["attendance_tracked"])
        attendance_records = (
            rows(
                con,
                """SELECT work_date,time_in,time_out,hours_worked,status,minutes_late,
                          minutes_undertime,overtime_minutes,overtime_approved
                   FROM attendance WHERE employee_id=? AND work_date BETWEEN ? AND ?
                   ORDER BY work_date""",
                (employee["id"], period["start_date"], period["end_date"]),
            )
            if attendance_tracked
            else []
        )
        recorded_days = sum(1 for item in attendance_records if item["time_in"])
        late_minutes = sum(item["minutes_late"] or 0 for item in attendance_records)
        undertime_minutes = sum(
            item["minutes_undertime"] or 0 for item in attendance_records
        )
        overtime_minutes = sum(
            (item["overtime_minutes"] or 0)
            for item in attendance_records if item["overtime_approved"]
        )
        overtime_pay = Decimal("0.00")
        if can_pay_overtime and overtime_minutes:
            hourly_rate = monthly / (
                Decimal(str(policy["monthly_working_days"]))
                * Decimal(str(policy["standard_daily_hours"]))
            )
            overtime_pay = (
                hourly_rate
                * Decimal(overtime_minutes)
                / Decimal("60")
                * Decimal(str(policy["overtime_multiplier"]))
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        gross = basic + overtime_pay
        deductions = sss + philhealth + pagibig + tax
        net = gross - deductions
        con.execute(
            """INSERT INTO payroll_runs
               (period_id,company_id,employee_id,basic_pay,overtime_pay,allowances,gross_pay,
                sss,philhealth,pagibig,withholding_tax,loan_deductions,total_deductions,net_pay,
                status,attendance_days,attendance_tracked,late_minutes,undertime_minutes,overtime_minutes,
                attendance_snapshot,employee_no_snapshot,employee_name_snapshot,
                employee_first_name_snapshot,employee_last_name_snapshot,position_snapshot,
                monthly_salary_snapshot)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (period_id, period["company_id"], employee["id"], float(basic),
             float(overtime_pay), 0, float(gross), float(sss), float(philhealth),
             float(pagibig), float(tax), 0, float(deductions), float(net), "Prepared",
             recorded_days, int(attendance_tracked), late_minutes, undertime_minutes, overtime_minutes,
             json.dumps(attendance_records), employee["employee_no"],
             employee["first_name"] + " " + employee["last_name"],
             employee["first_name"], employee["last_name"], employee["position"],
             employee["monthly_salary"]),
        )
    con.execute("UPDATE payroll_periods SET status='Prepared' WHERE id=?", (period_id,))
    _write_audit(
        con, user_id, period["company_id"], audit_action,
        "period:%s" % period_id, {"status": period["status"]},
        {"employees": len(employees), "overtime_policy_configured": can_pay_overtime},
    )
    return {
        "processed": len(employees),
        "frequency": frequency,
        "overtime_policy_configured": can_pay_overtime,
        "attendance_records_included": True,
    }


@app.post("/api/payroll/process/{period_id}")
def process_payroll(period_id: int, user=Depends(require_admin)):
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        period = con.execute(
            "SELECT * FROM payroll_periods WHERE id=?", (period_id,)
        ).fetchone()
        if not period:
            raise HTTPException(404, "Payroll period not found")
        if period["status"] == "Finalized":
            raise HTTPException(409, "Finalized payroll is locked and cannot be recalculated.")
        result = _process_payroll_period(con, period, user["id"])
        con.commit()
        return result
    except HTTPException:
        con.rollback()
        raise
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


@app.get("/api/payroll/runs")
def payroll_runs(
    period_id: Optional[int] = None,
    company_id: Optional[int] = None,
    user=Depends(require_admin),
):
    con=db(); where=[]; params=[]
    if period_id: where.append("r.period_id=?"); params.append(period_id)
    if company_id: where.append("r.company_id=?"); params.append(company_id)
    sql="""SELECT r.*, COALESCE(r.employee_no_snapshot,e.employee_no) employee_no,
      COALESCE(r.employee_first_name_snapshot,e.first_name) first_name,
      COALESCE(r.employee_last_name_snapshot,e.last_name) last_name,
      p.name period_name,c.name company_name
      FROM payroll_runs r JOIN employees e ON e.id=r.employee_id JOIN payroll_periods p ON p.id=r.period_id
      JOIN companies c ON c.id=r.company_id"""
    if where: sql += " WHERE "+" AND ".join(where)
    try:
        result = rows(con, sql, params)
        for item in result:
            item["attendance_records"] = json.loads(item.get("attendance_snapshot") or "[]")
            item["attendance_tracked"] = bool(item["attendance_tracked"])
    finally:
        con.close()
    return result


@app.post("/api/payroll/finalize/{period_id}")
def finalize_payroll(period_id: int, user=Depends(require_admin)):
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        period = con.execute(
            "SELECT * FROM payroll_periods WHERE id=?", (period_id,)
        ).fetchone()
        if not period:
            raise HTTPException(404, "Payroll period not found")
        if period["status"] == "Finalized":
            raise HTTPException(409, "Payroll period is already finalized.")
        if period["status"] != "Prepared":
            raise HTTPException(409, "Process and review payroll before finalizing.")
        run_count = con.execute(
            "SELECT COUNT(*) FROM payroll_runs WHERE period_id=?", (period_id,)
        ).fetchone()[0]
        if run_count == 0:
            raise HTTPException(409, "There are no payroll runs to finalize.")
        con.execute("UPDATE payroll_runs SET status='Finalized' WHERE period_id=?", (period_id,))
        con.execute("UPDATE payroll_periods SET status='Finalized' WHERE id=?", (period_id,))
        _write_audit(
            con, user["id"], period["company_id"], "Finalized payroll",
            "period:%s" % period_id, {"status": period["status"]},
            {"status": "Finalized", "runs": run_count},
        )
        con.commit()
        return {"status": "Finalized", "runs": run_count}
    except HTTPException:
        con.rollback()
        raise
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
