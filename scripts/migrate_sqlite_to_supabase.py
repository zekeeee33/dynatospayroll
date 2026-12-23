import argparse
import json
import mimetypes
import os
import sqlite3
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
UPLOAD_DIR = ROOT / "backend" / "attendance_uploads"
MIGRATION_ORDER = (
    "companies",
    "branches",
    "departments",
    "employees",
    "attendance_policies",
    "biometric_imports",
    "attendance",
    "payroll_periods",
    "payroll_runs",
    "loans",
    "leaves",
    "attendance_import_employees",
    "attendance_import_rows",
    "audit_logs",
)
JSON_COLUMNS = {
    ("attendance_policies", "workdays_json"): ("workdays", []),
    ("biometric_imports", "column_mapping_json"): ("column_mapping", {}),
    ("payroll_runs", "attendance_snapshot"): ("attendance_snapshot", []),
    ("attendance_import_employees", "registration_json"): ("registration", None),
    ("attendance_import_rows", "review_flags"): ("review_flags", []),
    ("audit_logs", "old_value"): ("old_value", None),
    ("audit_logs", "new_value"): ("new_value", None),
}
USER_ID_COLUMNS = {
    ("attendance_policies", "updated_by"),
    ("biometric_imports", "uploaded_by"),
    ("biometric_imports", "approved_by"),
    ("audit_logs", "user_id"),
}
BOOLEAN_COLUMNS = {
    "employees": ("attendance_tracked",),
    "payroll_runs": ("attendance_tracked",),
}
CONFLICT_COLUMNS = {
    "attendance_policies": "company_id",
    "attendance_import_employees": "import_id,employee_key",
}


def _read_table(connection, table):
    return [
        dict(row)
        for row in connection.execute('SELECT * FROM "%s"' % table).fetchall()
    ]


def _load_local_env():
    inherited_keys = set(os.environ)
    for env_file in (ROOT / ".env", ROOT / ".env.local"):
        if not env_file.is_file():
            continue
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key and key not in inherited_keys:
                os.environ[key] = value.strip().strip("\"'")


def _read_json(value, default, table, column):
    if value is None or value == "":
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid JSON in %s.%s." % (table, column)) from exc


def _upload_details(imports):
    upload_root = UPLOAD_DIR.resolve()
    details = []
    for batch in imports:
        stored_path = batch.get("stored_path")
        if not stored_path:
            raise ValueError("An attendance import has no stored source-file path.")
        source = Path(stored_path).resolve()
        if source.parent != upload_root:
            raise ValueError("An attendance source file is outside the configured upload folder.")
        if not source.is_file():
            raise ValueError("An attendance source file is missing from the upload folder.")
        filename = Path(batch["original_filename"]).name
        object_path = "%s/%s" % (batch["batch_id"], filename)
        details.append((source, object_path))
    return details


def _api_headers(api_key):
    headers = {
        "apikey": api_key,
        "Accept": "application/json",
    }
    if not api_key.startswith("sb_secret_"):
        headers["Authorization"] = "Bearer " + api_key
    return headers


def _request_json(base_url, service_key, method, path, body=None, extra_headers=None):
    headers = _api_headers(service_key)
    if extra_headers:
        headers.update(extra_headers)
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, separators=(",", ":"), default=str).encode("utf-8")
    request = Request(
        base_url.rstrip("/") + path,
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urlopen(request, timeout=60) as response:
            content = response.read()
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:600]
        raise RuntimeError(
            "Supabase returned HTTP %s for %s: %s"
            % (exc.code, path.split("?", 1)[0], detail)
        ) from exc
    except URLError as exc:
        raise RuntimeError("Could not reach Supabase: %s" % exc.reason) from exc
    if not content:
        return None
    return json.loads(content.decode("utf-8"))


def _auth_users(base_url, service_key):
    result = []
    page = 1
    while True:
        data = _request_json(
            base_url, service_key, "GET",
            "/auth/v1/admin/users?page=%s&per_page=1000" % page,
        )
        current = data.get("users", []) if isinstance(data, dict) else data
        result.extend(current)
        if len(current) < 1000:
            return result
        page += 1


def _map_auth_ids(legacy_users, auth_users):
    by_email = {
        (user.get("email") or "").strip().casefold(): user["id"]
        for user in auth_users
        if user.get("email") and user.get("id")
    }
    missing = [
        user.get("email") or "(blank email)"
        for user in legacy_users
        if (user.get("email") or "").strip().casefold() not in by_email
    ]
    if missing:
        raise ValueError(
            "Create matching Supabase Auth accounts for every current payroll user "
            "before migrating. Missing local email(s): %s. Existing password "
            "hashes cannot be reused." % ", ".join(missing)
        )
    return {
        user["id"]: by_email[user["email"].strip().casefold()]
        for user in legacy_users
    }


