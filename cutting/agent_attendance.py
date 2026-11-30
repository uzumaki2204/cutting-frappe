"""Read-only attendance lookups for CuttingAgent time adjustments."""

from contextlib import contextmanager
from datetime import date, datetime, time, timedelta

import frappe

from cutting.i18n import message
from factory_management.qcbrother_reporting.model import ReportSourceError
from factory_management.qcbrother_reporting.sqlserver import SqlServer


@contextmanager
def _reader():
    settings = frappe.conf.get("cutting_chamcong")
    if not settings or not all(settings.get(key) for key in ("host", "database", "user", "password")):
        frappe.throw(message("agent.attendance_config"), frappe.ValidationError)
    try:
        with SqlServer(dict(settings)).connect() as reader:
            yield reader
    except ReportSourceError:
        frappe.throw(message("agent.attendance_unavailable"), frappe.ValidationError)


def _company_id(reader, device):
    code = frappe.db.get_value("Company", device.company, "company_code")
    normalized = str(code or "").strip().upper()
    if not normalized:
        frappe.throw(message("agent.attendance_company"), frappe.ValidationError)
    rows = list(reader.rows("SELECT Id, Code FROM Companies WHERE IsActive = 1"))
    matches = [int(row["Id"]) for row in rows if str(row["Code"] or "").strip().upper() == normalized]
    if len(matches) != 1:
        frappe.throw(message("agent.attendance_company"), frappe.ValidationError)
    return matches[0]


def departments(device):
    with _reader() as reader:
        company_id = _company_id(reader, device)
        rows = list(reader.rows(
            "SELECT Id, Code, Name FROM Departments WHERE CompanyId = ? AND IsActive = 1 ORDER BY Name",
            (company_id,),
        ))
    return [{"id": int(row["Id"]), "code": row["Code"] or "", "name": row["Name"] or ""} for row in rows]


def windows(device, department_id, dates):
    try:
        requested = sorted({date.fromisoformat(str(value)[:10]) for value in dates})
    except (TypeError, ValueError):
        frappe.throw(message("error.input"), frappe.ValidationError)
    if len(requested) > 31:
        frappe.throw(message("agent.batch_limit", limit=31), frappe.ValidationError)
    if not requested:
        return []
    with _reader() as reader:
        company_id = _company_id(reader, device)
        department = list(reader.rows(
            "SELECT Id FROM Departments WHERE Id = ? AND CompanyId = ? AND IsActive = 1",
            (department_id, company_id),
        ))
        if not department:
            frappe.throw(message("agent.attendance_department"), frappe.PermissionError)
        start = datetime.combine(requested[0], time.min)
        end = datetime.combine(requested[-1] + timedelta(days=1), time.min)
        rows = list(reader.rows(
            "SELECT CAST(OccurredAtLocal AS date) AS WorkDate, "
            "MIN(OccurredAtLocal) AS Earliest, MAX(OccurredAtLocal) AS Latest "
            "FROM AttendanceEvents WHERE CompanyId = ? AND DepartmentId = ? "
            "AND StorageLane = 1 AND OccurredAtLocal >= ? AND OccurredAtLocal < ? "
            "GROUP BY CAST(OccurredAtLocal AS date)",
            (company_id, department_id, start, end),
        ))
    requested_set = set(requested)
    return [
        {
            "date": row["WorkDate"].isoformat(),
            "earliest": row["Earliest"].time().isoformat(timespec="seconds"),
            "latest": row["Latest"].time().isoformat(timespec="seconds"),
        }
        for row in rows if row["WorkDate"] in requested_set
    ]
