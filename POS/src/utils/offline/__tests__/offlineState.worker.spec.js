import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

// The till must go offline only when the main-thread monitor sees two failed
// checks in a row (each check is two ping attempts). A slow ping seen by the
// background worker used to flip it offline on its own.

const posted = []

class FakeWorker {
	constructor() {
		this.onmessage = null
	}
	postMessage(message) {
		posted.push(message)
		// Answer like the worker does, so requests do not hang
		queueMicrotask(() =>
			this.onmessage?.({
				data: { type: "SUCCESS", id: message.id, payload: {} },
			}),
		)
	}
	emit(data) {
		this.onmessage({ data })
	}
	terminate() {}
}

const pong = { ok: true, text: async () => '{"message":"pong"}' }
const timeout = Object.assign(new Error("aborted"), { name: "AbortError" })
const offlineSentToWorker = () =>
	posted.filter((m) => m.type === "SET_OFFLINE").map((m) => m.payload.value)

let offlineState
let offlineWorker

beforeEach(async () => {
	vi.useFakeTimers()
	vi.resetModules()
	posted.length = 0
	vi.stubGlobal("Worker", FakeWorker)
	vi.stubGlobal("fetch", vi.fn().mockResolvedValue(pong))
	;({ offlineState } = await import("../offlineState"))
	;({ offlineWorker } = await import("../workerClient"))

	// Monitor starts and its first ping succeeds; the worker comes up
	await vi.advanceTimersByTimeAsync(0)
	offlineWorker.init()
	offlineWorker.worker.emit({ type: "WORKER_READY" })
	await vi.advanceTimersByTimeAsync(0)
})

afterEach(() => {
	offlineState.destroy()
	offlineWorker.terminate()
	vi.unstubAllGlobals()
	vi.useRealTimers()
})

describe("offline detection", () => {
	it("stays online through one failed check, whatever the worker reports", async () => {
		fetch.mockRejectedValue(timeout)
		// a status message the old worker sent after its own single 3 s ping
		offlineWorker.worker.emit({
			type: "SERVER_STATUS_CHANGE",
			payload: { serverOnline: false },
		})
		// next check is due in 5 s; both attempts time out
		await vi.advanceTimersByTimeAsync(5600)

		expect(fetch).toHaveBeenCalledTimes(3)
		expect(offlineState.isOffline).toBe(false)
		expect(offlineSentToWorker()).toEqual([false])
	})

	it("goes offline after two failed checks and tells the worker", async () => {
		fetch.mockRejectedValue(timeout)
		await vi.advanceTimersByTimeAsync(5600)
		await vi.advanceTimersByTimeAsync(5600)
		await vi.advanceTimersByTimeAsync(200) // state change debounce

		expect(offlineState.isOffline).toBe(true)
		expect(offlineSentToWorker()).toEqual([false, true])
	})
})
