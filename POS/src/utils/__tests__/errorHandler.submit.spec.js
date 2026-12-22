import { beforeEach, describe, expect, it, vi } from "vitest"
import { isStaleDocumentError, parseError } from "../errorHandler"

describe("errorHandler - submit_invoice errors", () => {
	beforeEach(() => {
		globalThis.__ = (str, params) => {
			if (!params) return str
			return params.reduce((acc, val, idx) => acc.replace(`{${idx}}`, val), str)
		}
	})

	it("preserves item and warehouse in insufficient stock validation messages", () => {
		const error = {
			httpStatus: 417,
			exc_type: "ValidationError",
			messages: [
				"Insufficient stock for TVNF223060 (TVN Filter) in warehouse GUIN - G: requested 5, available 1.",
			],
		}

		const parsed = parseError(error)

		expect(parsed.title).toBe("Insufficient Stock")
		expect(parsed.type).toBe("warning")
		expect(parsed.retryable).toBe(true)
		expect(parsed.message).toContain("TVNF223060")
		expect(parsed.message).toContain("GUIN - G")
	})

	it("handles ERPNext NegativeStockError messages", () => {
		const error = {
			httpStatus: 417,
			exc_type: "NegativeStockError",
			messages: [
				"1.0 units of Item STU19AA needed in Warehouse GUIN - G to complete this transaction.",
			],
		}

		const parsed = parseError(error)

		expect(parsed.title).toBe("Insufficient Stock")
		expect(parsed.type).toBe("warning")
		expect(parsed.retryable).toBe(true)
		expect(parsed.message).toContain("STU19AA")
		expect(parsed.message).toContain("GUIN - G")
	})

	it("categorizes TimestampMismatchError as Draft Changed Elsewhere", () => {
		const error = {
			httpStatus: 417,
			exc_type: "TimestampMismatchError",
			messages: ["SINV-26-07164 was changed by another user."],
		}

		expect(isStaleDocumentError(error)).toBe(true)
		const parsed = parseError(error)
		expect(parsed.title).toBe("Draft Changed Elsewhere")
		expect(parsed.type).toBe("warning")
		expect(parsed.retryable).toBe(false)
	})
})
