"""Prevent orphan cleanup from removing machine reports during the app split."""

import frappe

from cutting.i18n import message


def execute():
    for doctype in ("Cutting Machine Report", "Hanger Report"):
        if not frappe.db.exists("DocType", doctype):
            continue
        if frappe.db.get_value("DocType", doctype, "module") != "Cutting Machine":
            frappe.throw(message("error.cutting_machine_required"), frappe.ValidationError)
