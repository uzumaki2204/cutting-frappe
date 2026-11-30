"""Import the two-sheet legacy report workbook on a migrated Frappe site.

Run with ``bench --site SITE execute cutting.backfill.import_workbook --kwargs ...``.
The workbook and device manifest must already be on the Bench host.
"""

import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import frappe
from openpyxl import load_workbook

from cutting.i18n import message


SHEETS = ("CuttingMachineReports", "HangerReports")
ZERO_GUID = "00000000-0000-0000-0000-000000000000"


def _error(key, **values):
    frappe.throw(message(key, **values), frappe.ValidationError)


def _snake(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _rows(sheet):
    rows = sheet.values
    headers = next(rows, ())
    if not headers or any(not isinstance(header, str) for header in headers):
        _error("agent.backfill_columns", sheet=sheet.title)
    keys = [_snake(header) for header in headers]
    for number, cells in enumerate(rows, start=2):
        yield number, {key: _value(value) for key, value in zip(keys, cells)}


def _workbook(path):
    workbook = load_workbook(Path(path), read_only=True, data_only=True)
    if tuple(workbook.sheetnames) != SHEETS:
        _error("agent.backfill_sheets")
    return workbook


def _manifest(path):
    devices = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(devices, list):
        _error("agent.backfill_devices")
    return devices


def _link(doctype, filters, code):
    if not code:
        return None
    names = frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=2)
    if len(names) != 1:
        _error("agent.backfill_master", doctype=doctype, code=code)
    return names[0]


def _scope(entry):
    company_code = str(entry.get("CompanyCode") or "").strip()
    factory_code = str(entry.get("FactoryCode") or "").strip()
    line_code = str(entry.get("LineCode") or "").strip()
    company = _link("Company", {"company_code": company_code}, company_code)
    factory = _link("Factory", {"company": company, "factory_code": factory_code}, factory_code)
    line = _link("Production Line", {"company": company, "factory": factory,
                                      "line_code": line_code}, line_code)
    return company, factory, line


def _prepare_devices(entries, apply):
    created = 0
    for entry in entries:
        device_id = str(entry.get("Id") or "").lower()
        if not device_id:
            _error("agent.backfill_devices")
        company, factory, line = _scope(entry)
        if frappe.db.exists("Factory Device", device_id):
            device = frappe.get_doc("Factory Device", device_id)
            if (device.company, device.factory, device.line) != (company, factory, line):
                _error("agent.backfill_device_scope", device=device_id)
            continue
        created += 1
        if apply:
            frappe.get_doc({
                "doctype": "Factory Device", "name": device_id,
                "device_name": str(entry.get("DeviceName") or device_id),
                "status": entry.get("Status") or "Pending",
                "is_active": bool(entry.get("IsActive")) and not bool(entry.get("IsDeleted")),
                "company": company, "factory": factory, "line": line,
            }).insert(ignore_permissions=True)
    return created


def _identity(device, source):
    return hashlib.sha256(f"{device}:{source.lower()}".encode("utf-8")).hexdigest()


def _machine(row):
    device = str(row.get("device_activation_id") or "").lower()
    filename = str(row.get("report_file_name") or "").strip()
    source = str(row.get("source_key") or f"legacy:{filename}").strip()
    if not device or not filename or not source:
        _error("agent.backfill_row")
    identity = _identity(device, source)
    if frappe.db.exists("Cutting Machine Report", {"identity_key": identity}):
        return False
    company = frappe.db.get_value("Factory Device", device, "company")
    if not company:
        _error("agent.backfill_device_scope", device=device)
    row["source_key"] = source
    frappe.get_doc({
        "doctype": "Cutting Machine Report", "device": device, "company": company,
        "identity_key": identity, "source_key": source,
        "source_revision": str(row.get("source_revision") or ""),
        "report_file_name": filename,
        "production_date": row.get("production_date"),
        "payload_json": json.dumps(row, ensure_ascii=False, sort_keys=True),
    }).insert(ignore_permissions=True)
    return True


