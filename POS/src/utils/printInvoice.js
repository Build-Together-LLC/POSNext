import { call } from "@/utils/apiWrapper";
import { logger } from "@/utils/logger";
import { isOffline } from "@/utils/offline";

const log = logger.create("PrintInvoice");

export function openDraftPrintWindow() {
	const printWindow = window.open("", "_blank", "width=800,height=600");
	if (!printWindow) return null;

	printWindow.document.write(
		"<html><body style='font-family:sans-serif;padding:24px;color:#555'>Preparing draft…</body></html>"
	);
	printWindow.document.close();
	return printWindow;
}

async function printDraftDocument(printWindow, html, title) {
	if (printWindow.closed) return false;
	const doc = printWindow.document;
	doc.open();
	doc.write(html);
	doc.close();
	doc.title = title;
	printWindow.focus();

	if (doc.readyState !== "complete") {
		await new Promise((resolve) => printWindow.addEventListener("load", resolve, { once: true }));
	}
	await doc.fonts?.ready;
	if (printWindow.closed) return false;
	await new Promise((resolve) =>
		printWindow.requestAnimationFrame(() => printWindow.requestAnimationFrame(resolve))
	);
	if (printWindow.closed) return false;

	printWindow.print();
	return true;
}

/**
 * bt-autorider merge: draft receipts can use the POS Profile print format,
 * matching Autorider's POS print flow instead of always using the client fallback.
 *
 * Print a draft receipt using the POS Profile print format when configured.
 * Renders a transient Sales Invoice so GST/taxes/totals are real. Falls back to the
 * client-side receipt when offline or on error.
 * @param {Object} invoiceData - Draft data (customer, company, pos_profile, items)
 */
export async function printDraftReceipt(invoiceData, printWindow = openDraftPrintWindow()) {
	if (!printWindow) {
		log.error("Failed to open print window");
		return false;
	}
	if (isOffline()) {
		return printInvoiceCustom(invoiceData, printWindow);
	}

	try {
		const resolved = await resolvePrintFormat(invoiceData);
		const customer = invoiceData.customer?.name || invoiceData.customer;
		const customerName =
			invoiceData.customer_name ||
			invoiceData.customer?.customer_name ||
			(typeof customer === "string" ? customer : "") ||
			"";
		const payload = {
			name: invoiceData.name,
			company: invoiceData.company,
			pos_profile: invoiceData.pos_profile,
			print_format: resolved.printFormat,
			letterhead: resolved.letterhead,
			customer: typeof customer === "string" ? customer : "",
			customer_name: customerName,
			items: (invoiceData.items || []).map((item) => ({
				item_code: item.item_code,
				qty: item.quantity ?? item.qty ?? 0,
				rate: item.rate,
				price_list_rate: item.price_list_rate ?? item.rate,
				uom: item.uom,
				warehouse: item.warehouse,
				discount_amount: item.discount_amount || 0,
				discount_percentage: item.discount_percentage || 0,
			})),
		};

		let html = await call("pos_next.api.invoices.render_draft_receipt", {
			invoice_data: JSON.stringify(payload),
		});

		if (typeof html !== "string") throw new Error("Invalid draft print response");
		const body = new DOMParser().parseFromString(html, "text/html").body;
		body.querySelectorAll("script, style").forEach((node) => node.remove());
		if (!body.textContent.trim() && !body.querySelector("img, svg")) {
			throw new Error("The draft print format returned no content");
		}

		// get_print returns relative /assets CSS links; add <base> so they resolve
		// in this blank window and the print stylesheet loads (matches /printview).
		const baseTag = `<base href="${window.location.origin}/">`;
		html = html.includes("<head>")
			? html.replace("<head>", `<head>${baseTag}`)
			: baseTag + html;

		return await printDraftDocument(printWindow, html, invoiceData.name || "DRAFT");
	} catch (error) {
		log.warn("Server draft render failed, using client fallback:", error);
		return printInvoiceCustom(invoiceData, printWindow);
	}
}

