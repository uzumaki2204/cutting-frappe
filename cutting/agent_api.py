"""Authenticated API used by the Windows CuttingAgent."""

import hashlib
import json
import uuid
from datetime import date

import frappe

from cutting import devices
from cutting.i18n import message


AGENT_ROLE = "Cutting Agent"
MAX_BATCH = 200


def _fail(key, error=frappe.ValidationError, **values):
    frappe.throw(message(key, **values), error)


def _require_agent():
    user = frappe.session.user
    if user == "Guest" or (
        user != "Administrator" and AGENT_ROLE not in frappe.get_roles(user)
    ):
        _fail("agent.permission", frappe.PermissionError)


def _device(id, require_line=False):
    device = devices.find(id)
    if device.status != "Approved" or not device.is_active:
        _fail("error.device_pending", frappe.PermissionError)
    if not device.company:
        _fail("error.device_company", frappe.PermissionError)
    if require_line and (not device.factory or not device.line):
        _fail("agent.device_scope", frappe.PermissionError)
    return device


def _response(data, key="agent.synced"):
    return {"success": True, "code": "ok", "message": message(key), "data": data, "errors": []}


def _device_info(device):
    return {
        "id": device.name,
        "deviceName": device.device_name,
        "status": device.status,
        "isActive": bool(device.is_active),
        "isDeleted": False,
        "companyId": device.company,
        "factoryId": device.factory,
        "lineId": device.line,
    }


