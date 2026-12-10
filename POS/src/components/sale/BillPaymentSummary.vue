<template>
	<AmountRows :title="__('This bill')" :rows="rows" :currency="currency" />
</template>

<script setup>
import AmountRows from "@/components/sale/AmountRows.vue"
import { describeBalance, describePayment } from "@/utils/billAdjustment"
import { computed } from "vue"

const props = defineProps({
	billTotal: { type: Number, default: 0 },
	outstanding: { type: Number, default: 0 },
	paying: { type: Number, default: 0 },
	netBalance: { type: Number, default: null },
	currency: { type: String, default: "USD" },
})

const rows = computed(() => {
	const payment = describePayment(props)
	const result = [
		{ label: __("Bill total"), amount: props.billTotal },
		{ label: __("Already paid / adjusted"), amount: payment.alreadySettled },
		{ label: __("Paying now"), amount: payment.payingNow, strong: true },
		{ label: __("Left to pay on this bill"), amount: payment.leftOnBill, strong: true },
	]

	if (props.netBalance !== null) {
		const now = describeBalance(props.netBalance)
		const after = describeBalance(props.netBalance + payment.balanceChange)
		result.push(
			{ label: __("{0} now", [__(now.label)]), amount: now.amount, divider: true },
			{ label: __("{0} after payment", [__(after.label)]), amount: after.amount, strong: true },
		)
	}

	return result
})
</script>