/**
 * Print invoice using Frappe's print format system
 * @param {Object} invoiceData - The invoice document data
 * @param {string} printFormat - The print format name (optional)
 * @param {string} letterhead - The letterhead name (optional)
 * @note Callers should resolve the POS Profile's print format first (see resolvePrintFormat).
 *       "POS Next Receipt" is only the last-resort fallback when the profile has none.
 */
export async function printInvoice(invoiceData, printFormat = null, letterhead = null) {
	if (!invoiceData || !invoiceData.name) {
		throw new Error("Invalid invoice data");
	}

	try {
		const isDraft =
			invoiceData.is_draft ||
			invoiceData.docstatus === 0 ||
			invoiceData.status === "Draft" ||
			(invoiceData.name &&
				(invoiceData.name.startsWith("DRAFT") || invoiceData.name === "DRAFT"));

		const doctype = invoiceData.doctype || "Sales Invoice";
		const format = printFormat || (isDraft ? "POS Next Draft Receipt" : "POS Next Receipt");

		// Build PDF print URL
		const params = new URLSearchParams({
			doctype: doctype,
			name: invoiceData.name,
			format: format,
			no_letterhead: letterhead ? 0 : 1,
			_lang: "en",
			trigger_print: 1,
			_t: Date.now(), // Cache buster to force fresh print format
		});

		if (letterhead) {
			params.append("letterhead", letterhead);
		}

		// Open PDF in new window - browser will handle print dialog
		const printUrl = `/printview?${params.toString()}`;
		const printWindow = window.open(printUrl, "_blank", "width=800,height=600");

		if (!printWindow) {
			throw new Error(
				"Failed to open print window. Please check your popup blocker settings."
			);
		}

		return true;
	} catch (error) {
		log.error("Error printing with Frappe print format:", error);
		// Fallback to custom print format
		return printInvoiceCustom(invoiceData);
	}
}

/**
 * Generates and prints a custom POS receipt using a thermal printer layout.
 *
 * This fallback printer is used when Frappe's standard print format is unavailable.
 * The receipt is optimized for 80mm thermal printers with clean, readable formatting.
 *
 * Receipt Structure:
 * - Header: Company name and invoice type
 * - Info: Invoice number, date, customer, payment status
 * - Items: Each item shows quantity × original price = subtotal
 * - Discounts: Displayed as separate line items with negative amounts
 * - Totals: Subtotal, tax, and grand total
 * - Payments: Payment methods and amounts, change, outstanding balance
 * - Footer: Thank you message and branding
 *
 * @param {Object} invoiceData - The invoice document data from ERPNext
 * @param {string} invoiceData.name - Invoice number
 * @param {string} invoiceData.company - Company name
 * @param {Array} invoiceData.items - Invoice line items
 * @param {Array} invoiceData.payments - Payment records
 * @param {number} invoiceData.grand_total - Invoice total amount
 */
