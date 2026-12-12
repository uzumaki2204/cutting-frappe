(() => {
	const DOCTYPES_TO_HIDE_ID = [
		"Cutting History",
		"Cutting Record",
		"Cutting Standard",
	];

	frappe.listview_settings = frappe.listview_settings || {};
	for (const doctype of DOCTYPES_TO_HIDE_ID) {
		const current = frappe.listview_settings[doctype] || {};
		if (current.hide_name_column === undefined) {
			frappe.listview_settings[doctype] = { ...current, hide_name_column: true };
		}
	}
})();
