import { call } from "@/utils/apiWrapper"
import { ref } from "vue"

export function useCustomerBalance() {
	const netBalance = ref(null)
	let latestRequest = 0

	function clearBalance() {
		latestRequest += 1
		netBalance.value = null
	}

	async function loadBalance(customer, company) {
		clearBalance()
		if (!customer) return

		const request = latestRequest
		try {
			const result = await call("pos_next.api.credit_sales.get_customer_balance", {
				customer,
				company,
			})
			const balance = result?.message || result
			if (request === latestRequest && typeof balance?.net_balance === "number") {
				netBalance.value = balance.net_balance
			}
		} catch (error) {
			console.error("Error loading customer balance:", error)
		}
	}

	return { netBalance, loadBalance, clearBalance }
}
