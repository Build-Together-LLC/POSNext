"""Single-editor lock for POS documents.

PosNext runs as a standalone app at /pos, outside the desk, so a desk-side form lock never loads
here and two cashiers can open the same document at once. The claim lives in the cache with a short
TTL and is refreshed by every write, so a session that dies — browser closed, network gone, till
switched off — frees the document on its own within TTL seconds instead of leaving it stuck.

The guard runs on the write endpoints rather than only in the browser, so a second user is stopped
even when their client never claimed: an offline tab flushing its queue, a stale screen, or a direct
API call.
"""

import json

import frappe
from frappe import _
from frappe.utils import get_fullname

# Seconds a claim survives without a refresh. Every write renews it, so a lock only lapses once the
# holder has genuinely stopped working on the document.
LOCK_TTL = 60

KEY_PREFIX = "posnext_edit_lock"


def _key(doctype: str, name: str) -> bytes:
	return frappe.cache.make_key(f"{KEY_PREFIX}:{doctype}:{name}")


def _set_invoice_lock_field(name: str, locked: bool) -> None:
	"""Mirror the claim for Desk users. Redis remains the source of truth."""
	if frappe.db.has_column("Sales Invoice", "posa_is_locked"):
		frappe.db.set_value("Sales Invoice", name, "posa_is_locked", int(locked), update_modified=False)


def _holder(doctype: str, name: str) -> dict | None:
	try:
		raw = frappe.cache.get(_key(doctype, name))
		return json.loads(raw) if raw else None
	except Exception:
		# Draft listing is still available during a cache outage.
		return None


def _claim(doctype: str, name: str) -> dict | None:
	"""Set or renew the claim atomically. Return the other holder if it is taken."""
	user = frappe.session.user
	owner = json.dumps({"user": user, "full_name": get_fullname(user)})
	other = frappe.cache.eval(
		"""
		local current = redis.call('GET', KEYS[1])
		if current and cjson.decode(current).user ~= ARGV[1] then
			return current
		end
		redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
		return false
		""",
		1, _key(doctype, name), user, owner, LOCK_TTL,
	)
	return json.loads(other) if other else None


def _locked_message(holder: dict) -> str:
	holder_name = holder.get("full_name") or holder.get("user") or _("another user")
	return _("This draft is currently being edited by {0}. Please try again later.").format(holder_name)


def guard(doctype: str, name: str) -> None:
	"""Refuse a write while another user holds the invoice."""
	holder = _claim(doctype, name)
	if holder:
		frappe.throw(_locked_message(holder), title=_("Draft Locked"))


def _can_claim(doctype: str, name: str) -> bool:
	if doctype == "Sales Invoice" and frappe.db.exists(
		doctype, {"name": name, "is_pos": 1, "docstatus": 0}
	):
		from pos_next.api.invoices import _get_pos_draft_doc

		_get_pos_draft_doc(name)
		return True

	return frappe.has_permission(doctype, "read", doc=name)


@frappe.whitelist(methods=["POST"])
def claim(doctype: str, name: str) -> dict:
	"""Take or renew a claim for an invoice the caller can open."""
	if not (doctype and name):
		return {"ok": False, "locked": False, "reason": "missing-arguments"}

	if not _can_claim(doctype, name):
		return {"ok": False, "locked": False, "reason": "no-permission"}

	holder = _claim(doctype, name)
	if holder:
		return {
			"ok": True,
			"locked": True,
			"user": holder.get("user"),
			"full_name": holder.get("full_name"),
			"message": _locked_message(holder),
		}

	if doctype == "Sales Invoice":
		_set_invoice_lock_field(name, True)

	return {"ok": True, "locked": False, "user": frappe.session.user}


@frappe.whitelist(methods=["POST"])
def release(doctype: str, name: str) -> dict:
	"""Give up the claim only if it is still held by the current user."""
	if not (doctype and name):
		return {"ok": False, "released": False, "reason": "missing-arguments"}

	released = frappe.cache.eval(
		"""
		local current = redis.call('GET', KEYS[1])
		if not current or cjson.decode(current).user ~= ARGV[1] then
			return 0
		end
		return redis.call('DEL', KEYS[1])
		""",
		1, _key(doctype, name), frappe.session.user,
	)
	if released and doctype == "Sales Invoice":
		_set_invoice_lock_field(name, False)

	return {"ok": True, "released": bool(released)}


@frappe.whitelist()
def check_lock(doctype: str, name: str) -> dict:
	"""Check the lock status of a document without claiming it."""
	if not (doctype and name) or not _can_claim(doctype, name):
		return {"ok": False, "locked": False}

	holder = _holder(doctype, name)
	if holder:
		is_me = holder.get("user") == frappe.session.user
		return {
			"ok": True,
			"locked": True,
			"user": holder.get("user"),
			"full_name": holder.get("full_name"),
			"is_locked_by_me": is_me,
			"message": _locked_message(holder),
		}

	return {"ok": True, "locked": False, "is_locked_by_me": False}
