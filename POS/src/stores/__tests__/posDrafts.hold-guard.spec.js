import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

vi.mock("frappe-ui", () => ({
	createResource: vi.fn(() => ({
		submit: vi.fn(),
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

vi.mock("@/composables/useEditLock", () => ({
	useEditLock: () => ({
		acquire: vi.fn().mockResolvedValue(true),
		release: vi.fn().mockResolvedValue(true),
		lockedBy: { value: null },
	}),
}))

const mockSaveServerDraft = vi.fn()

vi.mock("@/utils/serverDraftManager", () => ({
	getServerDraftById: vi.fn(),
	getAllServerDrafts: vi.fn().mockResolvedValue([]),
	saveServerDraft: (...args) => mockSaveServerDraft(...args),
	deleteServerDraft: vi.fn(),
	getServerDraftStates: vi.fn().mockResolvedValue({}),
	clearAllServerDrafts: vi.fn(),
}))

vi.mock("@/utils/draftManager", () => ({
	getAllDrafts: vi.fn().mockResolvedValue([]),
	getDraftById: vi.fn().mockResolvedValue(null),
	saveDraft: vi.fn(),
	updateDraft: vi.fn(),
	deleteDraft: vi.fn(),
	clearAllDrafts: vi.fn(),
}))

vi.mock("@/utils/offline", () => ({
	isOffline: () => false,
}))

vi.mock("@/utils/offline/sync", () => ({
	getOfflineInvoices: vi.fn().mockResolvedValue([]),
}))

vi.mock("@/stores/posSettings", () => ({
	usePOSSettingsStore: () => ({
		isLoaded: true,
		settings: { pos_profile: "Main" },
		allowServerSideDraftInvoice: true,
		reloadSettings: vi.fn().mockResolvedValue({}),
	}),
}))

let currentRequestId = null
const mockGetOrCreateHoldRequestId = vi.fn(() => {
	if (!currentRequestId) {
		currentRequestId = "hold-req-123"
	}
	return currentRequestId
})

vi.mock("@/stores/posCart", () => ({
	usePOSCartStore: () => ({
		posProfile: "Main",
		posOpeningShift: "SHIFT-01",
		customer: { name: "CUST-001" },
		invoiceItems: [{ item_code: "ITEM-001", quantity: 1, rate: 50 }],
		heldInvoiceName: null,
		heldInvoiceModified: null,
		buildInvoicePayload: vi.fn(() => ({
			pos_profile: "Main",
			customer: "CUST-001",
			items: [{ item_code: "ITEM-001", qty: 1, rate: 50 }],
		})),
		getOrCreateHoldRequestId: mockGetOrCreateHoldRequestId,
	}),
}))

vi.mock("@/stores/orderLoss", () => ({
	usePOSOrderLossStore: () => ({
		sessionId: "ol-session-1",
		shortfalls: new Map(),
		flush: vi.fn().mockResolvedValue(undefined),
		bindToInvoice: vi.fn().mockResolvedValue(undefined),
	}),
}))

import { usePOSDraftsStore } from "../posDrafts"

describe("posDrafts hold double-save guard", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		vi.clearAllMocks()
		currentRequestId = null
		globalThis.__ = (text, args) =>
			(args || []).reduce((acc, arg, i) => acc.replaceAll(`{${i}}`, String(arg)), text)
	})

	it("blocks concurrent saveDraftInvoice calls while a hold is already in flight", async () => {
		let resolveSave
		mockSaveServerDraft.mockImplementation(
			() =>
				new Promise((resolve) => {
					resolveSave = resolve
				}),
		)

		const store = usePOSDraftsStore()
		const items = [{ item_code: "ITEM-001", quantity: 1, rate: 50 }]

		const firstCall = store.saveDraftInvoice(items, "CUST-001", "Main")
		// Wait a microtask so resolveServerDraftMode resolves and saveServerDraft is called
		await Promise.resolve()
		const secondCall = store.saveDraftInvoice(items, "CUST-001", "Main")

		expect(await secondCall).toBeNull()
		expect(mockSaveServerDraft).toHaveBeenCalledTimes(1)

		resolveSave({ draft_id: "SINV-0001", invoice_name: "SINV-0001" })
		const firstResult = await firstCall
		expect(firstResult).toEqual({ draft_id: "SINV-0001", invoice_name: "SINV-0001" })
	})

	it("attaches the same client_request_id when holding a new draft", async () => {
		mockSaveServerDraft.mockResolvedValue({
			draft_id: "SINV-0002",
			invoice_name: "SINV-0002",
		})

		const store = usePOSDraftsStore()
		const items = [{ item_code: "ITEM-001", quantity: 1, rate: 50 }]

		await store.saveDraftInvoice(items, "CUST-001", "Main")

		expect(mockSaveServerDraft).toHaveBeenCalledWith(
			expect.objectContaining({
				client_request_id: "hold-req-123",
			}),
		)
	})

	describe("offline flush request IDs", () => {
		const offlineDraft = (draftId, extra = {}) => ({
			draft_id: draftId,
			pos_profile: "Main",
			customer: { name: "CUST-001" },
			items: [{ item_code: "ITEM-001", quantity: 1, rate: 50 }],
			...extra,
		})

		async function flushWith(drafts) {
			const draftManager = await import("@/utils/draftManager")
			draftManager.getAllDrafts.mockResolvedValue(drafts)
			draftManager.updateDraft.mockResolvedValue({})
			draftManager.deleteDraft.mockResolvedValue(undefined)
			mockSaveServerDraft.mockResolvedValue({ draft_id: "SINV-9", invoice_name: "SINV-9" })
			return usePOSDraftsStore().flushOfflineDrafts()
		}

		it("gives drafts with the same timestamp ID on different tills different request IDs", async () => {
			await flushWith([offlineDraft("101226120000")])
			await flushWith([offlineDraft("101226120000")])

			const [first, second] = mockSaveServerDraft.mock.calls.map(([p]) => p.client_request_id)
			expect(first).toBeTruthy()
			expect(second).toBeTruthy()
			expect(first).not.toBe(second)
		})

		it("reuses the stored request ID when the same draft is retried", async () => {
			await flushWith([offlineDraft("101226120000", { client_request_id: "stored-req-1" })])

			expect(mockSaveServerDraft).toHaveBeenCalledWith(
				expect.objectContaining({ client_request_id: "stored-req-1" }),
			)
		})
	})
})