export function printInvoiceCustom(invoiceData, draftWindow = null) {
	if (!invoiceData) {
		return false
	}

	const isDraft =
		invoiceData.is_draft ||
		invoiceData.docstatus === 0 ||
		invoiceData.status === "Draft" ||
		(invoiceData.name &&
			(invoiceData.name.startsWith("DRAFT") || invoiceData.name === "DRAFT"));

	if (isDraft) {
		const printWindow = draftWindow || openDraftPrintWindow();
		if (!printWindow) {
			log.error("Failed to open print window");
			return false;
		}

		const customerName = invoiceData.customer_name || invoiceData.customer || "";
		const addressDisplay =
			invoiceData.address_display ||
			invoiceData.customer_address ||
			invoiceData.address ||
			"";
		const customerPhone =
			invoiceData.phone || invoiceData.contact_phone || invoiceData.mobile_no || "";
		const customerGstin = invoiceData.tax_id || invoiceData.gstin || "";
		const invoiceNo = invoiceData.name || "DRAFT";
		const invoiceDate = invoiceData.posting_date
			? invoiceData.posting_date.length > 10
				? invoiceData.posting_date.substring(0, 10)
				: invoiceData.posting_date
			: new Date().toISOString().substring(0, 10);

		const savedAt = new Date(invoiceData.posting_date || Date.now());
		const stamp = Number.isNaN(savedAt.getTime()) ? new Date() : savedAt;
		const pad = (value) => String(value).padStart(2, "0");
		const draftHeading = [
			"DRAFT",
			customerName,
			`${pad(stamp.getDate())}-${pad(stamp.getMonth() + 1)}-${stamp.getFullYear()} ${pad(
				stamp.getHours()
			)}:${pad(stamp.getMinutes())}:${pad(stamp.getSeconds())}`,
		]
			.filter(Boolean)
			.join(" - ");

		const sortedItems = [...(invoiceData.items || [])].sort((a, b) =>
			(a.item_name || "").localeCompare(b.item_name || "")
		);

		const groupedItems = {};
		for (const item of sortedItems) {
			const brand = item.brand || item.parent_brand || "";
			if (!groupedItems[brand]) {
				groupedItems[brand] = [];
			}
			groupedItems[brand].push(item);
		}

		const showRack = sortedItems.some((item) => item.custom_rack_identifier);

		let serialCount = 0;
		let itemRowsHtml = "";

		const brandKeys = Object.keys(groupedItems).sort();
		brandKeys.forEach((brand, brandIndex) => {
			const itemsInBrand = groupedItems[brand];
			const brandBorder = brandIndex > 0 ? "border-top:1px solid #ccc;" : "";
			itemRowsHtml += `<div class="brand">${brand}</div>`;
			for (const item of itemsInBrand) {
				serialCount++;
				const rawQty =
					item.quantity !== undefined
						? item.quantity
						: item.qty !== undefined
						? item.qty
						: 0;
				const qtyDisplay = rawQty % 1 !== 0 ? rawQty : Math.floor(rawQty);
				const itemPrice = item.price_list_rate || item.custom_mrp || item.rate || "";
				const nm = item.item_name || "";

				itemRowsHtml += `
				<div class="itm">
				<table class="r1"><tr>
					<td class="a0"><span class="sn">(${serialCount})</span></td><td class="a1">${nm}</td><td class="a2">${
					item.item_code || ""
				}</td>
				</tr></table>
				<table class="r2"><tr>
					<td class="a0">${qtyDisplay}</td><td class="b2">${itemPrice}</td><td class="b3">${
					showRack ? item.custom_rack_identifier || "" : ""
				}</td><td class="b4"></td>
				</tr></table>
				</div>
				`;
			}
		});

		const printContent = `<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>${invoiceNo}</title>
    <style>
        .print-format td,
        .print-format th {
            padding: 1px !important;
            color: black !important;
            border: none !important;
        }

        table,
        th,
        td {
            margin-top: 2px;
        }

        .hr-bold {
            border: 0;
            border-top: 2px solid black;
            margin: 4px 0;
        }

        .hr-light {
            border: 0;
            border-top: 1px solid #999;
            margin: 3px 0;
        }

        .center-text {
            text-align: center;
        }

        .r1, .r2 {
            width: 100%; table-layout: fixed; border-collapse: collapse;
            font-size: 9.5px; line-height: 1.2; margin: 0;
        }
        .r1 td, .r2 td { vertical-align: top; white-space: normal; word-wrap: break-word; overflow-wrap: break-word; word-break: normal; }
        .r1 td.a0, .r2 td.a0 { width: 8%; white-space: nowrap; }
        .r2 td.a0 { text-indent: 22px; overflow: visible; }
        .r1 td.a1 { width: 44%; text-align: center; padding: 0 2px; }
        .r1 td.a2 { width: 48%; }
        
        .r2 td.b2 { width: 44%; text-align: center; }
        .r2 td.b3 { width: 26%; }
        .r2 td.b4 { width: 22%; }
        .hd td { font-size: 8.5px; white-space: nowrap; }
        .sn { font-size: 7.5px; vertical-align: super; }
        .itm { margin-bottom: 5px; }
        .brand { font-size: 9px; margin: 3px 0 1px; font-weight: bold; }
    </style>
</head>
<body>

<div id="header-html" class="visible-pdf">
    <p></p>
</div>

<div id="footer-html" class="visible-pdf">
    <p class="text-center small page-number visible-pdf">
        Page <span class="page"></span> of
        <span class="topage"></span>
    </p>
</div>

<table border="0" cellpadding="4" cellspacing="0" style="font-size:12px; width:100%; word-wrap:break-word; overflow-x:scroll;">
    <tr>
        <td width="65%" style="vertical-align:top;">
            <b style="font-size:15px;">${customerName}</b>
            <p style="font-size:13px; margin:2px 0 0 0;">
                ${addressDisplay}
                ${customerPhone ? `Phone: ${customerPhone}<br>` : ""}
                ${customerGstin ? `GSTIN: ${customerGstin}` : ""}
            </p>
        </td>
        <td width="35%" style="text-align:right; vertical-align:top;">
            <b style="font-size:14px;">Invoice No: &nbsp;${invoiceNo}</b>
            <br>
            <b style="font-size:14px;">Date : &nbsp;${invoiceDate}</b>
        </td>
    </tr>
</table>

<hr class="hr-bold">

<div class="text-center" style="margin-top:5px; margin-bottom:5px; text-align: center;">
    <h4 style="margin:0px; font-size:16px;">${draftHeading}</h4>
</div>

<hr class="hr-bold">

<table class="r1 hd"><tr>
    <td class="a0">S No.</td><td class="a1">Item Name</td><td class="a2">Item Code</td>
</tr></table>
<table class="r2 hd"><tr>
    <td class="a0">QTY</td><td class="b2">MRP</td><td class="b3">${
		showRack ? "Rack" : ""
	}</td><td class="b4"></td>
</tr></table>

<hr class="hr-bold">

${itemRowsHtml}

<hr class="hr-bold">

</body>
</html>`;

		return printDraftDocument(printWindow, printContent, invoiceNo);
	}

	// Open print window with receipt size dimensions (80mm ≈ 302px at 96 DPI)
	const printWindow = window.open("", "_blank", "width=350,height=600");

	const printContent = `
		<!DOCTYPE html>
		<html>
		<head>
			<meta charset="UTF-8">
			<title>${__("Invoice - {0}", [invoiceData.name])}</title>
			<style>
				* {
					margin: 0;
					padding: 0;
					box-sizing: border-box;
				}

				body {
					font-family: 'Courier New', monospace;
					padding: 10px;
					width: 80mm;
					margin: 0;
					max-width: 80mm;
					font-weight: bold;
					color: black;
					-webkit-print-color-adjust: exact !important;
					print-color-adjust: exact !important;
				}

				.receipt {
					width: 100%;
				}

				.header {
					text-align: center;
					margin-bottom: 20px;
					border-bottom: 2px dashed #000;
					padding-bottom: 10px;
				}

				.company-name {
					font-size: 18px;
					font-weight: bold;
					margin-bottom: 5px;
				}

				.invoice-info {
					margin-bottom: 15px;
					font-size: 12px;
				}

				.invoice-info div {
					display: flex;
					justify-content: space-between;
					margin-bottom: 3px;
				}

				.partial-status {
					color: #000;
					font-weight: bold;
					margin-bottom: 5px;
				}

				.items-table {
					width: 100%;
					margin-bottom: 15px;
					border-top: 1px dashed #000;
					border-bottom: 1px dashed #000;
					padding: 10px 0;
				}

				.item-row {
					margin-bottom: 10px;
					font-size: 12px;
				}

				.item-name {
					font-weight: bold;
					margin-bottom: 3px;
				}

				.item-details {
					display: flex;
					justify-content: space-between;
					font-size: 11px;
					color: #000;
				}

				.item-discount {
					display: flex;
					justify-content: space-between;
					font-size: 10px;
					color: #000;
					margin-top: 2px;
				}

				.item-serials {
					font-size: 9px;
					color: #000;
					margin-top: 3px;
					padding: 3px 5px;
					background-color: #fff;
					border: 1px dashed #000;
					border-radius: 2px;
				}

				.item-serials-label {
					font-weight: bold;
					margin-bottom: 2px;
				}

				.item-serials-list {
					word-break: break-all;
				}

				.totals {
					margin-top: 15px;
					border-top: 1px dashed #000;
					padding-top: 10px;
				}

				.total-row {
					display: flex;
					justify-content: space-between;
					margin-bottom: 5px;
					font-size: 12px;
				}

				.grand-total {
					font-size: 16px;
					font-weight: bold;
					border-top: 2px solid #000;
					padding-top: 10px;
					margin-top: 10px;
				}

				.payments {
					margin-top: 15px;
					border-top: 1px dashed #000;
					padding-top: 10px;
				}

				.payment-row {
					display: flex;
					justify-content: space-between;
					margin-bottom: 3px;
					font-size: 11px;
				}

				.total-paid {
					font-weight: bold;
					border-top: 1px solid #000;
					padding-top: 5px;
					margin-top: 5px;
				}

				.outstanding-row {
					display: flex;
					justify-content: space-between;
					font-size: 13px;
					font-weight: bold;
					color: #000;
					background-color: #fff;
					border: 1px solid #000;
					padding: 8px;
					margin-top: 8px;
					border-radius: 4px;
				}

				.footer {
					text-align: center;
					margin-top: 20px;
					padding-top: 10px;
					border-top: 2px dashed #000;
					font-size: 11px;
				}

				@media print {
					@page {
						size: 80mm auto;
						margin: 0;
					}

					body {
						width: 80mm;
						padding: 5mm;
						margin: 0;
						-webkit-print-color-adjust: exact !important;
						print-color-adjust: exact !important;
					}

					.no-print {
						display: none;
					}
				}
			</style>
		</head>
		<body>
			<div class="receipt">
				<!-- Header -->
				<div class="header">
					${
						invoiceData.is_draft
							? `
					<div style="color: #ef4444; font-size: 18px; font-weight: 800; margin-bottom: 8px; text-transform: uppercase; text-align: center; border: 2px solid #ef4444; padding: 4px; border-radius: 4px; -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important;">
						${__("DRAFT")}
					</div>
					`
							: ""
					}
					<div class="company-name">${invoiceData.company || "POS Next"}</div>
					<div style="font-size: 12px;">${__("TAX INVOICE")}</div>
				</div>

				<!-- Invoice Info -->
				<div class="invoice-info">
					<div>
						<span>${__("Invoice #:")}</span>
						<span><strong>${invoiceData.name}</strong></span>
					</div>
					<div>
						<span>${__("Date:")}</span>
						<span>${new Date(invoiceData.posting_date || Date.now()).toLocaleString()}</span>
					</div>
					${
						invoiceData.customer_name
							? `
					<div>
						<span>${__("Customer:")}</span>
						<span>${invoiceData.customer_name}</span>
					</div>
					`
							: ""
					}
					${
						invoiceData.status === "Partly Paid" ||
						(invoiceData.outstanding_amount &&
							invoiceData.outstanding_amount > 0 &&
							invoiceData.outstanding_amount < invoiceData.grand_total)
							? `
					<div class="partial-status">
						<span>${__("Status:")}</span>
						<span>${__("PARTIAL PAYMENT")}</span>
					</div>
					`
							: ""
					}
				</div>

				<!-- Items -->
				<div class="items-table">
					${invoiceData.items
						.map((item) => {
							// Determine if item has promotional pricing
							const hasItemDiscount =
								(item.discount_percentage &&
									Number.parseFloat(item.discount_percentage) > 0) ||
								(item.discount_amount &&
									Number.parseFloat(item.discount_amount) > 0);
							const isFree = item.is_free_item;
							const qty = item.quantity || item.qty;

							// Display original list price for transparency
							const displayRate = item.price_list_rate || item.rate;
							// Calculate subtotal before any price reductions
							const subtotal = qty * displayRate;

							return `
						<div class="item-row">
							<div class="item-name">
								${item.item_name || item.item_code} ${isFree ? __("(FREE)") : ""}
							</div>
							<div class="item-details">
								<span>${qty} × ${formatCurrency(displayRate)}</span>
								<span><strong>${formatCurrency(subtotal)}</strong></span>
							</div>
							${
								hasItemDiscount
									? `
							<div class="item-discount">
								<span>Discount ${
									item.discount_percentage
										? `(${Number(item.discount_percentage).toFixed(2)}%)`
										: ""
								}</span>
								<span>-${formatCurrency(item.discount_amount || 0)}</span>
							</div>
							`
									: ""
							}
							${
								item.serial_no
									? `
							<div class="item-serials">
								<div class="item-serials-label">${__("Serial No:")}</div>
								<div class="item-serials-list">${item.serial_no.replace(/\n/g, ", ")}</div>
							</div>
							`
									: ""
							}
						</div>
						`;
						})
						.join("")}
				</div>

				<!-- Totals -->
				<div class="totals">
					${
						invoiceData.total_taxes_and_charges &&
						invoiceData.total_taxes_and_charges > 0
							? `
					<div class="total-row">
						<span>${__("Subtotal:")}</span>
						<span>${formatCurrency(
							(invoiceData.grand_total || 0) -
								(invoiceData.total_taxes_and_charges || 0)
						)}</span>
					</div>
					<div class="total-row">
						<span>${__("Tax:")}</span>
						<span>${formatCurrency(invoiceData.total_taxes_and_charges)}</span>
					</div>
					`
							: ""
					}
					${
						invoiceData.discount_amount
							? `
					<div class="total-row" style="color: #28a745;">
						<span>Additional Discount${
							invoiceData.additional_discount_percentage
								? ` (${Number(invoiceData.additional_discount_percentage).toFixed(
										1
								  )}%)`
								: ""
						}:</span>
						<span>-${formatCurrency(Math.abs(invoiceData.discount_amount))}</span>
					</div>
					`
							: ""
					}
					<div class="total-row grand-total">
						<span>${__("TOTAL:")}</span>
						<span>${formatCurrency(invoiceData.grand_total)}</span>
					</div>
				</div>

				<!-- Payments -->
				${
					invoiceData.payments && invoiceData.payments.length > 0
						? `
				<div class="payments">
					<div style="font-weight: bold; margin-bottom: 5px; font-size: 12px;">Payments:</div>
					${invoiceData.payments
						.map(
							(payment) => `
						<div class="payment-row">
							<span>${payment.mode_of_payment}:</span>
							<span>${formatCurrency(payment.amount)}</span>
						</div>
					`
						)
						.join("")}
					<div class="payment-row total-paid">
						<span>${__("Total Paid:")}</span>
						<span>${formatCurrency(invoiceData.paid_amount || 0)}</span>
					</div>
					${
						invoiceData.change_amount && invoiceData.change_amount > 0
							? `
					<div class="payment-row" style="font-weight: bold; margin-top: 5px;">
						<span>${__("Change:")}</span>
						<span>${formatCurrency(invoiceData.change_amount)}</span>
					</div>
					`
							: ""
					}
					${
						invoiceData.outstanding_amount && invoiceData.outstanding_amount > 0
							? `
					<div class="outstanding-row">
						<span>${__("BALANCE DUE:")}</span>
						<span>${formatCurrency(invoiceData.outstanding_amount)}</span>
					</div>
					`
							: ""
					}
				</div>
				`
						: ""
				}

				<!-- Footer -->
				<div class="footer">
					<div style="margin-bottom: 5px;">${__("Thank you for your business!")}</div>
					<div style="font-size: 10px;">Powered by <a href="https://nexus.brainwise.me" target="_blank" style="color: #3b82f6; text-decoration: none; font-weight: 600;">BrainWise</a></div>
				</div>
			</div>

			<div class="no-print" style="text-align: center; margin-top: 20px;">
				<button onclick="window.print()" style="padding: 10px 20px; font-size: 14px; cursor: pointer;">
					${__("Print Receipt")}
				</button>
				<button onclick="window.close()" style="padding: 10px 20px; font-size: 14px; cursor: pointer; margin-left: 10px;">
					${__("Close")}
				</button>
			</div>
		</body>
		</html>
	`;

	printWindow.document.write(printContent);
	printWindow.document.close();

	setTimeout(() => {
		printWindow.focus();
		printWindow.print();
	}, 250);
	return true;
}

