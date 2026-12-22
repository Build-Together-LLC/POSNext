import { describe, expect, it } from "vitest"
import { filterUnpaidInvoices, isOverdue, isPartlyPaid } from "../invoiceBalance"

const invoice = (name, grand_total, outstanding_amount, status) => ({
	name,
	grand_total,
	outstanding_amount,
	status,
})

const invoices = [
	invoice("A", 1000, 1000, "Unpaid"),
	invoice("B", 1000, 300, "Partly Paid"),
	invoice("C", 1000, 300, "Overdue"),
	invoice("D", 1128.31, 1128, "Overdue"),
]

const names = (filter) => filterUnpaidInvoices(invoices, filter).map((row) => row.name)

describe("unpaid invoice filters", () => {
	it("counts an overdue invoice with a part payment as partly paid", () => {
		expect(names("partial")).toEqual(["B", "C"])
	})

	it("keeps invoices with nothing paid under unpaid, overdue or not", () => {
		expect(names("unpaid")).toEqual(["A", "D"])
	})

	it("lists every overdue invoice", () => {
		expect(names("overdue")).toEqual(["C", "D"])
	})

	it("returns everything for all", () => {
		expect(names("all")).toEqual(["A", "B", "C", "D"])
	})

	it("ignores a rounding difference", () => {
		expect(isPartlyPaid(invoices[3])).toBe(false)
	})

	it("treats discounted overdue statuses as overdue", () => {
		expect(isOverdue({ status: "Overdue and Discounted" })).toBe(true)
	})
})
