import { beforeEach, describe, expect, it, vi } from "vitest"

const mockSettings = new Map()

vi.mock("@/utils/apiWrapper", () => ({
	call: vi.fn(),
}))

vi.mock("@/utils/offline/offlineState", () => ({
	offlineState: {
		isOffline: false,
		subscribe: vi.fn(),
	},
}))

vi.mock("@/utils/offline/db", () => ({
	db: {
		payment_methods: {
			where: () => ({ equals: () => ({ toArray: async () => [] }) }),
		},
	},
	getSetting: vi.fn(async (key, defaultValue = null) =>
		mockSettings.has(key) ? mockSettings.get(key) : defaultValue,
	),
	setSetting: vi.fn(async (key, value) => {
		mockSettings.set(key, value)
	}),
}))

import { cacheOffers, getCachedOffers } from "../offline/cache"

function formatOffsetDate(offsetDays) {
	const d = new Date()
	d.setDate(d.getDate() + offsetDays)
	const y = d.getFullYear()
	const m = String(d.getMonth() + 1).padStart(2, "0")
	const day = String(d.getDate()).padStart(2, "0")
	return `${y}-${m}-${day}`
}

describe("getCachedOffers expiry filtering", () => {
	beforeEach(() => {
		mockSettings.clear()
		vi.clearAllMocks()
	})

	it("drops expired and future offers while keeping active offers", async () => {
		const yesterday = formatOffsetDate(-1)
		const tomorrow = formatOffsetDate(1)

		await cacheOffers("Main", "CUST-001", [
			{ name: "OFFER-ACTIVE", valid_from: yesterday, valid_upto: tomorrow },
			{ name: "OFFER-NO-DATES", valid_from: null, valid_upto: null },
			{ name: "OFFER-EXPIRED", valid_from: "2020-01-01", valid_upto: yesterday },
			{ name: "OFFER-FUTURE", valid_from: tomorrow, valid_upto: "2099-12-31" },
		])

		const cached = await getCachedOffers("Main", "CUST-001")
		expect(cached.map((o) => o.name)).toEqual(["OFFER-ACTIVE", "OFFER-NO-DATES"])
	})
})