function formatCurrency(amount) {
	return Number.parseFloat(amount || 0).toFixed(2);
}

function isDraftInvoice(invoiceDoc) {
	return Boolean(
		invoiceDoc.is_draft ||
			invoiceDoc.docstatus === 0 ||
			invoiceDoc.status === "Draft" ||
			(invoiceDoc.name &&
				(invoiceDoc.name.startsWith("DRAFT") || invoiceDoc.name === "DRAFT"))
	);
}

/**
 * Resolve the POS Profile name for an invoice.
 * Invoice-list rows (Invoice Management / History) may not carry pos_profile,
 * so fall back to reading it off the stored invoice.
 */
async function resolvePosProfileName(invoiceDoc) {
	if (invoiceDoc.pos_profile) {
		return invoiceDoc.pos_profile;
	}

	if (!invoiceDoc.name) {
		return null;
	}

	try {
		const result = await call("frappe.client.get_value", {
			doctype: "Sales Invoice",
			filters: { name: invoiceDoc.name },
			fieldname: "pos_profile",
		});
		return result?.pos_profile || null;
	} catch (error) {
		log.warn("Could not resolve POS Profile for invoice:", error);
		return null;
	}
}

/**
 * Resolve the print format and letterhead for an invoice.
 * Uses the POS Profile print format, falling back to the draft receipt for draft invoices
 * and the standard POS receipt for submitted invoices.
 */
