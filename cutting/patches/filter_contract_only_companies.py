"""Refresh Company Link fields after the contract-only Company flag is added."""

import frappe


def execute():
    frappe.reload_doc('cutting', "doctype", 'cutting_history')
    frappe.clear_cache(doctype='Cutting History')
    frappe.reload_doc('cutting', "doctype", 'cutting_record')
    frappe.clear_cache(doctype='Cutting Record')
