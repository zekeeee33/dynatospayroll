import csv
import io
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Optional

import openpyxl
import xlrd


FIELD_ALIASES = {
    "employee_id": (
        "employeeid", "employee no", "employee number", "empid", "empno",
        "biometricid", "userid", "user id", "pin", "badgeid", "cardno",
    ),
    "employee_name": ("employeename", "employee name", "name", "staffname"),
    "date": ("date", "workdate", "attendance date", "attdate"),
    "time_in": ("timein", "time in", "checkin", "check in", "clockin", "in time"),
    "time_out": ("timeout", "time out", "checkout", "check out", "clockout", "out time"),
    "timestamp": ("datetime", "date time", "punchdatetime", "att time", "record time", "time"),
    "direction": ("direction", "punchtype", "inout", "event", "status"),
}
TIME_PATTERN = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?")
DATE_RANGE_PATTERN = re.compile(
    r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})\s*(?:~|to|through|-)\s*"
    r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})",
    re.IGNORECASE,
)


def _normalise_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _excel_value(value: Any, datemode: Optional[int] = None) -> Any:
    if isinstance(value, (datetime, date, time)) or value is None:
        return value
    if datemode is not None and isinstance(value, (int, float)):
        try:
            return xlrd.xldate.xldate_as_datetime(value, datemode)
        except (ValueError, OverflowError):
            return value
    return value


