import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

const updateCalls = []
const submitCalls = []
let updateResponder = () => ({})
let submitResponder = () => ({})

beforeAll(() => {
	globalThis.__ = (text, args) =>
		(args || []).reduce(
			(acc, arg, i) => acc.replaceAll(`{${i}}`, String(arg)),
			text,
		)
})

vi.mock("frappe-ui", () => ({
	createResource: (opts) => {
		const resource = {
			error: null,
			submit: vi.fn(async (params) => {
				const payload = opts.makeParams ? opts.makeParams(params) : params
				if (opts.url === "pos_next.api.invoices.update_invoice") {
					const parsed = JSON.parse(payload.data)
					updateCalls.push(parsed)
					return updateResponder(parsed, updateCalls.length)
				}
				if (opts.url === "pos_next.api.invoices.submit_invoice") {
					const parsedInvoice = JSON.parse(payload.invoice)
					submitCalls.push(parsedInvoice)
					return submitResponder(parsedInvoice, submitCalls.length)
				}
				return {}
			}),
			reload: vi.fn(),
			fetch: vi.fn(),
		}
		return resource
	},
}))

vi.mock("@/utils/offline", () => ({ isOffline: () => false }))
vi.mock("@/stores/serialNumber", () => ({
	useSerialNumberStore: () => ({ returnSerials: vi.fn() }),
}))
vi.mock("@/stores/stock", () => ({
	useStockStore: () => ({
		server: new Map(),
		reserved: new Map(),
	}),
}))
vi.mock("@/composables/useToast", () => ({
	useToast: () => ({
		showError: vi.fn(),
		showSuccess: vi.fn(),
		showWarning: vi.fn(),
	}),
}))
vi.mock("@/stores/posSettings", () => ({
	usePOSSettingsStore: () => ({
		allowsMultipleMrp: () => false,
		shouldRecordOrderLoss: () => false,
		shouldEnforceStockValidation: () => false,
	}),
}))
vi.mock("@/stores/orderLoss", () => ({
	usePOSOrderLossStore: () => ({
		sessionId: "sess-1",
		flush: vi.fn().mockResolvedValue(undefined),
		recordShortfall: vi.fn(),
		removeShortfall: vi.fn(),
		getShortfall: () => null,
		shortfalls: new Map(),
	}),
}))
vi.mock("@/composables/useEditLock", () => ({
	useEditLock: () => ({
		release: vi.fn().mockResolvedValue(undefined),
	}),
}))

import { useInvoice } from "../useInvoice"

describe("useInvoice submitInvoice retry", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		updateCalls.length = 0
		submitCalls.length = 0
	})

	it("reuses the same draft invoice across failed submit retries without creating extra drafts", async () => {
		updateResponder = (_parsed, attempt) => ({
			name: "SINV-26-00123",
			modified: `2026-12-01 10:00:0${attempt}`,
		})

		submitResponder = (_invoice, attempt) => {
			if (attempt <= 2) {
				throw new Error(`Insufficient stock (attempt ${attempt})`)
			}
			return { name: "SINV-26-00123", status: 1, grand_total: 100 }
		}

		const cart = useInvoice()
		cart.posProfile.value = "Main POS"
		cart.customer.value = "Walk-in Customer"
		cart.addItem({
			item_code: "TVNF223060",
			item_name: "TVN Filter",
			stock_uom: "Nos",
			uom: "Nos",
			rate: 100,
			price_list_rate: 100,
			is_stock_item: true,
			actual_qty: 10,
		})
		cart.payments.value = [{ mode_of_payment: "Cash", amount: 100 }]

		// Attempt 1 fails on submit
		await expect(cart.submitInvoice()).rejects.toThrow("Insufficient stock (attempt 1)")
		expect(cart.heldInvoiceName.value).toBe("SINV-26-00123")
		expect(cart.heldInvoiceModified.value).toBe("2026-12-01 10:00:01")

		// Attempt 2 fails on submit
		await expect(cart.submitInvoice()).rejects.toThrow("Insufficient stock (attempt 2)")
		expect(cart.heldInvoiceName.value).toBe("SINV-26-00123")
		expect(cart.heldInvoiceModified.value).toBe("2026-12-01 10:00:02")

		// Attempt 3 succeeds
		const result = await cart.submitInvoice()
		expect(result.name).toBe("SINV-26-00123")

		// All 3 attempts used the same invoice, with no extra drafts created
		expect(updateCalls).toHaveLength(3)
		expect(updateCalls[0].name).toBeUndefined()
		expect(updateCalls[1].name).toBe("SINV-26-00123")
		expect(updateCalls[1].modified).toBe("2026-12-01 10:00:01")
		expect(updateCalls[2].name).toBe("SINV-26-00123")
		expect(updateCalls[2].modified).toBe("2026-12-01 10:00:02")

		expect(submitCalls).toHaveLength(3)
		expect(submitCalls.map((c) => c.name)).toEqual([
			"SINV-26-00123",
			"SINV-26-00123",
			"SINV-26-00123",
		])
	})
})
