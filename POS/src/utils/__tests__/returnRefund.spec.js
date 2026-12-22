import { describe, expect, it } from "vitest"
import { computeReturnRefund } from "../returnRefund"

const split = (args) => computeReturnRefund(args)

describe("computeReturnRefund", () => {
	it("refunds the full return value on a fully settled invoice", () => {
		expect(split({ returnTotal: 91, outstanding: 0, totalReceived: 354, refundableBalance: 354 })).toEqual({
			refund: 91,
			adjustment: 0,
		})
	})

	it("refunds the full return when enough cash was received (Guin SINV-26-07318)", () => {
		expect(
			split({ returnTotal: 838.5, outstanding: 838, totalReceived: 23652, refundableBalance: 23652 }),
		).toEqual({ refund: 838.5, adjustment: 0 })
	})

	it("caps the refund at the cash received and adjusts the rest (SINV-26-04228)", () => {
		expect(split({ returnTotal: 3496, outstanding: 2996, totalReceived: 500, refundableBalance: 500 })).toEqual({
			refund: 500,
			adjustment: 2996,
		})
	})

	it("no longer splits proportionally on small partial invoices (SINV-26-05863, 06301, 06615)", () => {
		expect(split({ returnTotal: 170, outstanding: 34, totalReceived: 3600, refundableBalance: 3600 })).toEqual({
			refund: 170,
			adjustment: 0,
		})
		expect(split({ returnTotal: 110, outstanding: 10, totalReceived: 100, refundableBalance: 100 })).toEqual({
			refund: 100,
			adjustment: 10,
		})
		expect(split({ returnTotal: 516, outstanding: 520, totalReceived: 6000, refundableBalance: 6000 })).toEqual({
			refund: 516,
			adjustment: 0,
		})
	})

	it("treats an invoice with no cash received as a credit sale", () => {
		expect(split({ returnTotal: 500, outstanding: 500, totalReceived: 0, refundableBalance: 0 })).toEqual({
			refund: 0,
			adjustment: 500,
		})
	})

	it("limits a later return by what earlier returns already refunded", () => {
		expect(split({ returnTotal: 400, outstanding: 200, totalReceived: 600, refundableBalance: 300 })).toEqual({
			refund: 300,
			adjustment: 100,
		})
	})

	it("never returns negative amounts", () => {
		expect(split({ returnTotal: -5, outstanding: 10, totalReceived: 5, refundableBalance: -3 })).toEqual({
			refund: 0,
			adjustment: 0,
		})
	})
})