def _hanger(row):
    device = str(row.get("device_activation_id") or "").lower()
    legacy_id = str(row.get("id") or "").lower()
    if not device or not legacy_id or not row.get("production_date"):
        _error("agent.backfill_row")
    identity = _identity(device, "legacy-event:" + legacy_id)
    if frappe.db.exists("Hanger Report", {"identity_key": identity}):
        return False
    company, factory, line = frappe.db.get_value(
        "Factory Device", device, ["company", "factory", "line"]
    ) or (None, None, None)
    if not all((company, factory, line)):
        _error("agent.backfill_device_scope", device=device)
    frappe.get_doc({
        "doctype": "Hanger Report", "device": device,
        "company": company, "factory": factory, "line": line,
        "identity_key": identity,
        "bucket_key": str(row.get("source_event_key") or legacy_id).lower(),
        "snapshot_id": str(row.get("snapshot_token") or ZERO_GUID).lower(),
        "source_kind": "Legacy Event",
        "production_date": row["production_date"],
        "source_revision": str(row.get("source_revision") or ""),
        "payload_json": json.dumps(row, ensure_ascii=False, sort_keys=True),
    }).insert(ignore_permissions=True)
    return True


def preview_workbook(path: str, devices_path: str):
    """Validate sheet names and master/device mapping without writing data."""
    entries = _manifest(devices_path)
    device_ids = {str(entry.get("Id") or "").lower() for entry in entries}
    prospective_devices = _prepare_devices(entries, apply=False)
    workbook = _workbook(path)
    counts = {}
    for sheet_name in SHEETS:
        count = 0
        for number, row in _rows(workbook[sheet_name]):
            if str(row.get("device_activation_id") or "").lower() not in device_ids:
                _error("agent.backfill_row_location", sheet=sheet_name, row=number)
            if sheet_name == SHEETS[0]:
                valid = bool(row.get("report_file_name") and row.get("source_key"))
            else:
                valid = bool(row.get("id") and row.get("production_date")
                             and row.get("source_event_key"))
            if not valid:
                _error("agent.backfill_row_location", sheet=sheet_name, row=number)
            count += 1
        counts[sheet_name] = count
    workbook.close()
    return {"devices_to_create": prospective_devices, "reports": counts}


def import_workbook(path: str, devices_path: str, commit_every: int = 1000):
    """Import with stable identities, committing in chunks so reruns can resume."""
    if int(commit_every) < 1:
        _error("error.input")
    entries = _manifest(devices_path)
    workbook = _workbook(path)
    _prepare_devices(entries, apply=False)
    device_count = _prepare_devices(entries, apply=True)
    frappe.db.commit()
    counts = {}
    for sheet_name, ingest in ((SHEETS[0], _machine), (SHEETS[1], _hanger)):
        created = skipped = 0
        for number, row in _rows(workbook[sheet_name]):
            try:
                if ingest(row):
                    created += 1
                else:
                    skipped += 1
            except Exception:
                frappe.db.rollback()
                frappe.log_error(message("agent.backfill_row_location", sheet=sheet_name,
                                         row=number), message("agent.backfill_log_title"))
                raise
            if (created + skipped) % int(commit_every) == 0:
                frappe.db.commit()
        frappe.db.commit()
        counts[sheet_name] = {"created": created, "skipped": skipped}
    workbook.close()
    return {"devices_created": device_count, "reports": counts}


def _bulk_insert(doctype, fields, records):
    """Insert validated history directly; unique identity keys make reruns safe."""
    if not records:
        return
    columns = ("name", "creation", "modified", "owner", "modified_by", "docstatus", "idx", *fields)
    placeholders = "(" + ", ".join(["%s"] * len(columns)) + ")"
    column_sql = ", ".join(f"`{column}`" for column in columns)
    values_sql = ", ".join([placeholders] * len(records))
    parameters = [value for record in records for value in record]
    frappe.db.sql(f"INSERT IGNORE INTO `tab{doctype}` ({column_sql}) VALUES {values_sql}", parameters)