def _upload_file(base_url, service_key, object_path, source):
    content_type = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
    request = Request(
        base_url.rstrip("/") + "/storage/v1/object/biometric-imports/"
        + quote(object_path, safe="/"),
        data=source.read_bytes(),
        headers=dict(
            _api_headers(service_key),
            **{"Content-Type": content_type, "x-upsert": "true"},
        ),
        method="POST",
    )
    try:
        with urlopen(request, timeout=120) as response:
            response.read()
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:600]
        raise RuntimeError(
            "Could not upload an attendance source file (HTTP %s): %s"
            % (exc.code, detail)
        ) from exc
    except URLError as exc:
        raise RuntimeError("Could not upload an attendance source file: %s" % exc.reason) from exc


def _transform_rows(table, source_rows, user_ids, upload_paths):
    result = []
    for source in source_rows:
        row = dict(source)
        if table == "biometric_imports":
            row["storage_path"] = upload_paths.get(row["id"])
            row.pop("stored_path", None)
        for (json_table, old_column), (new_column, default) in JSON_COLUMNS.items():
            if json_table == table:
                row[new_column] = _read_json(
                    row.pop(old_column, None), default, table, old_column
                )
        for user_table, column in USER_ID_COLUMNS:
            if user_table == table and row.get(column) is not None:
                try:
                    row[column] = user_ids[row[column]]
                except KeyError as exc:
                    raise ValueError(
                        "A legacy user reference in %s.%s has no migrated profile."
                        % (table, column)
                    ) from exc
        for column in BOOLEAN_COLUMNS.get(table, ()):
            if column in row and row[column] is not None:
                row[column] = bool(row[column])
        result.append(row)
    return result


def _upsert_rows(base_url, service_key, table, data):
    conflict = CONFLICT_COLUMNS.get(table, "id")
    path = "/rest/v1/%s?on_conflict=%s" % (table, quote(conflict, safe=","))
    for offset in range(0, len(data), 200):
        _request_json(
            base_url, service_key, "POST", path, data[offset:offset + 200],
            {"Prefer": "resolution=merge-duplicates,return=minimal"},
        )


def _migrate(connection, base_url, service_key):
    legacy_users = _read_table(connection, "users")
    remote_users = _auth_users(base_url, service_key)
    user_ids = _map_auth_ids(legacy_users, remote_users)
    profiles = [
        {
            "id": user_ids[user["id"]],
            "legacy_user_id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"],
            "company_id": user["company_id"],
        }
        for user in legacy_users
    ]
    import_rows = _read_table(connection, "biometric_imports")
    file_details = _upload_details(import_rows)
    upload_paths = {}
    for batch, (source, object_path) in zip(import_rows, file_details):
        _upload_file(base_url, service_key, object_path, source)
        upload_paths[batch["id"]] = object_path

    _upsert_rows(base_url, service_key, "companies", _read_table(connection, "companies"))
    _upsert_rows(base_url, service_key, "user_profiles", profiles)
    for table in MIGRATION_ORDER[1:]:
        _upsert_rows(
            base_url, service_key, table,
            _transform_rows(table, _read_table(connection, table), user_ids, upload_paths),
        )
    _request_json(
        base_url, service_key, "POST",
        "/rest/v1/rpc/reset_legacy_id_sequences", {},
    )


def main():
    parser = argparse.ArgumentParser(
        description="Migrate the local SQLite payroll data and attendance files to Supabase."
    )
    parser.add_argument(
        "--sqlite", type=Path, default=ROOT / "payroll.db",
        help="Path to the local payroll.db file.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Check table counts and source-file availability without contacting Supabase.",
    )
    args = parser.parse_args()
    if not args.sqlite.is_file():
        raise FileNotFoundError("SQLite database not found: %s" % args.sqlite)

    connection = sqlite3.connect(str(args.sqlite))
    connection.row_factory = sqlite3.Row
    try:
        counts = {
            table: connection.execute('SELECT COUNT(*) FROM "%s"' % table).fetchone()[0]
            for table in ("companies", "users", *MIGRATION_ORDER[1:])
        }
        imports = _read_table(connection, "biometric_imports")
        file_details = _upload_details(imports)
        print("SQLite migration preflight:")
        for table, count in counts.items():
            print("  %-30s %s" % (table, count))
        print("  %-30s %s source files available" % ("attendance uploads", len(file_details)))
        if args.dry_run:
            print("Dry run complete; no Supabase data was changed.")
            return

        _load_local_env()
        base_url = os.environ.get("SUPABASE_URL", "").strip()
        service_key = (
            os.environ.get("SUPABASE_SECRET_KEY")
            or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
            or ""
        ).strip()
        if not base_url or not service_key:
            raise ValueError(
                "Set SUPABASE_URL and SUPABASE_SECRET_KEY (or the legacy "
                "SUPABASE_SERVICE_ROLE_KEY) in the local environment."
            )
        _migrate(connection, base_url, service_key)
        print("Migration completed. Reset the database sequences before enabling app writes.")
    finally:
        connection.close()


if __name__ == "__main__":
    try:
        main()
    except (FileNotFoundError, RuntimeError, ValueError, sqlite3.Error) as exc:
        print("Migration failed: %s" % exc, file=sys.stderr)
        sys.exit(1)
