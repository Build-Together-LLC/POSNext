import { beforeEach, describe, expect, it, vi } from "vitest"
import { nextTick } from "vue"
import { createPinia, setActivePinia } from "pinia"

const mockSubmit = vi.fn()

vi.mock("frappe-ui", () => ({
	createResource: vi.fn((opts) => ({
		submit: (...args) => {
			if (opts?.url === "pos_next.api.invoices.apply_offers") {
				return mockSubmit(...args)
			}
			return Promise.resolve({})
		},
		reload: vi.fn(),
		fetch: vi.fn(),
		loading: false,
		data: null,
		error: null,
	})),
	call: vi.fn(),
	Button: {},
	Dialog: {},
}))

vi.mock("@/composables/useToast", () => ({
	useToast: () => ({
		showSuccess: vi.fn(),
		showError: vi.fn(),
		showWarning: vi.fn(),
		showLocked: vi.fn(),
	}),
}))

let offlineFlag = true
const offlineSubscribers = new Set()

vi.mock("@/utils/offline", () => ({
	isOffline: () => offlineFlag,
}))

vi.mock("@/utils/offline/offlineState", () => ({
	offlineState: {
		subscribe: (cb) => {
			offlineSubscribers.add(cb)
			return () => offlineSubscribers.delete(cb)
		},
	},
}))

vi.mock("@/stores/posSettings", () => ({
	usePOSSettingsStore: () => ({
		autoApplyOffers: true,
		allowMultipleMrp: false,
	}),
}))

vi.mock("@/stores/orderLoss", () => ({
	usePOSOrderLossStore: () => ({
		recordShortfall: vi.fn(),
		startNewSession: vi.fn().mockResolvedValue(undefined),
	}),
}))

vi.mock("@/stores/stock", () => ({
	useStockStore: () => ({
		getStock: vi.fn(() => 100),
	}),
}))

import { usePOSCartStore } from "../posCart"
import { usePOSOffersStore } from "../posOffers"

