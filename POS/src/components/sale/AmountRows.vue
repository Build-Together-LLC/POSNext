<template>
	<div class="bg-white rounded-xl border border-gray-200 p-4 text-sm">
		<h4 class="text-sm font-bold text-gray-900 mb-2 text-start">{{ title }}</h4>
		<div
			v-for="row in rows"
			:key="row.label"
			class="flex justify-between items-center py-0.5"
			:class="{ 'border-t border-gray-100 mt-1 pt-1.5': row.divider }"
		>
			<span class="text-gray-600">{{ row.label }}</span>
			<span :class="row.strong ? 'font-bold text-gray-900' : 'font-medium text-gray-700'">
				{{ formatCurrency(row.amount, currency) }}
			</span>
		</div>
	</div>
</template>

<script setup>
import { formatCurrency } from "@/utils/currency"

defineProps({
	title: { type: String, required: true },
	rows: { type: Array, required: true },
	currency: { type: String, default: "USD" },
})
</script>
