"""Synchronize CuttingAgent report schemas during Pilot migrate."""

import frappe


def execute():
    for doctype in ("cutting_machine_report", "hanger_report"):
        frappe.reload_doc("cutting", "doctype", doctype)
    if not frappe.db.exists("Role", "Cutting Agent"):
        frappe.get_doc({
            "doctype": "Role", "role_name": "Cutting Agent", "desk_access": 0,
        }).insert(ignore_permissions=True)
    frappe.clear_cache()
