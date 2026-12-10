const ROUNDING_TOLERANCE = 0.5

export function isPartlyPaid(invoice) {
	const total = Number(invoice?.grand_total) || 0
	const outstanding = Number(invoice?.outstanding_amount) || 0
	return outstanding > 0 && total - outstanding > ROUNDING_TOLERANCE
}

export function isOverdue(invoice) {
	return String(invoice?.status || "").startsWith("Overdue")
}

export function filterUnpaidInvoices(invoices, filter) {
	if (filter === "partial") return invoices.filter(isPartlyPaid)
	if (filter === "unpaid") return invoices.filter((invoice) => !isPartlyPaid(invoice))
	if (filter === "overdue") return invoices.filter(isOverdue)
	return invoices
}
