<template>
	<AmountRows :title="__('After this return')" :rows="rows" :currency="currency" />
</template>

<script setup>
import AmountRows from "@/components/sale/AmountRows.vue"
import { describeBalance, describeReturn } from "@/utils/billAdjustment"
import { computed } from "vue"

const props = defineProps({
	returnTotal: { type: Number, default: 0 },
	refund: { type: Number, default: 0 },
	outstanding: { type: Number, default: 0 },
	netBalance: { type: Number, default: null },
	currency: { type: String, default: "USD" },
})

const rows = computed(() => {
	const outcome = describeReturn(props)
	const result = [
		{ label: __("Refund to customer"), amount: outcome.refund, strong: true },
		{ label: __("Adjusted on this bill"), amount: outcome.adjustedOnBill },
		{ label: __("Left to pay on this bill"), amount: outcome.leftOnBill, strong: true },
	]

	if (outcome.keptAsCredit > 0) {
		result.push({ label: __("Kept as customer credit"), amount: outcome.keptAsCredit })
	}

	if (props.netBalance !== null) {
		const now = describeBalance(props.netBalance)
		const after = describeBalance(props.netBalance + outcome.balanceChange)
		result.push(
			{ label: __("{0} now", [__(now.label)]), amount: now.amount, divider: true },
			{ label: __("{0} after return", [__(after.label)]), amount: after.amount, strong: true },
		)
	}

	return result
})
</script>