def _as_date(value: Any, datemode: Optional[int] = None) -> Optional[date]:
    value = _excel_value(value, datemode)
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y",
                "%m-%d-%Y", "%d-%m-%Y", "%Y.%m.%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def _as_datetime(value: Any, datemode: Optional[int] = None) -> Optional[datetime]:
    value = _excel_value(value, datemode)
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    for fmt in (
        "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
        "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
        "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M",
        "%m-%d-%Y %H:%M:%S", "%m-%d-%Y %H:%M",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    return None


def _time_strings(value: Any, datemode: Optional[int] = None) -> list[str]:
    value = _excel_value(value, datemode)
    if isinstance(value, datetime):
        return [value.strftime("%H:%M:%S")]
    if isinstance(value, time):
        return [value.strftime("%H:%M:%S")]
    if isinstance(value, timedelta):
        seconds = int(value.total_seconds()) % 86400
        return [(datetime.min + timedelta(seconds=seconds)).strftime("%H:%M:%S")]
    text = str(value or "").strip()
    matches = TIME_PATTERN.findall(text)
    return [
        "%02d:%02d:%02d" % (int(hour), int(minute), int(second or 0))
        for hour, minute, second in matches
    ]


def _employee_key(employee_id: Any, employee_name: str) -> str:
    raw_id = str(employee_id or "").strip()
    if isinstance(employee_id, float) and employee_id.is_integer():
        raw_id = str(int(employee_id))
    if raw_id:
        return raw_id.casefold()
    return "name:" + re.sub(r"\s+", " ", employee_name.strip()).casefold()


def _merge_punch(
    result: dict[str, Any],
    employee_id: Any,
    employee_name: str,
    work_date: date,
    punches: list[str],
    time_in: Optional[str] = None,
    time_out: Optional[str] = None,
    source_row: Optional[int] = None,
) -> None:
    if not punches and not time_in and not time_out:
        return
    key = _employee_key(employee_id, employee_name)
    row_key = (key, work_date.isoformat())
    row = result.get(row_key)
    if row is None:
        row = {
            "employee_key": key,
            "biometric_id": str(employee_id).strip() if employee_id is not None else "",
            "employee_name": employee_name.strip(),
            "work_date": work_date.isoformat(),
            "punches": [],
            "time_in": None,
            "time_out": None,
            "source_row": source_row,
        }
        result[row_key] = row
    if not row["employee_name"] and employee_name:
        row["employee_name"] = employee_name.strip()
    row["punches"].extend(punches)
    if time_in:
        row["time_in"] = min(filter(None, (row["time_in"], time_in)), default=time_in)
    if time_out:
        row["time_out"] = max(filter(None, (row["time_out"], time_out)), default=time_out)
    if source_row is not None:
        row["source_row"] = source_row


def _finalise_rows(rows: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for row in rows.values():
        punches = sorted(set(row.pop("punches")))
        if punches:
            row["time_in"] = min(filter(None, (row["time_in"], punches[0])), default=None)
            if len(punches) > 1:
                row["time_out"] = max(
                    filter(None, (row["time_out"], punches[-1])), default=None
                )
        result.append(row)
    return sorted(result, key=lambda item: (item["work_date"], item["employee_key"]))


def _date_range_from_text(value: Any) -> tuple[Optional[date], Optional[date]]:
    match = DATE_RANGE_PATTERN.search(str(value or ""))
    if not match:
        return None, None
    return _as_date(match.group(1)), _as_date(match.group(2))


def _labelled_value(row: list[Any], label_pattern: str) -> Any:
    labels = re.compile(label_pattern, re.IGNORECASE)
    any_label = re.compile(r"^\s*(?:id|name|dept\.?|department|company)\s*:?\s*$", re.I)
    for index, value in enumerate(row):
        if not isinstance(value, str) or not labels.fullmatch(value.strip()):
            continue
        for candidate in row[index + 1:]:
            if candidate in (None, ""):
                continue
            if isinstance(candidate, str) and any_label.fullmatch(candidate.strip()):
                break
            return candidate
    return None


def _parse_standard_report(
    sheet: Any, datemode: Optional[int] = None
) -> Optional[dict[str, Any]]:
    rows = sheet["rows"]
    range_start = range_end = None
    day_columns: dict[int, date] = {}
    range_text = ""
    for row in rows[:8]:
        for value in row:
            start, end = _date_range_from_text(value)
            if start and end:
                range_start, range_end, range_text = start, end, str(value)
                break
        if range_start:
            break
    if range_start is None:
        return None

    date_header_row = None
    for row_index, row in enumerate(rows[:10]):
        current: dict[int, date] = {}
        for column, value in enumerate(row):
            text = str(value or "").strip()
            if text.isdigit():
                day = int(text)
            elif isinstance(value, (int, float)) and int(value) == value:
                day = int(value)
            else:
                continue
            try:
                candidate = range_start.replace(day=day)
            except ValueError:
                continue
            if range_start <= candidate <= range_end:
                current[column] = candidate
        if len(current) >= 2:
            day_columns = current
            date_header_row = row_index
            break
    if date_header_row is None:
        return None

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    row_index = date_header_row + 1
    while row_index < len(rows) - 1:
        employee_row = rows[row_index]
        employee_id = _labelled_value(employee_row, r"(?:employee\s*)?id\s*:?")
        if employee_id is None and len(employee_row) > 2:
            employee_id = employee_row[2]
        raw_name = _labelled_value(employee_row, r"(?:employee\s*)?name\s*:?")
        if raw_name is None:
            raw_name = employee_row[0] if employee_row else None
        employee_name = str(raw_name or "").strip()
        if _time_strings(employee_name) or _time_strings(employee_id):
            row_index += 1
            continue
        if re.fullmatch(r"(?:employee\s*)?id\s*:?", employee_name, re.IGNORECASE):
            employee_name = ""
        if not employee_name or employee_id in (None, ""):
            row_index += 1
            continue
        if not re.fullmatch(r"[A-Za-z0-9._-]+", str(employee_id).strip()):
            row_index += 1
            continue
        if isinstance(employee_id, float) and employee_id.is_integer():
            employee_id = str(int(employee_id))
        else:
            employee_id = str(employee_id).strip()
        if not employee_id:
            row_index += 1
            continue
        punch_row = rows[row_index + 1]
        for column, work_date in day_columns.items():
            punches = _time_strings(
                punch_row[column] if column < len(punch_row) else None,
                datemode,
            )
            _merge_punch(
                grouped, employee_id, employee_name, work_date, punches,
                source_row=row_index + 2,
            )
        row_index += 2

    if not grouped:
        raise ValueError("The Attendance Record Report sheet contains no dated biometric punches.")
    return {
        "rows": _finalise_rows(grouped),
        "headers": ["Biometric ID", "Employee name", "Work date", "Daily punches"],
        "mapping": {
            "employee_id": "Att.log report!C",
            "employee_name": "Att.log report!K (Name:)",
            "date": "Att.log report row 4",
            "punches": "Att.log report next row, date column",
        },
        "date_start": range_start.isoformat(),
        "date_end": range_end.isoformat(),
        "sheet_name": sheet["name"],
        "range_source": range_text,
    }


def _detect_mapping(header: list[Any]) -> dict[str, int]:
    names = [_normalise_header(value) for value in header]
    mapping: dict[str, int] = {}
    for field, aliases in FIELD_ALIASES.items():
        normalized_aliases = {_normalise_header(alias) for alias in aliases}
        for index, name in enumerate(names):
            if name in normalized_aliases:
                mapping[field] = index
                break
    return mapping


def _selected_mapping(
    header: list[Any], detected: dict[str, int], supplied: Optional[dict[str, Any]]
) -> dict[str, int]:
    if not supplied:
        return detected
    mapped = dict(detected)
    for field, column in supplied.items():
        if field not in FIELD_ALIASES:
            continue
        if isinstance(column, int):
            index = column
        else:
            name = _normalise_header(column)
            index = next(
                (i for i, value in enumerate(header)
                 if _normalise_header(value) == name),
                -1,
            )
        if index < 0 or index >= len(header):
            raise ValueError("Column mapping for %s does not match the uploaded file." % field)
        mapped[field] = index
    return mapped


def _parse_tabular(
    rows: list[list[Any]],
    sheet_name: str,
    datemode: Optional[int],
    supplied_mapping: Optional[dict[str, Any]],
) -> dict[str, Any]:
    header_index = None
    detected: dict[str, int] = {}
    requested_header = supplied_mapping.get("_header_row") if supplied_mapping else None
    if isinstance(requested_header, int) and 0 <= requested_header < len(rows):
        header_index = requested_header
        detected = _detect_mapping(rows[header_index])
    for index, row in enumerate(rows[:40]):
        if header_index is not None:
            break
        candidate = _detect_mapping(row)
        has_person = "employee_id" in candidate or "employee_name" in candidate
        has_date = "date" in candidate or "timestamp" in candidate
        has_clock = any(key in candidate for key in ("time_in", "time_out", "timestamp"))
        if has_person and has_date and has_clock:
            header_index, detected = index, candidate
            break
    if header_index is None:
        raise ValueError(
            "Could not identify employee, date, and time columns. "
            "This workbook does not match the supported attendance table layout."
        )
    header = rows[header_index]
    mapping = _selected_mapping(header, detected, supplied_mapping)
    if "employee_id" not in mapping and "employee_name" not in mapping:
        raise ValueError("Map at least one employee ID or employee name column.")
    if "timestamp" not in mapping and "date" not in mapping:
        raise ValueError("Map a date or timestamp column.")
    if not any(key in mapping for key in ("time_in", "time_out", "timestamp")):
        raise ValueError("Map a time-in, time-out, or timestamp column.")

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    dates: list[date] = []
    for row_index, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        def value(field: str) -> Any:
            column = mapping.get(field)
            return row[column] if column is not None and column < len(row) else None

        employee_id = value("employee_id")
        employee_name = str(value("employee_name") or "").strip()
        if employee_id in (None, "") and not employee_name:
            continue
        work_date: Optional[date]
        timestamp = value("timestamp")
        if timestamp not in (None, ""):
            timestamp_value = _excel_value(timestamp, datemode)
            parsed_timestamp = _as_datetime(timestamp_value, datemode)
            if parsed_timestamp:
                work_date = parsed_timestamp.date()
                timestamp_times = [parsed_timestamp.strftime("%H:%M:%S")]
            else:
                work_date = _as_date(value("date"), datemode)
                timestamp_times = _time_strings(timestamp_value, datemode)
        else:
            work_date = _as_date(value("date"), datemode)
            timestamp_times = []
        if work_date is None:
            continue

        explicit_in = _time_strings(value("time_in"), datemode)
        explicit_out = _time_strings(value("time_out"), datemode)
        direction = str(value("direction") or "").strip().lower()
        in_time = explicit_in[0] if explicit_in else None
        out_time = explicit_out[-1] if explicit_out else None
        undirected_punches = []
        if timestamp_times and direction:
            if direction in ("in", "checkin", "clockin", "entry"):
                in_time = min(filter(None, (in_time, timestamp_times[0])), default=None)
            elif direction in ("out", "checkout", "clockout", "exit"):
                out_time = max(filter(None, (out_time, timestamp_times[0])), default=None)
            else:
                undirected_punches = timestamp_times
        elif timestamp_times:
            undirected_punches = timestamp_times
        _merge_punch(
            grouped, employee_id, employee_name, work_date, undirected_punches,
            time_in=in_time, time_out=out_time, source_row=row_index,
        )
        dates.append(work_date)
    if not grouped:
        raise ValueError("No valid attendance rows were found in the uploaded file.")
    return {
        "rows": _finalise_rows(grouped),
        "headers": [str(value or "") for value in header],
        "mapping": {field: str(header[index]) for field, index in mapping.items()},
        "date_start": min(dates).isoformat(),
        "date_end": max(dates).isoformat(),
        "sheet_name": sheet_name,
        "range_source": "record dates",
    }


def parse_biometric_file(
    filename: str,
    content: bytes,
    mapping: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1252")
        rows = list(csv.reader(io.StringIO(text)))
        return _parse_tabular(rows, "CSV", None, mapping)
    if suffix == ".xlsx":
        try:
            workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:
            raise ValueError("The uploaded XLSX file could not be opened.") from exc
        try:
            sheets = [
                {"name": sheet.title, "rows": [list(row) for row in sheet.iter_rows(values_only=True)]}
                for sheet in workbook.worksheets
            ]
        finally:
            workbook.close()
        for sheet in sheets:
            if "att.log report" in sheet["name"].lower():
                special = _parse_standard_report(sheet)
                if special:
                    return special
        failures = []
        for sheet in sheets:
            try:
                return _parse_tabular(sheet["rows"], sheet["name"], None, mapping)
            except ValueError as exc:
                failures.append(str(exc))
        raise ValueError(failures[0] if failures else "No readable attendance worksheet was found.")
    if suffix == ".xls":
        try:
            workbook = xlrd.open_workbook(file_contents=content, on_demand=True)
        except Exception as exc:
            raise ValueError("The uploaded XLS file could not be opened.") from exc
        try:
            sheets = [
                {
                    "name": sheet.name,
                    "rows": [
                        [sheet.cell_value(row, column) for column in range(sheet.ncols)]
                        for row in range(sheet.nrows)
                    ],
                    "datemode": workbook.datemode,
                }
                for sheet in workbook.sheets()
            ]
        finally:
            workbook.release_resources()
        for sheet in sheets:
            if "att.log report" in sheet["name"].lower():
                special = _parse_standard_report(sheet, sheet["datemode"])
                if special:
                    return special
        failures = []
        for sheet in sheets:
            try:
                return _parse_tabular(
                    sheet["rows"], sheet["name"], sheet["datemode"], mapping
                )
            except ValueError as exc:
                failures.append(str(exc))
        raise ValueError(failures[0] if failures else "No readable attendance worksheet was found.")
    raise ValueError("Unsupported file type. Upload an .xls, .xlsx, or .csv file.")


def inspect_biometric_columns(filename: str, content: bytes) -> dict[str, Any]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1252")
        sheets = [{"name": "CSV", "rows": list(csv.reader(io.StringIO(text)))}]
    elif suffix == ".xlsx":
        try:
            workbook = openpyxl.load_workbook(
                io.BytesIO(content), read_only=True, data_only=True
            )
        except Exception as exc:
            raise ValueError("The uploaded XLSX file could not be opened.") from exc
        try:
            sheets = [
                {"name": sheet.title, "rows": [list(row) for row in sheet.iter_rows(values_only=True)]}
                for sheet in workbook.worksheets
            ]
        finally:
            workbook.close()
    elif suffix == ".xls":
        try:
            workbook = xlrd.open_workbook(file_contents=content, on_demand=True)
        except Exception as exc:
            raise ValueError("The uploaded XLS file could not be opened.") from exc
        try:
            sheets = [
                {
                    "name": sheet.name,
                    "rows": [
                        [sheet.cell_value(row, column) for column in range(sheet.ncols)]
                        for row in range(sheet.nrows)
                    ],
                    "datemode": workbook.datemode,
                }
                for sheet in workbook.sheets()
            ]
        finally:
            workbook.release_resources()
    else:
        raise ValueError("Unsupported file type. Upload an .xls, .xlsx, or .csv file.")

    for sheet in sheets:
        if "att.log report" in sheet["name"].lower():
            special = _parse_standard_report(sheet, sheet.get("datemode"))
            if special:
                return {
                    "sheet_name": special["sheet_name"],
                    "headers": special["headers"],
                    "header_row": None,
                    "mapping": special["mapping"],
                    "special_layout": True,
                }

    best = None
    for sheet in sheets:
        for row_index, row in enumerate(sheet["rows"][:40]):
            nonempty = [str(value or "").strip() for value in row if str(value or "").strip()]
            if len(nonempty) < 2:
                continue
            detected = _detect_mapping(row)
            score = len(detected) * 10 + min(len(nonempty), 9)
            if best is None or score > best[0]:
                best = (score, sheet, row_index, row, detected)
    if best is None:
        raise ValueError("No column headings were found in the uploaded file.")
    _, sheet, row_index, header, detected = best
    return {
        "sheet_name": sheet["name"],
        "headers": [str(value or "") for value in header],
        "header_row": row_index,
        "mapping": {field: str(header[index]) for field, index in detected.items()},
        "special_layout": False,
    }