export async function resolvePrintFormat(invoiceDoc, printFormat = null, letterhead = null) {
	let resolvedFormat = printFormat;
	let resolvedLetterhead = letterhead;

	if (!resolvedFormat) {
		const posProfileName = await resolvePosProfileName(invoiceDoc);

		if (posProfileName) {
			try {
				const posProfileDoc = await call("frappe.client.get", {
					doctype: "POS Profile",
					name: posProfileName,
				});

				if (posProfileDoc) {
					resolvedFormat = posProfileDoc.print_format;
					resolvedLetterhead = resolvedLetterhead || posProfileDoc.letter_head;
				}
			} catch (error) {
				log.warn("Could not fetch POS Profile print settings:", error);
			}
		}
	}

	return {
		printFormat: resolvedFormat || (isDraftInvoice(invoiceDoc) ? "POS Next Draft Receipt" : "POS Next Receipt"),
		letterhead: resolvedLetterhead,
	};
}

/**
 * Print an invoice document, resolving the POS Profile print format when none is given.
 * @param {Object} invoiceDoc - Full invoice document (with items)
 */
export async function printInvoiceWithProfileFormat(
	invoiceDoc,
	printFormat = null,
	letterhead = null
) {
	const resolved = await resolvePrintFormat(invoiceDoc, printFormat, letterhead);
	return await printInvoice(invoiceDoc, resolved.printFormat, resolved.letterhead);
}

