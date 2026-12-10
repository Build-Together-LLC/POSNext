const TOLERANCE = 0.005
const ROUNDING_TOLERANCE = 0.5

const positive = (value) => Math.max(0, Number(value) || 0)
const round2 = (value) => Math.round(value * 100) / 100

export function describeReturn({ returnTotal, refund, outstanding }) {
	const total = positive(returnTotal)
	const refunded = Math.min(positive(refund), total)
	const unrefunded = round2(total - refunded)
	const owed = positive(outstanding)
	const fitsOnBill = owed > 0 && unrefunded - owed <= TOLERANCE
	const adjustedOnBill = fitsOnBill ? Math.min(unrefunded, owed) : 0

	return {
		refund: refunded,
		adjustedOnBill,
		leftOnBill: round2(owed - adjustedOnBill),
		keptAsCredit: round2(unrefunded - adjustedOnBill),
		balanceChange: -unrefunded,
	}
}

export function describePayment({ billTotal, outstanding, paying }) {
	const owed = positive(outstanding)
	const payingNow = Math.min(positive(paying), owed)
	const settled = round2(positive(billTotal) - owed)

	return {
		alreadySettled: settled > ROUNDING_TOLERANCE ? settled : 0,
		payingNow,
		leftOnBill: round2(owed - payingNow),
		balanceChange: -payingNow,
	}
}

export function describeBalance(netBalance) {
	const net = round2(Number(netBalance) || 0)
	if (net > 0) return { label: "Customer owes", amount: net }
	if (net < 0) return { label: "Customer has credit", amount: -net }
	return { label: "Customer balance", amount: 0 }
}
