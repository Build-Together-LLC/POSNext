export function computeReturnRefund({ returnTotal, outstanding, totalReceived, refundableBalance }) {
	const total = Math.max(0, Number(returnTotal) || 0)
	if ((Number(outstanding) || 0) <= 0.005) return { refund: total, adjustment: 0 }
	if ((Number(totalReceived) || 0) < 0.01) return { refund: 0, adjustment: total }
	const refund = Math.min(total, Math.max(0, Number(refundableBalance) || 0))
	return { refund, adjustment: total - refund }
}