describe("posCart offline pricing rule application", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		vi.clearAllMocks()
		offlineFlag = true
		offlineSubscribers.clear()
		globalThis.__ = (text, args) =>
			(args || []).reduce((acc, arg, i) => acc.replaceAll(`{${i}}`, String(arg)), text)
	})

	it("auto-applies percentage pricing rule discount in offline mode without calling server", async () => {
		const offersStore = usePOSOffersStore()
		const cartStore = usePOSCartStore()

		cartStore.posProfile = "Main"
		cartStore.customer = { name: "CUST-001" }
		cartStore.invoiceItems = [
			{
				item_code: "ITEM-001",
				item_name: "Item 1",
				item_group: "All Item Groups",
				quantity: 2,
				rate: 100,
				price_list_rate: 100,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]

		offersStore.setAvailableOffers([
			{
				name: "PR-PCT-10",
				title: "10% Off Item 1",
				apply_on: "Item Code",
				offer: "Item Price",
				auto: 1,
				coupon_based: 0,
				discount_type: "Discount Percentage",
				discount_percentage: 10,
				eligible_items: ["ITEM-001"],
				eligible_item_groups: [],
				eligible_brands: [],
			},
		])
		await nextTick()
		await nextTick()

		expect(mockSubmit).not.toHaveBeenCalled()
		expect(cartStore.invoiceItems[0].discount_percentage).toBe(10)
		expect(cartStore.invoiceItems[0].discount_amount).toBe(20)
		expect(cartStore.invoiceItems[0].pricing_rules).toEqual(["PR-PCT-10"])
		expect(cartStore.appliedOffers).toHaveLength(1)
		expect(cartStore.appliedOffers[0].code).toBe("PR-PCT-10")
		expect(cartStore.appliedOffers[0].pending).toBe(true)
	})

	it("auto-applies per-unit Discount Amount pricing rule in offline mode", async () => {
		const offersStore = usePOSOffersStore()
		const cartStore = usePOSCartStore()

		cartStore.posProfile = "Main"
		cartStore.customer = { name: "CUST-001" }
		cartStore.invoiceItems = [
			{
				item_code: "ITEM-002",
				item_name: "Item 2",
				item_group: "Snacks",
				quantity: 3,
				rate: 50,
				price_list_rate: 50,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]

		offersStore.setAvailableOffers([
			{
				name: "PR-AMT-5",
				title: "5 Off Each",
				apply_on: "Item Group",
				offer: "Item Price",
				auto: 1,
				coupon_based: 0,
				discount_type: "Discount Amount",
				discount_amount: 5,
				eligible_items: [],
				eligible_item_groups: ["Snacks"],
				eligible_brands: [],
			},
		])
		await nextTick()
		await nextTick()

		expect(mockSubmit).not.toHaveBeenCalled()
		expect(cartStore.invoiceItems[0].discount_amount).toBe(15)
		expect(cartStore.invoiceItems[0].pricing_rules).toEqual(["PR-AMT-5"])
		expect(cartStore.appliedOffers).toHaveLength(1)
	})

	it("manually applies Rate and Transaction pricing rules in offline mode", async () => {
		const offersStore = usePOSOffersStore()
		const cartStore = usePOSCartStore()

		cartStore.posProfile = "Main"
		cartStore.customer = { name: "CUST-001" }
		cartStore.invoiceItems = [
			{
				item_code: "ITEM-003",
				item_name: "Item 3",
				item_group: "Drinks",
				quantity: 2,
				rate: 100,
				price_list_rate: 100,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]
		cartStore.rebuildIncrementalCache()

		const rateOffer = {
			name: "PR-RATE-80",
			title: "Special Rate 80",
			apply_on: "Item Code",
			offer: "Item Price",
			auto: 0,
			coupon_based: 0,
			discount_type: "Rate",
			rate: 80,
			eligible_items: ["ITEM-003"],
			eligible_item_groups: [],
			eligible_brands: [],
		}
		const txOffer = {
			name: "PR-TX-10",
			title: "10% Cart Discount",
			apply_on: "Transaction",
			offer: "Item Price",
			auto: 0,
			coupon_based: 0,
			discount_type: "Discount Percentage",
			discount_percentage: 10,
			eligible_items: [],
			eligible_item_groups: [],
			eligible_brands: [],
		}

		offersStore.setAvailableOffers([rateOffer, txOffer])
		await nextTick()

		const rateApplied = await cartStore.applyOffer(rateOffer, { name: "Main" })
		expect(rateApplied).toBe(true)
		expect(cartStore.invoiceItems[0].discount_amount).toBe(40)

		const txApplied = await cartStore.applyOffer(txOffer, { name: "Main" })
		expect(txApplied).toBe(true)
		expect(cartStore.additionalDiscount).toBe(16)
		expect(mockSubmit).not.toHaveBeenCalled()
	})

	it("marks offline offers pending and re-prices against server on reconnect", async () => {
		const offersStore = usePOSOffersStore()
		const cartStore = usePOSCartStore()

		cartStore.posProfile = "Main"
		cartStore.customer = { name: "CUST-001" }
		cartStore.invoiceItems = [
			{
				item_code: "ITEM-001",
				item_name: "Item 1",
				item_group: "All Item Groups",
				quantity: 2,
				rate: 100,
				price_list_rate: 100,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]

		offersStore.setAvailableOffers([
			{
				name: "PR-PCT-10",
				title: "10% Off Item 1",
				apply_on: "Item Code",
				offer: "Item Price",
				auto: 1,
				coupon_based: 0,
				discount_type: "Discount Percentage",
				discount_percentage: 10,
				eligible_items: ["ITEM-001"],
				eligible_item_groups: [],
				eligible_brands: [],
			},
		])
		await nextTick()
		await nextTick()

		expect(cartStore.appliedOffers[0].pending).toBe(true)
		expect(mockSubmit).not.toHaveBeenCalled()

		mockSubmit.mockResolvedValue({
			items: [
				{
					item_code: "ITEM-001",
					discount_percentage: 15,
					discount_amount: 30,
					pricing_rules: ["PR-PCT-10"],
				},
			],
			free_items: [],
			applied_pricing_rules: ["PR-PCT-10"],
		})

		offlineFlag = false
		for (const cb of offlineSubscribers) {
			cb({ isOffline: false })
		}
		await nextTick()
		await nextTick()
		await nextTick()

		expect(mockSubmit).toHaveBeenCalled()
		expect(cartStore.invoiceItems[0].discount_percentage).toBe(15)
		expect(cartStore.appliedOffers[0].pending).toBe(false)
	})

	it("clears previous customer's Transaction discount when switching customers", async () => {
		const offersStore = usePOSOffersStore()
		const cartStore = usePOSCartStore()

		cartStore.posProfile = "Main"
		cartStore.customer = { name: "CUST-001" }
		cartStore.invoiceItems = [
			{
				item_code: "ITEM-001",
				item_name: "Item 1",
				item_group: "All Item Groups",
				quantity: 1,
				rate: 100,
				price_list_rate: 100,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]
		cartStore.rebuildIncrementalCache()

		const txOffer = {
			name: "PR-TX-20",
			title: "20 Off Bill",
			apply_on: "Transaction",
			offer: "Item Price",
			auto: 1,
			coupon_based: 0,
			discount_type: "Discount Amount",
			discount_amount: 20,
			eligible_items: [],
			eligible_item_groups: [],
			eligible_brands: [],
		}

		offersStore.setAvailableOffers([txOffer])
		await nextTick()
		await nextTick()

		expect(cartStore.additionalDiscount).toBe(20)
		expect(cartStore.appliedOffers).toHaveLength(1)

		// Switch customer: new customer has no offers
		cartStore.customer = { name: "CUST-002" }
		offersStore.setAvailableOffers([])
		await nextTick()
		await nextTick()

		expect(cartStore.additionalDiscount).toBe(0)
		expect(cartStore.appliedOffers).toHaveLength(0)
	})

	it("discards stale reconnect response if cart item was replaced while request was in flight", async () => {
		const offersStore = usePOSOffersStore()
		const cartStore = usePOSCartStore()

		cartStore.posProfile = "Main"
		cartStore.customer = { name: "CUST-001" }
		cartStore.invoiceItems = [
			{
				item_code: "OLD-ITEM",
				item_name: "Old Item",
				item_group: "All Item Groups",
				quantity: 1,
				rate: 100,
				price_list_rate: 100,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]

		offersStore.setAvailableOffers([
			{
				name: "PR-OLD-30",
				title: "30 Off Old Item",
				apply_on: "Item Code",
				offer: "Item Price",
				auto: 1,
				coupon_based: 0,
				discount_type: "Discount Amount",
				discount_amount: 30,
				eligible_items: ["OLD-ITEM"],
				eligible_item_groups: [],
				eligible_brands: [],
			},
		])
		await nextTick()
		await nextTick()
		expect(cartStore.invoiceItems[0].discount_amount).toBe(30)

		let resolveFirstCall
		mockSubmit
			.mockImplementationOnce(
				() =>
					new Promise((resolve) => {
						resolveFirstCall = resolve
					}),
			)
			.mockResolvedValue({
				items: [
					{
						item_code: "NEW-ITEM",
						discount_percentage: 0,
						discount_amount: 0,
						pricing_rules: [],
					},
				],
				free_items: [],
				applied_pricing_rules: [],
			})

		offlineFlag = false
		for (const cb of offlineSubscribers) {
			cb({ isOffline: false })
		}
		await nextTick()

		// Replace the item while the first reconnect request is still in flight
		cartStore.invoiceItems = [
			{
				item_code: "NEW-ITEM",
				item_name: "New Item",
				item_group: "All Item Groups",
				quantity: 1,
				rate: 100,
				price_list_rate: 100,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]

		resolveFirstCall({
			items: [
				{
					item_code: "OLD-ITEM",
					discount_percentage: 0,
					discount_amount: 30,
					pricing_rules: ["PR-OLD-30"],
				},
			],
			free_items: [],
			applied_pricing_rules: ["PR-OLD-30"],
		})
		await nextTick()
		await nextTick()
		await nextTick()

		expect(cartStore.invoiceItems[0].item_code).toBe("NEW-ITEM")
		expect(cartStore.invoiceItems[0].discount_amount).toBe(0)
	})

	it("keeps offline discount and pending status when reconnect re-price times out", async () => {
		const offersStore = usePOSOffersStore()
		const cartStore = usePOSCartStore()

		cartStore.posProfile = "Main"
		cartStore.customer = { name: "CUST-001" }
		cartStore.invoiceItems = [
			{
				item_code: "ITEM-001",
				item_name: "Item 1",
				item_group: "All Item Groups",
				quantity: 1,
				rate: 100,
				price_list_rate: 100,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]

		offersStore.setAvailableOffers([
			{
				name: "PR-PCT-10",
				title: "10% Off",
				apply_on: "Item Code",
				offer: "Item Price",
				auto: 1,
				coupon_based: 0,
				discount_type: "Discount Percentage",
				discount_percentage: 10,
				eligible_items: ["ITEM-001"],
				eligible_item_groups: [],
				eligible_brands: [],
			},
		])
		await nextTick()
		await nextTick()

		expect(cartStore.invoiceItems[0].discount_amount).toBe(10)
		expect(cartStore.appliedOffers[0].pending).toBe(true)

		mockSubmit.mockRejectedValue(new Error("Request timed out"))
		offlineFlag = false
		for (const cb of offlineSubscribers) {
			cb({ isOffline: false })
		}
		await nextTick()
		await nextTick()
		await nextTick()

		expect(cartStore.invoiceItems[0].discount_amount).toBe(10)
		expect(cartStore.appliedOffers).toHaveLength(1)
		expect(cartStore.appliedOffers[0].pending).toBe(true)
	})

	it("removes offer when server returns no matching pricing rules on reconnect", async () => {
		const offersStore = usePOSOffersStore()
		const cartStore = usePOSCartStore()

		cartStore.posProfile = "Main"
		cartStore.customer = { name: "CUST-001" }
		cartStore.invoiceItems = [
			{
				item_code: "ITEM-001",
				item_name: "Item 1",
				item_group: "All Item Groups",
				quantity: 1,
				rate: 100,
				price_list_rate: 100,
				uom: "Nos",
				stock_uom: "Nos",
				discount_percentage: 0,
				discount_amount: 0,
			},
		]

		offersStore.setAvailableOffers([
			{
				name: "PR-EXPIRED",
				title: "Expired Rule",
				apply_on: "Item Code",
				offer: "Item Price",
				auto: 1,
				coupon_based: 0,
				discount_type: "Discount Percentage",
				discount_percentage: 10,
				eligible_items: ["ITEM-001"],
				eligible_item_groups: [],
				eligible_brands: [],
			},
		])
		await nextTick()
		await nextTick()

		expect(cartStore.appliedOffers).toHaveLength(1)

		mockSubmit.mockResolvedValue({
			items: [
				{
					item_code: "ITEM-001",
					discount_percentage: 0,
					discount_amount: 0,
					pricing_rules: [],
				},
			],
			free_items: [],
			applied_pricing_rules: [],
		})

		offlineFlag = false
		for (const cb of offlineSubscribers) {
			cb({ isOffline: false })
		}
		await nextTick()
		await nextTick()
		await nextTick()

		expect(cartStore.appliedOffers).toHaveLength(0)
		expect(cartStore.invoiceItems[0].discount_amount).toBe(0)
	})
})
