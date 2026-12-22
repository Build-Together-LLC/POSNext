import { describe, expect, it, vi } from "vitest"

const mockCall = vi.fn()
vi.mock("@/utils/apiWrapper", () => ({
	call: (...args) => mockCall(...args),
}))
vi.mock("@/utils/offline", () => ({ isOffline: () => false }))

import { printDraftReceipt } from "../printInvoice"

describe("printDraftReceipt", () => {
	const draft = { name: "DRAFT-1", docstatus: 0, items: [{ item_code: "TEST-ITEM", qty: 1 }] }

	function makePrintWindow(readyState) {
		return {
			document: { readyState, open: vi.fn(), write: vi.fn(), close: vi.fn() },
			addEventListener: vi.fn(),
			focus: vi.fn(),
			print: vi.fn(),
			requestAnimationFrame: (render) => render(),
		}
	}

	it("prints the rendered receipt after the print window loads", async () => {
		const popup = makePrintWindow("loading")
		mockCall.mockResolvedValueOnce("<html><body>TEST-ITEM</body></html>")
		const pending = printDraftReceipt({ ...draft, name: undefined }, popup)

		await vi.waitFor(() => expect(popup.addEventListener).toHaveBeenCalledOnce())
		expect(popup.print).not.toHaveBeenCalled()
		popup.addEventListener.mock.calls[0][1]()
		expect(await pending).toBe(true)
		expect(popup.document.write).toHaveBeenCalledWith(expect.stringContaining("TEST-ITEM"))
		expect(popup.print).toHaveBeenCalledOnce()
	})

	it("falls back to the cart receipt in the same window when the server returns a blank page", async () => {
		const popup = makePrintWindow("complete")
		mockCall.mockResolvedValueOnce("<html><body><div class='print-format'></div></body></html>")

		expect(await printDraftReceipt({ ...draft, name: undefined }, popup)).toBe(true)
		expect(popup.document.write).toHaveBeenCalledOnce()
		expect(popup.document.write).toHaveBeenCalledWith(expect.stringContaining("TEST-ITEM"))
		expect(popup.print).toHaveBeenCalledOnce()
	})
})

vi.mock("@/utils/qzTray", () => ({ printHTML: vi.fn() }))

vi.hoisted(() => { globalThis.__ = (text) => text; })
