import { describe, expect, it, vi } from "vitest"

vi.hoisted(() => {
	globalThis.__ = (text, args) =>
		(args || []).reduce((acc, arg, i) => acc.replaceAll(`{${i}}`, String(arg)), text)
})

import BillPaymentSummary from "@/components/sale/BillPaymentSummary.vue"
import ReturnOutcome from "@/components/sale/ReturnOutcome.vue"
import { mount } from "@vue/test-utils"

const render = (component, props) =>
	mount(component, {
		props: { currency: "INR", ...props },
		global: { mocks: { __: globalThis.__ } },
	}).text()

describe("ReturnOutcome", () => {
	it("shows the refund, the adjustment and the customer balance", () => {
		const text = render(ReturnOutcome, {
			returnTotal: 1000,
			refund: 700,
			outstanding: 300,
			netBalance: 300,
		})

		expect(text).toContain("Refund to customer")
		expect(text).toContain("700.00")
		expect(text).toContain("Adjusted on this bill")
		expect(text).toContain("Customer owes now")
		expect(text).toContain("Customer balance after return")
	})

	it("leaves the balance out until it is known", () => {
		const text = render(ReturnOutcome, { returnTotal: 100, refund: 100, outstanding: 0 })

		expect(text).not.toContain("now")
		expect(text).not.toContain("Kept as customer credit")
	})
})

describe("BillPaymentSummary", () => {
	it("shows what is paid, what is left and the customer balance", () => {
		const text = render(BillPaymentSummary, {
			billTotal: 1000,
			outstanding: 300,
			paying: 200,
			netBalance: -50,
		})

		expect(text).toContain("Already paid / adjusted")
		expect(text).toContain("100.00")
		expect(text).toContain("Customer has credit now")
		expect(text).toContain("Customer has credit after payment")
	})
})