def _items(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            _fail("error.input")
    if not isinstance(value, list) or len(value) > MAX_BATCH:
        _fail("agent.batch_limit", limit=MAX_BATCH)
    return value


def _boolean(value):
    if isinstance(value, bool):
        return value
    if value in (1, "1", "true", "True"):
        return True
    if value in (0, "0", "false", "False"):
        return False
    _fail("error.input")


def _guid(value):
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        return ""


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except (TypeError, ValueError):
        return ""


def _identity(device_name, source_key):
    return hashlib.sha256(f"{device_name}:{source_key.lower()}".encode("utf-8")).hexdigest()


def _counts(items):
    return {
        "created": sum(item["status"] == "created" for item in items),
        "updated": sum(item["status"] == "updated" for item in items),
        "duplicate": sum(item["status"] == "duplicate" for item in items),
        "rejected": sum(item["status"] == "rejected" for item in items),
        "items": items,
    }


def _machine_one(device, item, seen):
    if not isinstance(item, dict):
        return {"reportFileName": "", "status": "rejected", "reportId": None,
                "message": message("error.input")}
    file_name = str(item.get("report_file_name") or "").strip()
    source_key = str(item.get("source_key") or f"legacy:{file_name}").strip()
    revision = str(item.get("source_revision") or "").strip()
    result = {"reportFileName": file_name, "status": "rejected", "reportId": None}
    if not file_name or len(file_name) > 260 or not source_key or len(source_key) > 320 or len(revision) > 64:
        result["message"] = message("agent.machine_invalid")
        return result
    identity = _identity(device.name, source_key)
    if identity in seen:
        result.update(status="duplicate", message=message("agent.duplicate"))
        return result
    seen.add(identity)
    payload = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    existing_name = frappe.db.get_value("Cutting Machine Report", {"identity_key": identity}, "name")
    if existing_name:
        record = frappe.get_doc("Cutting Machine Report", existing_name)
        if record.source_revision == revision and record.payload_json == payload:
            result.update(status="duplicate", message=message("agent.duplicate"))
            return result
        record.update({
            "source_revision": revision,
            "report_file_name": file_name,
            "production_date": _day(item.get("production_date")) or None,
            "payload_json": payload,
        })
        record.save(ignore_permissions=True)
        result.update(status="updated", message=message("agent.updated"))
        return result
    frappe.get_doc({
        "doctype": "Cutting Machine Report",
        "device": device.name,
        "company": device.company,
        "identity_key": identity,
        "source_key": source_key,
        "source_revision": revision,
        "report_file_name": file_name,
        "production_date": _day(item.get("production_date")) or None,
        "payload_json": payload,
    }).insert(ignore_permissions=True)
    result.update(status="created", message=message("agent.created"))
    return result


def _ingest_machine(device, reports):
    items = _items(reports)
    if not items:
        _fail("agent.batch_required")
    seen = set()
    return _counts([_machine_one(device, item, seen) for item in items])


def _hanger_one(device, snapshot_id, production_date, item, seen):
    bucket_key = _guid(item.get("bucket_key")) if isinstance(item, dict) else ""
    result = {"bucketKey": bucket_key or str(item.get("bucket_key") or "") if isinstance(item, dict) else "",
              "status": "rejected", "reportId": None}
    if not bucket_key or not isinstance(item, dict) or _day(item.get("production_date")) != production_date:
        result["message"] = message("agent.hanger_invalid")
        return result
    revision = str(item.get("source_revision") or "").strip()
    if not revision or len(revision) > 64 or not _day(item.get("bucket_start_at")):
        result["message"] = message("agent.hanger_invalid")
        return result
    identity = _identity(device.name, bucket_key)
    if identity in seen:
        result.update(status="duplicate", message=message("agent.duplicate"))
        return result
    seen.add(identity)
    payload = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    existing_name = frappe.db.get_value("Hanger Report", {"identity_key": identity}, "name")
    if existing_name:
        record = frappe.get_doc("Hanger Report", existing_name)
        status = "duplicate" if record.source_revision == revision and record.payload_json == payload else "updated"
        record.update({"snapshot_id": snapshot_id, "source_revision": revision, "payload_json": payload,
                       "production_date": production_date})
        record.save(ignore_permissions=True)
    else:
        status = "created"
        frappe.get_doc({
            "doctype": "Hanger Report", "device": device.name,
            "company": device.company, "factory": device.factory, "line": device.line,
            "identity_key": identity, "bucket_key": bucket_key,
            "snapshot_id": snapshot_id, "source_kind": "Snapshot", "production_date": production_date,
            "source_revision": revision, "payload_json": payload,
        }).insert(ignore_permissions=True)
    result.update(status=status, message=message(f"agent.{status}"))
    return result


def _ingest_hanger(device, snapshot_id, production_date, is_final_batch, buckets):
    snapshot = _guid(snapshot_id)
    day = _day(production_date)
    items = _items(buckets)
    if not snapshot or not day or (not items and not is_final_batch):
        _fail("agent.hanger_invalid")
    seen = set()
    results = [_hanger_one(device, snapshot, day, item, seen) for item in items]
    if is_final_batch and all(item["status"] != "rejected" for item in results):
        stale = frappe.get_all("Hanger Report", filters={
            "device": device.name, "production_date": day, "source_kind": "Snapshot",
            "snapshot_id": ["!=", snapshot],
        }, pluck="name")
        for name in stale:
            frappe.delete_doc("Hanger Report", name, ignore_permissions=True)
    return _counts(results)


@frappe.whitelist(methods=["POST"])
def register_device(id: str):
    _require_agent()
    devices.register(id)
    return _response(_device_info(_device(id)), "ok.device_activated")


@frappe.whitelist(methods=["POST"])
def check_device(id: str):
    _require_agent()
    return _response(_device_info(_device(id)))


@frappe.whitelist(methods=["POST"])
def ingest_machine_reports(id: str, reports: list | str):
    _require_agent()
    return _response(_ingest_machine(_device(id), reports))


@frappe.whitelist(methods=["POST"])
def ingest_hanger_reports(id: str, snapshot_id: str, production_date: str,
                          is_final_batch: bool, buckets: list | str):
    _require_agent()
    return _response(_ingest_hanger(_device(id, require_line=True), snapshot_id,
                                    production_date, _boolean(is_final_batch), buckets))


@frappe.whitelist(methods=["POST"])
def attendance_departments(id: str):
    _require_agent()
    from cutting.agent_attendance import departments
    return _response(departments(_device(id)))


@frappe.whitelist(methods=["POST"])
def attendance_windows(id: str, department_id: int, dates: list | str):
    _require_agent()
    from cutting.agent_attendance import windows
    return _response(windows(_device(id), int(department_id), _items(dates)))
