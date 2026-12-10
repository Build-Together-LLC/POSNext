import { describe, expect, it } from "vitest"
import { describeBalance, describePayment, describeReturn } from "../billAdjustment"

describe("describeReturn", () => {
	it("splits a part-paid return into refund and bill adjustment", () => {
		expect(describeReturn({ returnTotal: 1000, refund: 700, outstanding: 300 })).toMatchObject({
			refund: 700,
			adjustedOnBill: 300,
			leftOnBill: 0,
			keptAsCredit: 0,
			balanceChange: -300,
		})
	})

	it("reduces an unpaid bill by a credit sale return", () => {
		expect(describeReturn({ returnTotal: 400, refund: 0, outstanding: 1000 })).toMatchObject({
			adjustedOnBill: 400,
			leftOnBill: 600,
		})
	})

	it("adjusts nothing on a fully paid bill that is refunded", () => {
		expect(describeReturn({ returnTotal: 500, refund: 500, outstanding: 0 })).toMatchObject({
			refund: 500,
			adjustedOnBill: 0,
			leftOnBill: 0,
			keptAsCredit: 0,
		})
	})

	it("keeps the credit when the bill owes less than the unrefunded value", () => {
		expect(describeReturn({ returnTotal: 1000, refund: 0, outstanding: 300 })).toMatchObject({
			adjustedOnBill: 0,
			leftOnBill: 300,
			keptAsCredit: 1000,
		})
	})
})

describe("describePayment", () => {
	it("shows what is left after a part payment", () => {
		expect(describePayment({ billTotal: 1000, outstanding: 300, paying: 200 })).toEqual({
			alreadySettled: 700,
			payingNow: 200,
			leftOnBill: 100,
			balanceChange: -200,
		})
	})

	it("never pays more than is owed", () => {
		expect(describePayment({ billTotal: 1000, outstanding: 300, paying: 500 }).leftOnBill).toBe(0)
	})

	it("ignores a rounding difference in the settled amount", () => {
		expect(describePayment({ billTotal: 1128.31, outstanding: 1128 }).alreadySettled).toBe(0)
	})
})

describe("describeBalance", () => {
	it("names who owes whom", () => {
		expect(describeBalance(250)).toEqual({ label: "Customer owes", amount: 250 })
		expect(describeBalance(-250)).toEqual({ label: "Customer has credit", amount: 250 })
		expect(describeBalance(0)).toEqual({ label: "Customer balance", amount: 0 })
	})
})