def _bulk_machine(row, scope, timestamp):
    device = str(row.get("device_activation_id") or "").lower()
    filename = str(row.get("report_file_name") or "").strip()
    source = str(row.get("source_key") or f"legacy:{filename}").strip()
    revision = str(row.get("source_revision") or "")
    if not device or not filename or not source or len(filename) > 260 or len(source) > 320 or len(revision) > 64:
        _error("agent.backfill_row")
    company = scope.get(device, (None, None, None))[0]
    if not company:
        _error("agent.backfill_device_scope", device=device)
    row["source_key"] = source
    identity = _identity(device, source)
    return (identity, timestamp, timestamp, "Administrator", "Administrator", 0, 0,
            device, company, identity, source, revision, filename,
            row.get("production_date"), json.dumps(row, ensure_ascii=False, sort_keys=True))


def _bulk_hanger(row, scope, timestamp):
    device = str(row.get("device_activation_id") or "").lower()
    legacy_id = str(row.get("id") or "").lower()
    company, factory, line = scope.get(device, (None, None, None))
    bucket_key = str(row.get("source_event_key") or legacy_id).lower()
    snapshot = str(row.get("snapshot_token") or ZERO_GUID).lower()
    revision = str(row.get("source_revision") or "")
    if (not device or not legacy_id or not row.get("production_date") or
            not all((company, factory, line)) or len(bucket_key) > 36 or
            len(snapshot) > 36 or len(revision) > 64):
        _error("agent.backfill_row")
    identity = _identity(device, "legacy-event:" + legacy_id)
    return (identity, timestamp, timestamp, "Administrator", "Administrator", 0, 0,
            device, company, factory, line, identity, bucket_key, snapshot,
            "Legacy Event", row["production_date"], revision,
            json.dumps(row, ensure_ascii=False, sort_keys=True))


def import_workbook_fast(path: str, devices_path: str, commit_every: int = 500):
    """Resume a large backfill using atomic SQL batches and unique identities."""
    batch_size = min(int(commit_every), 500)
    if batch_size < 1:
        _error("error.input")
    entries = _manifest(devices_path)
    workbook = _workbook(path)
    _prepare_devices(entries, apply=False)
    device_count = _prepare_devices(entries, apply=True)
    frappe.db.commit()
    scope = {str(entry["Id"]).lower(): frappe.db.get_value(
        "Factory Device", str(entry["Id"]).lower(), ["company", "factory", "line"]
    ) for entry in entries}
    counts = {}
    sheets = (
        (SHEETS[0], "Cutting Machine Report",
         ("device", "company", "identity_key", "source_key", "source_revision",
          "report_file_name", "production_date", "payload_json"), _bulk_machine),
        (SHEETS[1], "Hanger Report",
         ("device", "company", "factory", "line", "identity_key", "bucket_key",
          "snapshot_id", "source_kind", "production_date", "source_revision", "payload_json"),
         _bulk_hanger),
    )
    for sheet_name, doctype, fields, convert in sheets:
        before = frappe.db.count(doctype)
        processed = 0
        pending = []
        timestamp = frappe.utils.now_datetime()
        for number, row in _rows(workbook[sheet_name]):
            try:
                pending.append(convert(row, scope, timestamp))
                processed += 1
                if len(pending) == batch_size:
                    _bulk_insert(doctype, fields, pending)
                    frappe.db.commit()
                    pending.clear()
            except Exception:
                frappe.db.rollback()
                frappe.log_error(message("agent.backfill_row_location", sheet=sheet_name,
                                         row=number), message("agent.backfill_log_title"))
                raise
        if pending:
            _bulk_insert(doctype, fields, pending)
            frappe.db.commit()
        created = frappe.db.count(doctype) - before
        counts[sheet_name] = {"created": created, "skipped": processed - created}
    workbook.close()
    return {"devices_created": device_count, "reports": counts}
