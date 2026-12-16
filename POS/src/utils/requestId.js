/**
 * Unique ID for a request the server must treat as one operation, however many
 * times it is retried (e.g. holding a draft). `crypto.randomUUID` is missing on
 * insecure origins, so fall back to time plus random.
 * @returns {string}
 */
export function newRequestId() {
	return (
		globalThis.crypto?.randomUUID?.() ||
		`req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
	)
}