/**
 * Print invoice by name, fetching print format from POS Profile
 * @param {string} invoiceName - The name of the invoice to print
 * @param {string} printFormat - Optional print format override
 * @param {string} letterhead - Optional letterhead override
 */
export async function printInvoiceByName(invoiceName, printFormat = null, letterhead = null) {
	try {
		// Fetch the invoice document using proper POS API endpoint
		const invoiceDoc = await call("pos_next.api.invoices.get_invoice", {
			invoice_name: invoiceName,
		});

		if (!invoiceDoc) {
			throw new Error("Invoice not found");
		}

		return await printInvoiceWithProfileFormat(invoiceDoc, printFormat, letterhead);
	} catch (error) {
		log.error("Error fetching invoice for print:", error);
		throw error;
	}
}

/**
 * Mark an invoice as printed on the server ("Is Doc Printed" = "Yes").
 * Called only after a successful print operation.
 * @param {string} invoiceName - The name of the invoice
 * @returns {Promise<{success: boolean, error?: any, [key: string]: any}>}
 */
export async function markInvoicePrinted(invoiceName) {
	if (!invoiceName) return { success: false, error: "Invoice name is required" };
	try {
		const res = await call("pos_next.api.invoices.mark_invoice_printed", {
			invoice_name: invoiceName,
		});
		const result = res?.message ?? res;
		if (result && (result.success === true || result.is_doc_printed === "Yes")) {
			return { success: true, ...result };
		}
		return { success: false, error: result?.error || "Failed to mark invoice as printed" };
	} catch (error) {
		log.warn("Failed to mark invoice as printed on server:", error);
		return { success: false, error: error?.message || error };
	}
}

/**
 * Mark a draft invoice as printed on the server and/or in local storage.
 * Called only after a successful draft print operation.
 * @param {Object|string} draft - The draft object or draft ID
 * @returns {Promise<{success: boolean, is_draft_printed: string, draft_print_count: number, [key: string]: any}>}
 */
export async function markDraftPrinted(draft) {
	if (!draft) return { success: false, error: "Draft is required" };
	const draftId = typeof draft === "string" ? draft : draft.draft_id || draft.name;
	const invoiceName =
		typeof draft === "object"
			? draft.invoice_name || (draft.server_draft ? draft.draft_id : null)
			: null;

	let serverResult = null;
	if (invoiceName) {
		try {
			const res = await call("pos_next.api.invoices.mark_draft_printed", {
				invoice_name: invoiceName,
				draft_id: draftId,
			});
			serverResult = res?.message ?? res;
			if (!serverResult || serverResult.success === false) {
				return {
					success: false,
					error: serverResult?.error || "Failed to mark draft as printed on server",
				};
			}
		} catch (error) {
			log.warn("Failed to mark draft as printed on server:", error);
			return { success: false, error: error?.message || error };
		}
	}

	const newCount =
		serverResult?.draft_print_count ||
		(typeof draft === "object" && draft.draft_print_count
			? draft.draft_print_count + 1
			: 1);

	// Update in-memory draft object if provided
	if (typeof draft === "object") {
		draft.is_draft_printed = "Yes";
		draft.draft_print_count = newCount;
	}

	// Update local draft in IndexedDB if available
	try {
		const { updateDraft, getDraftById } = await import("@/utils/draftManager");
		const existing = await getDraftById(draftId).catch(() => null);
		if (existing) {
			const count = (existing.draft_print_count || 0) + 1;
			await updateDraft(draftId, {
				is_draft_printed: "Yes",
				draft_print_count: count,
			}).catch(() => {});
			if (typeof draft === "object") {
				draft.draft_print_count = count;
			}
		}
	} catch (e) {
		// Ignore local draft update errors in non-browser or mock environments
	}

	return {
		success: true,
		is_draft_printed: "Yes",
		draft_print_count:
			(typeof draft === "object" ? draft.draft_print_count : newCount) || newCount,
	};
}
