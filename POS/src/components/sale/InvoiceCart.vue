<!--
  InvoiceCart.vue - Shopping Cart Component for POS System

  ============================================================================
  OVERVIEW
  ============================================================================
  This component displays the shopping cart in the POS interface, including:
  - Customer selection/search with instant in-memory filtering
  - Cart items list with quantity controls, UOM selection, and pricing
  - Offers and coupon application buttons
  - Order totals (subtotal, discount, tax, grand total)
  - Checkout and Hold order actions
  - Quick action buttons when cart is empty

  ============================================================================
  COMPONENT STRUCTURE
  ============================================================================

  1. HEADER SECTION (Customer Selection)
     - Shows selected customer info with edit/remove options
     - Search input with instant filtering from cached customer list
     - Dropdown with search results and "Create New Customer" option
     - Works offline using cached customer data

  2. ACTION BUTTONS SECTION (Offers & Coupons)
     - "Offers" button - Shows available promotional offers
     - "Coupon" button - Apply coupon/gift card codes
     - Badge indicators show count of available/applied offers

  3. CART ITEMS SECTION
     - Scrollable list of cart items
     - Each item shows: thumbnail, name, badges (free/discount), price, quantity controls
     - Quantity controls: increment/decrement buttons + manual input
     - UOM (Unit of Measure) dropdown selector
     - Serial item support with edit dialog
     - Empty cart state with quick action buttons

  4. TOTALS SECTION
     - Total Quantity
     - Subtotal
     - Discount (highlighted when applied)
     - Tax
     - Grand Total (emphasized)

  5. ACTION BUTTONS
     - Checkout - Proceed to payment (with "Require Cart Item Review" on, unticked lines are removed after confirmation)
     - Hold - Save as draft order

  ============================================================================
  FEATURES
  ============================================================================

  - Offline Support: Customer search works offline using cached data
  - Instant Search: In-memory customer filtering for zero-latency results
  - Smart Quantity Steps: Automatically detects decimal precision for +/- buttons
  - UOM Conversion: Change units with automatic price recalculation
  - Serial Number Support: Special handling for serialized inventory items
  - Responsive Design: Adapts to mobile and desktop layouts
  - Touch Optimized: Large tap targets and touch feedback
  - RTL Support: Fully supports right-to-left languages

  ============================================================================
-->
<template>
	<div class="flex flex-col h-full bg-white">
		<div class="flex flex-wrap gap-2 px-2 py-1.5 text-xs">
			<button v-if="customer" type="button" @click="$emit('edit-customer', customer)">{{ __("Edit Customer") }}</button>
			<button v-if="allowPosExpense" type="button" @click="$emit('show-expense')">{{ __("Expense") }}</button>
			<button type="button" @click="$emit('show-shift-history')">{{ __("Shift History") }}</button>
			<button v-if="showReports" type="button" @click="$emit('show-reports')">{{ __("Reports") }}</button>
			<button v-if="trackOrderLoss" type="button" @click="$emit('record-unlisted')">{{ __("Record Unlisted Item") }}</button>
		</div>
		<!-- Editing Draft Banner -->
		<div
			v-if="currentDraftId"
			class="flex items-center justify-between px-3 py-2 bg-purple-50 border-b border-purple-200 text-xs shrink-0"
		>
			<div class="flex items-center gap-1.5 min-w-0 text-purple-900 font-medium truncate">
				<svg class="w-4 h-4 text-purple-600 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
					<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"/>
				</svg>
				<span class="truncate">{{ __('Editing Draft: {0}', [currentDraftId]) }}</span>
			</div>
			<button
				type="button"
				@click="$emit('close-draft')"
				class="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold text-purple-700 hover:text-red-700 bg-white hover:bg-red-50 border border-purple-200 hover:border-red-300 rounded shadow-sm transition-colors shrink-0"
				:title="__('Close this draft and release edit lock')"
			>
				<svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
					<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/>
				</svg>
				<span>{{ __('Close Draft') }}</span>
			</button>
		</div>

		<!-- Header with Customer -->
                <div class="px-2.5 py-2 border-b border-gray-200 bg-gray-50">
                        <!-- Inline Customer Search/Selection -->
                        <div ref="customerSearchContainer" class="relative">
                                <div v-if="customer" class="flex items-center justify-between bg-white border border-gray-200 rounded-xl p-2.5 shadow-sm">
                                        <div
                                                class="flex items-center gap-2 min-w-0 flex-1 cursor-pointer"
                                                @click.stop="editCustomer"
                                                :title="__('Click to change customer')"
                                        >
                                                <div class="w-8 h-8 bg-gradient-to-br from-blue-500 to-blue-600 rounded-full flex items-center justify-center flex-shrink-0 shadow-sm">
                                                        <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"/>
							</svg>
						</div>
						<div class="min-w-0 flex-1">
							<p class="text-xs font-semibold text-gray-900 truncate">
								{{ customer.customer_name || customer.name }}
							</p>
							<p v-if="customer.address || customer.primary_address || customer.customer_address" class="text-[10px] text-gray-500 truncate flex items-center gap-1 mt-0.5">
								<span class="flex-shrink-0">📍</span>
								<span class="truncate">{{ customer.address || customer.primary_address || customer.customer_address }}</span>
							</p>
							<p class="text-[10px] text-gray-500 truncate flex items-center gap-1.5 mt-0.5">
								<span v-if="customer.mobile_no">📱 {{ customer.mobile_no }}</span>
								<span v-if="customer.custom_vehicle_no">🚗 {{ customer.custom_vehicle_no }}</span>
							</p>
						</div>
					</div>
					<div class="flex items-center gap-1">
						<!-- Create New Customer Button -->
						<button
							type="button"
							@click="$emit('create-customer', '')"
							class="flex items-center justify-center w-8 h-8 bg-green-500 hover:bg-green-600 active:bg-green-700 rounded-lg text-white transition-colors shadow-sm hover:shadow touch-manipulation flex-shrink-0"
							:title="__('Create new customer')"
						>
							<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
								<path stroke-linecap="round" stroke-linejoin="round" d="M18 9v3m0 0v3m0-3h3m-3 0h-3m-2-5a4 4 0 11-8 0 4 4 0 018 0zM3 20a6 6 0 0112 0v1H3v-1z"/>
							</svg>
						</button>
						<!-- Remove Customer Button -->
						<button
							type="button"
							@click="removeCustomer"
							class="flex items-center justify-center w-8 h-8 text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-lg flex-shrink-0 transition-colors touch-manipulation"
							:title="__('Remove customer')"
						>
							<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2.5">
								<path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
							</svg>
						</button>
					</div>
				</div>
				<div v-else>
					<div class="flex gap-1.5">
						<!-- Search Input -->
						<div class="relative flex-1">
							<!-- Search Icon Prefix -->
							<div class="absolute inset-y-0 start-0 ps-3 flex items-center pointer-events-none">
								<svg v-if="customersLoaded" class="w-4 h-4 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
									<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"/>
								</svg>
								<div v-else class="animate-spin rounded-full h-3.5 w-3.5 border-b-2 border-blue-500"></div>
							</div>

							<!-- Native Input for Instant Search -->
							<input
								id="cart-customer-search"
								name="cart-customer-search"
								:value="customerSearch"
								@input="handleSearchInput"
								type="text"
								:placeholder="__('Search or add customer...')"
								class="w-full h-10 ps-9 pe-3 text-xs border border-gray-200 rounded-xl bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent shadow-sm transition-shadow"
								:disabled="!customersLoaded"
								@keydown="handleKeydown"
								:aria-label="__('Search customer in cart')"
							/>
						</div>

						<!-- Quick Create Customer Button -->
						<button
							type="button"
							@click="createNewCustomer"
							class="flex items-center justify-center w-10 h-10 bg-green-500 hover:bg-green-600 active:bg-green-700 rounded-xl text-white transition-colors shadow-sm hover:shadow touch-manipulation flex-shrink-0"
							:title="__('Create new customer')"
							:aria-label="__('Create new customer')"
						>
							<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
								<path stroke-linecap="round" stroke-linejoin="round" d="M18 9v3m0 0v3m0-3h3m-3 0h-3m-2-5a4 4 0 11-8 0 4 4 0 018 0zM3 20a6 6 0 0112 0v1H3v-1z"/>
							</svg>
						</button>
					</div>

					<!-- Customer Dropdown -->
					<div
						v-if="customerSearch.trim().length >= 2"
						class="absolute z-50 mt-0.5 w-full bg-white border border-gray-200 rounded-md shadow-lg max-h-48 overflow-hidden"
					>
						<!-- Customer Results -->
						<div v-if="customerResults.length > 0" class="max-h-48 overflow-y-auto">
							<button
								type="button"
								v-for="(cust, index) in customerResults"
								:key="cust.name"
								@click="selectCustomer(cust)"
								:class="[
									'w-full text-start px-2 py-1.5 flex items-center gap-1.5 border-b border-gray-100 last:border-0 transition-colors duration-75',
									index === selectedIndex ? 'bg-blue-100' : 'hover:bg-blue-50'
								]"
							>
								<div class="w-6 h-6 bg-blue-100 rounded-full flex items-center justify-center flex-shrink-0">
									<span class="text-[10px] font-bold text-blue-600">{{ getInitials(cust.customer_name) }}</span>
								</div>
								<div class="flex-1 min-w-0">
									<p class="text-[11px] font-semibold text-gray-900 truncate">{{ cust.customer_name }}</p>
									<p v-if="cust.address || cust.primary_address || cust.customer_address" class="text-[9.5px] text-gray-500 truncate flex items-center gap-1">
										<span class="flex-shrink-0">📍</span>
										<span class="truncate">{{ cust.address || cust.primary_address || cust.customer_address }}</span>
									</p>
									<div class="flex items-center gap-1.5">
										<span v-if="cust.mobile_no" class="text-[9px] text-gray-600">{{ cust.mobile_no }}</span>
										<span v-if="cust.custom_vehicle_no" class="text-[9px] text-gray-600">{{ cust.custom_vehicle_no }}</span>
									</div>
								</div>
							</button>
						</div>

						<!-- No Results + Create New Option -->
						<div v-else-if="customerSearch.trim().length >= 2">
							<div class="px-2 py-1.5 text-center text-[11px] font-medium text-gray-700 border-b border-gray-100">
								{{ __('No results for "{0}"', [customerSearch]) }}
							</div>
						</div>

						<!-- Create New Customer Option -->
						<button
							type="button"
							v-if="customerSearch.trim().length >= 2"
							@click="createNewCustomer"
							class="w-full text-start px-2 py-1.5 hover:bg-green-50 flex items-center gap-1.5 transition-colors border-t border-gray-200"
						>
							<div class="w-5 h-5 bg-green-100 rounded-full flex items-center justify-center flex-shrink-0">
								<svg class="w-3 h-3 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
									<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/>
								</svg>
							</div>
							<div class="flex-1">
								<p class="text-[11px] font-medium text-green-700">{{  __('Create New Customer') }}</p>
								<p class="text-[9px] text-green-600">"{{ customerSearch }}"</p>
							</div>
						</button>
                                        </div>
                                </div>
                        </div>
                </div>

                <!-- Action Buttons Section -->
                <div v-if="items.length > 0" class="px-2 py-2 border-b border-gray-200 bg-white">
                        <div class="flex items-center justify-between gap-2 mb-1.5">
                                <h2 class="text-xs font-bold text-gray-900 flex-shrink-0">{{ __('Cart Items') }}</h2>

                                <!-- Search within cart: instant in-memory filter by item code / name -->
                                <div class="relative flex-1 min-w-0 max-w-xs">
                                        <svg class="absolute start-2 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-gray-400 pointer-events-none" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
                                                <path stroke-linecap="round" stroke-linejoin="round" d="M21 21l-4.35-4.35M17 11a6 6 0 11-12 0 6 6 0 0112 0z"/>
                                        </svg>
                                        <input
                                                v-model="cartSearch"
                                                type="text"
                                                :placeholder="__('Search in cart by item code or name')"
                                                :aria-label="__('Search items in cart')"
                                                class="w-full ps-7 pe-7 py-1 text-[11px] border border-gray-300 rounded-lg focus:outline-none focus:ring-1 focus:ring-blue-400 focus:border-blue-400 bg-white"
                                        />
                                        <button
                                                v-if="cartSearch"
                                                type="button"
                                                @click="cartSearch = ''"
                                                class="absolute end-1.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 p-0.5 touch-manipulation"
                                                :aria-label="__('Clear cart search')"
                                                :title="__('Clear search')"
                                        >
                                                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
                                                        <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
                                                </svg>
                                        </button>
                                </div>

                                <button
                                        @click="$emit('clear-cart')"
                                        class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 transition-colors touch-manipulation"
                                        type="button"
                                        :title="__('Clear all items')"
                                >
                                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
                                                <path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V5a2 2 0 00-2-2h-2a2 2 0 00-2 2v2M4 7h16"/>
                                        </svg>
                                        <span>{{ __('Clear') }}</span>
                                </button>
                        </div>

                        <!-- Offers & Coupon Buttons -->
                        <div class="flex gap-2">
                                <!-- View All Offers Button -->
                                <button
                                        type="button"
                                        @click="$emit('show-offers')"
                                        class="relative flex-1 flex items-center justify-center gap-1.5 px-2.5 py-2 rounded-lg bg-gradient-to-r from-green-50 to-emerald-50 border border-green-200 hover:border-green-400 hover:from-green-100 hover:to-emerald-100 hover:shadow-sm transition-all min-w-0 touch-manipulation active:scale-[0.98]"
                                        :aria-label="__('View all available offers')"
                                >
                                        <svg class="w-3.5 h-3.5 text-green-600 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
                                                <path stroke-linecap="round" stroke-linejoin="round" d="M7 7h.01M7 3h5c.512 0 1.024.195 1.414.586l7 7a2 2 0 010 2.828l-7 7a2 2 0 01-2.828 0l-7-7A1.994 1.994 0 013 12V7a4 4 0 014-4z"/>
                                        </svg>
                                        <span class="text-[11px] font-bold text-green-700">{{ __('Offers') }}</span>
                                        <span
                                                v-if="appliedOfferCount > 0 || offersStore.autoEligibleCount > 0"
                                                class="bg-green-600 text-white text-[9px] font-bold rounded-full px-1.5 py-0.5 flex-shrink-0 min-w-[16px] text-center"
                                        >
                                                {{ appliedOfferCount > 0 ? appliedOfferCount : offersStore.autoEligibleCount }}
                                        </span>
                                </button>

                                <!-- Enter Coupon Code Button -->
                                <button
                                        type="button"
                                        @click="$emit('apply-coupon')"
                                        class="relative flex-1 flex items-center justify-center gap-1.5 px-2.5 py-2 rounded-lg bg-gradient-to-r from-purple-50 to-violet-50 border border-purple-200 hover:border-purple-400 hover:from-purple-100 hover:to-violet-100 hover:shadow-sm transition-all min-w-0 touch-manipulation active:scale-[0.98]"
                                        :aria-label="__('Apply coupon code')"
                                >
                                        <svg class="w-3.5 h-3.5 text-purple-600 flex-shrink-0" fill="currentColor" viewBox="0 0 20 20">
                                                <path fill-rule="evenodd" d="M4 2a2 2 0 00-2 2v11a3 3 0 106 0V4a2 2 0 00-2-2H4zm1 14a1 1 0 100-2 1 1 0 000 2zm5-1.757l4.9-4.9a2 2 0 000-2.828L13.485 5.1a2 2 0 00-2.828 0L10 5.757v8.486zM16 18H9.071l6-6H16a2 2 0 012 2v2a2 2 0 01-2 2z" clip-rule="evenodd"/>
                                        </svg>
                                        <span class="text-[11px] font-bold text-purple-700">{{ __('Coupon') }}</span>
                                        <span v-if="availableGiftCards.length > 0" class="bg-purple-600 text-white text-[9px] font-bold rounded-full px-1.5 py-0.5 flex-shrink-0 min-w-[16px] text-center">
                                                {{ availableGiftCards.length }}
                                        </span>
                                </button>
                        </div>

                        <!-- Review select-all bar (POS Setting "Require Cart Item Review"): tick all cart lines from the top -->
                        <div
                                v-if="requireCartItemReview && items.length > 0"
                                data-test="review-select-all-bar"
                                class="mt-2 flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg border text-[11px] font-semibold"
                                :class="allReviewed
                                        ? 'bg-green-50 border-green-200 text-green-700'
                                        : 'bg-amber-50 border-amber-200 text-amber-700'"
                        >
                                <button
                                        type="button"
                                        role="checkbox"
                                        data-test="review-select-all-top"
                                        :aria-checked="allReviewed ? 'true' : reviewedCount > 0 ? 'mixed' : 'false'"
                                        :aria-label="allReviewed ? __('Clear all review ticks') : __('Mark all items as reviewed')"
                                        @click="toggleAllReviewed"
                                        class="flex items-center gap-1.5 text-gray-700 hover:text-gray-900 touch-manipulation active:scale-95 transition-transform"
                                >
                                        <span
                                                class="flex items-center justify-center w-4 h-4 rounded border-2 transition-colors"
                                                :class="allReviewed
                                                        ? 'bg-green-600 border-green-600 text-white'
                                                        : reviewedCount > 0
                                                                ? 'bg-amber-500 border-amber-500 text-white'
                                                                : 'bg-white border-gray-300'"
                                        >
                                                <svg v-if="allReviewed" class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="3">
                                                        <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"/>
                                                </svg>
                                                <svg v-else-if="reviewedCount > 0" class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="3">
                                                        <path stroke-linecap="round" stroke-linejoin="round" d="M5 12h14"/>
                                                </svg>
                                        </span>
                                        <span class="font-semibold underline underline-offset-2">
                                                {{ allReviewed ? __('Clear all') : __('Select all') }}
                                        </span>
                                </button>
                                <span>{{ __('{0} of {1} items reviewed', [reviewedCount, items.length]) }}</span>
                        </div>
                </div>

		<!-- Cart Items -->
		<div class="flex-1 overflow-y-auto p-0.5 sm:p-1.5 bg-gray-50">
			<div v-if="items.length === 0" class="flex flex-col items-center justify-center h-full px-3 sm:px-4 py-6">
				<!-- Empty Cart Icon & Message -->
				<div class="w-14 h-14 sm:w-16 sm:h-16 bg-gray-100 rounded-full flex items-center justify-center mb-3">
					<svg
						class="h-7 w-7 sm:h-8 sm:w-8 text-gray-400"
						fill="none"
						stroke="currentColor"
						viewBox="0 0 24 24"
					>
						<path
							stroke-linecap="round"
							stroke-linejoin="round"
							stroke-width="2"
							d="M16 11V7a4 4 0 00-8 0v4M5 9h14l1 12H4L5 9z"
						/>
					</svg>
				</div>
				<p class="text-xs sm:text-sm font-semibold text-gray-900 mb-1">{{ __('Your cart is empty') }}</p>
				<p class="text-[10px] sm:text-xs text-gray-500 mb-5 sm:mb-6">
					{{ __('Select items to start or choose a quick action') }}
				</p>

				<!-- Quick Actions Grid -->
				<div class="grid grid-cols-2 gap-2 sm:gap-2.5 w-full max-w-lg">
					<!-- View Shift -->
					<button
						type="button"
						@click="$emit('view-shift')"
						class="flex flex-col items-center justify-center p-3 sm:p-4 bg-white border border-gray-200 rounded-lg hover:border-blue-300 hover:bg-blue-50 active:bg-blue-100 transition-colors shadow-sm hover:shadow touch-manipulation group"
						:title="__('View current shift details')"
					>
						<div class="w-9 h-9 sm:w-10 sm:h-10 bg-blue-50 rounded-full flex items-center justify-center mb-2 group-hover:bg-blue-100 transition-colors">
							<svg class="w-5 h-5 text-blue-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/>
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"/>
							</svg>
						</div>
						<span class="text-[11px] sm:text-xs font-semibold text-gray-700">{{ __('View Shift') }}</span>
					</button>

					<!-- Draft Invoices -->
					<button
						type="button"
						@click="$emit('show-drafts')"
						class="flex flex-col items-center justify-center p-3 sm:p-4 bg-white border border-gray-200 rounded-lg hover:border-purple-300 hover:bg-purple-50 active:bg-purple-100 transition-colors shadow-sm hover:shadow touch-manipulation group"
						:title="__('View draft invoices')"
					>
						<div class="w-9 h-9 sm:w-10 sm:h-10 bg-purple-50 rounded-full flex items-center justify-center mb-2 group-hover:bg-purple-100 transition-colors">
							<svg class="w-5 h-5 text-purple-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/>
							</svg>
						</div>
						<span class="text-[11px] sm:text-xs font-semibold text-gray-700">{{ __('Draft Invoices') }}</span>
					</button>

					<!-- Invoice History -->
					<button
						type="button"
						@click="$emit('show-history')"
						class="flex flex-col items-center justify-center p-3 sm:p-4 bg-white border border-gray-200 rounded-lg hover:border-gray-300 hover:bg-gray-50 active:bg-gray-100 transition-colors shadow-sm hover:shadow touch-manipulation group"
						:title="__('View invoice history')"
					>
						<div class="w-9 h-9 sm:w-10 sm:h-10 bg-gray-50 rounded-full flex items-center justify-center mb-2 group-hover:bg-gray-100 transition-colors">
							<svg class="w-5 h-5 text-gray-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"/>
							</svg>
						</div>
						<span class="text-[11px] sm:text-xs font-semibold text-gray-700">{{ __('Invoice History') }}</span>
					</button>

					<!-- Return Invoice -->
					<button
						type="button"
						@click="$emit('show-return')"
						class="flex flex-col items-center justify-center p-3 sm:p-4 bg-white border border-gray-200 rounded-lg hover:border-red-300 hover:bg-red-50 active:bg-red-100 transition-colors shadow-sm hover:shadow touch-manipulation group"
						:title="__('Process return invoice')"
					>
						<div class="w-9 h-9 sm:w-10 sm:h-10 bg-red-50 rounded-full flex items-center justify-center mb-2 group-hover:bg-red-100 transition-colors">
							<svg class="w-5 h-5 text-red-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 10h10a8 8 0 018 8v2M3 10l6 6m-6-6l6-6"/>
							</svg>
						</div>
						<span class="text-[11px] sm:text-xs font-semibold text-gray-700">{{ __('Return Invoice') }}</span>
					</button>

					<!-- Close Shift -->
					<button
						type="button"
						@click="$emit('close-shift')"
						class="flex flex-col items-center justify-center p-3 sm:p-4 bg-white border border-gray-200 rounded-lg hover:border-orange-300 hover:bg-orange-50 active:bg-orange-100 transition-colors shadow-sm hover:shadow touch-manipulation group"
						:title="__('Close current shift')"
					>
						<div class="w-9 h-9 sm:w-10 sm:h-10 bg-orange-50 rounded-full flex items-center justify-center mb-2 group-hover:bg-orange-100 transition-colors">
							<svg class="w-5 h-5 text-orange-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"/>
							</svg>
						</div>
						<span class="text-[11px] sm:text-xs font-semibold text-gray-700">{{ __('Close Shift') }}</span>
					</button>

					<!-- Create Customer -->
					<button
						type="button"
						@click="$emit('create-customer', '')"
						class="flex flex-col items-center justify-center p-3 sm:p-4 bg-white border border-gray-200 rounded-lg hover:border-green-300 hover:bg-green-50 active:bg-green-100 transition-colors shadow-sm hover:shadow touch-manipulation group"
						:title="__('Create new customer')"
					>
						<div class="w-9 h-9 sm:w-10 sm:h-10 bg-green-50 rounded-full flex items-center justify-center mb-2 group-hover:bg-green-100 transition-colors">
							<svg class="w-5 h-5 text-green-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M18 9v3m0 0v3m0-3h3m-3 0h-3m-2-5a4 4 0 11-8 0 4 4 0 018 0zM3 20a6 6 0 0112 0v1H3v-1z"/>
							</svg>
						</div>
						<span class="text-[11px] sm:text-xs font-semibold text-gray-700">{{ __('Create Customer') }}</span>
					</button>
				</div>
			</div>

			<div v-else class="flex flex-col gap-0.5 sm:gap-1">
				<!-- No cart line matches the search query -->
				<div
					v-if="cartSearchQuery && cartMatchCount === 0"
					class="flex flex-col items-center justify-center py-6 px-3 text-center"
				>
					<p class="text-xs font-semibold text-gray-600">{{ __('Not in cart') }}</p>
					<p class="text-[11px] text-gray-400 mt-0.5">
						{{ __('No added item matches "{0}"', [cartSearch.trim()]) }}
					</p>
				</div>

				<div
					v-for="item in displayedItems"
					v-show="itemMatchesSearch(item)"
					:key="lineRef(item)"
					data-test="cart-line"
					@click="openEditDialog(item)"
					class="border rounded-md p-1.5 sm:p-2 hover:border-blue-300 hover:shadow-md transition-all duration-200 active:scale-[0.99] cursor-pointer group"
					:class="cartSearchQuery && itemMatchesSearch(item)
						? 'border-blue-400 ring-1 ring-blue-300 bg-blue-50/40'
						: requireCartItemReview && isItemReviewed(item)
							? 'border-green-300 bg-green-50/40'
							: 'border-gray-200 bg-white'"
				>
					<div class="flex gap-1.5 sm:gap-2">
						<!-- Review Checkbox (POS Setting "Require Cart Item Review"): every line must be ticked before checkout -->
						<div v-if="requireCartItemReview" class="flex-shrink-0 flex items-center" @click.stop>
							<button
								type="button"
								role="checkbox"
								data-test="cart-line-review"
								:aria-checked="isItemReviewed(item) ? 'true' : 'false'"
								:aria-label="__('Mark {0} as reviewed', [item.item_name])"
								:title="isItemReviewed(item) ? __('Reviewed') : __('Mark as reviewed')"
								@click="toggleItemReviewed(item)"
								class="flex items-center justify-center w-5 h-5 sm:w-6 sm:h-6 rounded border-2 transition-colors touch-manipulation active:scale-90"
								:class="isItemReviewed(item)
									? 'bg-green-600 border-green-600 text-white hover:bg-green-700'
									: 'bg-white border-gray-300 hover:border-green-500'"
							>
								<svg
									v-if="isItemReviewed(item)"
									class="w-3.5 h-3.5 sm:w-4 sm:h-4"
									fill="none"
									stroke="currentColor"
									viewBox="0 0 24 24"
								>
									<path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M5 13l4 4L19 7"/>
								</svg>
							</button>
						</div>

						<!-- Item Image Thumbnail -->
						<div class="w-10 h-10 sm:w-12 sm:h-12 bg-gradient-to-br from-gray-50 to-gray-100 rounded-lg flex-shrink-0 flex items-center justify-center overflow-hidden border border-gray-200">
							<img
								v-if="item.image"
								:src="item.image"
								:alt="item.item_name"
								loading="lazy"
								width="48"
								height="48"
								decoding="async"
								class="w-full h-full object-cover"
							/>
							<svg
								v-else
								class="h-5 w-5 sm:h-6 sm:w-6 text-gray-400"
								fill="none"
								stroke="currentColor"
								viewBox="0 0 24 24"
							>
								<path
									stroke-linecap="round"
									stroke-linejoin="round"
									stroke-width="2"
									d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"
								/>
							</svg>
						</div>

						<!-- Item Content -->
						<div class="flex-1 min-w-0 flex flex-col justify-center">
							<!-- Header: Item Name, Badges & Delete -->
							<div class="flex items-start justify-between gap-0.5 mb-0.5">
								<div class="flex items-start gap-1.5 flex-1 min-w-0 flex-wrap">
									<h4 class="text-xs sm:text-sm font-extrabold text-gray-900 break-words leading-tight">
										<span v-if="item.item_code">{{ item.item_code }} : </span>{{ item.item_name }}
									</h4>
									<!-- Free Item Badge -->
									<span
										v-if="item.free_qty && item.free_qty > 0"
										class="inline-flex items-center px-1.5 py-0.5 bg-green-600 text-white rounded-full text-[9px] font-bold flex-shrink-0"
										:title="__('{0} free item(s) included', [item.free_qty])"
									>
										<svg class="w-2.5 h-2.5 me-0.5" fill="currentColor" viewBox="0 0 20 20">
											<path fill-rule="evenodd" d="M11.3 1.046A1 1 0 0112 2v5h4a1 1 0 01.82 1.573l-7 10A1 1 0 018 18v-5H4a1 1 0 01-.82-1.573l7-10a1 1 0 011.12-.38z" clip-rule="evenodd"/>
										</svg>
										{{ __('+{0} FREE',  [item.free_qty]) }}
									</span>
									<!-- Discount Badge -->
									<div
										v-if="item.discount_amount && item.discount_amount > 0"
										class="inline-flex items-center px-1.5 py-0.5 bg-gradient-to-r from-red-50 to-orange-50 text-red-700 rounded-full text-[9px] font-bold border border-red-200 flex-shrink-0"
									>
										<svg class="w-2.5 h-2.5 me-0.5" fill="currentColor" viewBox="0 0 20 20">
											<path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM7 9a1 1 0 000 2h6a1 1 0 100-2H7z" clip-rule="evenodd"/>
										</svg>
										{{ __('{0}%', [Number(item.discount_percentage).toFixed(0)]) }}
									</div>
								</div>
								<button
									type="button"
									@click.stop="$emit('remove-item', lineRef(item), item.uom)"
									class="text-gray-400 hover:text-red-600 active:text-red-700 transition-colors flex-shrink-0 p-0.5 -m-0.5 touch-manipulation active:scale-90"
									:aria-label="__('Remove {0}', [item.item_name])"
									:title="__('Remove item')"
								>
									<svg class="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
										<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/>
									</svg>
								</button>
							</div>

							<!-- Single Row: Quantity Counter, UOM, Price & Total -->
							<div class="flex items-center justify-between gap-1.5">
								<div class="flex items-center gap-1.5" @click.stop>
									<!-- Quantity Counter -->
									<!-- For serial items, show serial badge with edit button -->
									<div v-if="item.has_serial_no && item.serial_no"
										class="flex items-center gap-1"
									>
										<!-- Serial count badge -->
										<div class="flex items-center bg-blue-50 border border-blue-200 rounded px-1.5 h-6 sm:h-7">
											<FeatherIcon name="hash" class="w-3 h-3 text-blue-500 me-0.5" />
											<span class="text-xs sm:text-sm font-bold text-blue-700">{{ item.quantity }}</span>
										</div>
										<!-- Edit button -->
										<button
											type="button"
											@click="openEditDialog(item)"
											class="flex items-center justify-center w-6 h-6 sm:w-7 sm:h-7 bg-blue-500 hover:bg-blue-600 active:bg-blue-700 text-white rounded transition-colors shadow-sm"
											:title="__('Edit serials')"
										>
											<FeatherIcon name="edit-2" class="w-3 h-3" />
										</button>
									</div>
									<!-- For non-serial items, show normal quantity controls -->
									<div v-else class="flex items-center bg-gray-50 border border-gray-200 rounded overflow-hidden">
										<button
											type="button"
											@click="decrementQuantity(item)"
											class="w-6 h-6 sm:w-7 sm:h-7 bg-white hover:bg-gray-100 active:bg-gray-200 flex items-center justify-center font-bold text-gray-700 transition-colors touch-manipulation border-e border-gray-200"
											:aria-label="__('Decrease quantity')"
											:title="__('Decrease quantity')"
										>
											<svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
												<path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M20 12H4"/>
											</svg>
										</button>
										<input
											:value="getItemDisplayQty(item)"
											@input="updateQuantity(item, $event.target.value, $event)"
											@blur="handleQuantityBlur(item, $event)"
											@keydown.enter="$event.target.blur()"
											type="number"
											min="0.0001"
											step="any"
											inputmode="decimal"
											class="w-10 sm:w-12 h-6 sm:h-7 text-center bg-white border-0 text-xs sm:text-sm font-bold text-gray-900 focus:outline-none focus:ring-2 focus:ring-blue-500 [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
											:aria-label="__('Quantity')"
										/>
										<button
											type="button"
											@click="incrementQuantity(item)"
											class="w-6 h-6 sm:w-7 sm:h-7 bg-white hover:bg-gray-100 active:bg-gray-200 flex items-center justify-center font-bold text-gray-700 transition-colors touch-manipulation border-s border-gray-200"
											:aria-label="__('Increase quantity')"
											:title="__('Increase quantity')"
										>
											<svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
												<path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M12 4v16m8-8H4"/>
											</svg>
										</button>
									</div>

									<!-- Loss of Order Badge beside qty -->
									<div
										v-if="getItemOrderLoss(item)"
										class="inline-flex items-center gap-1 px-1.5 h-6 sm:h-7 rounded text-[10px] sm:text-xs font-semibold bg-orange-50 text-orange-700 border border-orange-200 whitespace-nowrap shadow-xs"
										:title="getItemOrderLoss(item).title"
									>
										<span>{{ getItemOrderLoss(item).text }}</span>
										<button
											type="button"
											class="text-orange-500 hover:text-orange-800 focus:outline-none ml-0.5 cursor-pointer font-bold leading-none"
											:title="__('Clear order loss and reset to available stock')"
											@click.stop="clearItemOrderLoss(item)"
										>
											&times;
										</button>
									</div>

									<!-- UOM Selector Dropdown -->
									<div class="relative group/uom">
										<button
											type="button"
											@click="toggleUomDropdown(lineRef(item))"
											:disabled="!item.item_uoms || item.item_uoms.length === 0"
											:class="[
												'h-6 sm:h-7 text-[10px] sm:text-xs font-bold rounded ps-2 pe-5 transition-all touch-manipulation flex items-center justify-center min-w-[45px]',
												item.item_uoms && item.item_uoms.length > 0
													? 'bg-blue-500 text-white border border-blue-400 hover:bg-blue-600 active:scale-95 cursor-pointer'
													: 'bg-gray-100 text-gray-500 border border-gray-200 cursor-not-allowed opacity-60'
											]"
											:title="item.item_uoms && item.item_uoms.length > 0 ? __('Click to change unit') : __('Only one unit available')"
										>
											{{ item.uom || item.stock_uom || __('Nos', null, 'UOM') }}
										</button>
										<svg
											:class="[
												'absolute end-1.5 top-1/2 -translate-y-1/2 w-2.5 h-2.5 pointer-events-none transition-transform',
												openUomDropdown === lineRef(item) ? 'rotate-180' : '',
												item.item_uoms && item.item_uoms.length > 0 ? 'text-white' : 'text-gray-400'
											]"
											fill="none" stroke="currentColor" viewBox="0 0 24 24"
										>
											<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M19 9l-7 7-7-7"/>
										</svg>
										<div
											v-if="openUomDropdown === lineRef(item) && item.item_uoms && item.item_uoms.length > 0"
											class="absolute top-full start-0 mt-0.5 bg-white border border-blue-300 rounded shadow-xl z-50 min-w-full overflow-hidden"
										>
											<button
												type="button"
												@click="selectUom(item, item.stock_uom)"
												:class="[
													'w-full text-start px-2 py-1.5 text-[10px] sm:text-xs font-semibold transition-colors border-b border-gray-100',
													(item.uom || item.stock_uom) === item.stock_uom ? 'bg-blue-50 text-blue-700' : 'text-gray-700 hover:bg-blue-50'
												]"
											>
												{{ item.stock_uom || __('Nos', null, 'UOM') }}
											</button>
											<button
												v-for="uomData in item.item_uoms"
												:key="uomData.uom"
												type="button"
												@click="selectUom(item, uomData.uom)"
												:class="[
													'w-full text-start px-2 py-1.5 text-[10px] sm:text-xs font-semibold transition-colors border-b border-gray-100 last:border-0',
													(item.uom || item.stock_uom) === uomData.uom ? 'bg-blue-50 text-blue-700' : 'text-gray-700 hover:bg-blue-50'
												]"
											>
												{{ uomData.uom }}
											</button>
										</div>
									</div>

									<!-- Price. Labelled MRP once the same item is on the
									     invoice at more than one, so the two lines can be
									     told apart at a glance. -->
									<span
										class="text-[10px] sm:text-xs font-bold"
										:class="hasMultipleMrpLines(item) ? 'text-purple-700' : 'text-gray-700'"
									>
										<span v-if="hasMultipleMrpLines(item)" class="font-extrabold">{{ __('MRP') }} </span>{{ formatCurrency(item.rate) }}
									</span>

									<!-- Bill the same item again at another MRP -->
									<button
										v-if="allowMultipleMrp"
										type="button"
										@click.stop="$emit('add-mrp-line', item)"
										class="h-6 sm:h-7 px-1.5 rounded border border-purple-200 bg-purple-50 text-purple-700 hover:bg-purple-100 active:scale-95 transition-all text-[10px] sm:text-xs font-bold touch-manipulation flex items-center gap-0.5"
										:aria-label="__('Add {0} at another MRP', [item.item_name])"
										:title="__('Add this item again at a different MRP')"
									>
										<FeatherIcon name="plus" class="w-3 h-3" />
										{{ __('MRP') }}
									</button>
								</div>

								<!-- Item Total -->
								<div class="text-end flex-shrink-0">
									<div class="text-xs sm:text-sm font-bold text-blue-600 leading-none">
										{{ formatCurrency(item.amount || item.rate * item.quantity) }}
									</div>
								</div>
							</div>
						</div>
					</div>
				</div>
			</div>
		</div>

		<!-- Totals Summary -->
		<div class="p-1.5 sm:p-2 bg-white border-t border-gray-200">
			<!-- Summary Details -->
			<div v-if="items.length > 0" class="mb-1.5">
				<div class="flex items-center justify-between text-xs text-gray-600 mb-0.5">
					<span class="font-medium">{{ __('Total Quantity') }}</span>
					<span class="font-bold text-gray-900 text-center min-w-[60px]">{{ formatQuantity(totalQuantity) }}</span>
				</div>
				<div class="flex items-center justify-between text-xs text-gray-600">
					<span class="font-medium">{{ __('Subtotal') }}</span>
					<span class="font-bold text-gray-900 text-center min-w-[60px]">{{ formatCurrency(subtotal) }}</span>
				</div>
			</div>

			<!-- Summary Details (continued) -->
			<div v-if="items.length > 0" class="mb-1.5">
				<!-- Discount Display - Highlighted -->
				<div v-if="discountAmount > 0" class="flex items-center justify-between mb-0.5 bg-red-50 rounded px-1.5 py-1 -mx-0.5">
					<div class="flex items-center gap-1">
						<svg class="w-3.5 h-3.5 text-red-600" fill="currentColor" viewBox="0 0 20 20">
							<path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM7 9a1 1 0 000 2h6a1 1 0 100-2H7z" clip-rule="evenodd"/>
						</svg>
						<span class="text-xs font-bold text-red-700">{{ __('Discount') }}</span>
					</div>
					<span class="text-sm font-extrabold text-red-600 text-center min-w-[60px]">{{ formatCurrency(discountAmount) }}</span>
				</div>

				<div class="flex items-center justify-between text-xs text-gray-600">
					<div class="flex items-center gap-1">
						<svg class="w-3.5 h-3.5 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 7h6m0 10v-3m-3 3h.01M9 17h.01M9 14h.01M12 14h.01M15 11h.01M12 11h.01M9 11h.01M7 21h10a2 2 0 002-2V5a2 2 0 00-2-2H7a2 2 0 00-2 2v14a2 2 0 002 2z"/>
						</svg>
						<span class="font-medium">{{ __('Tax') }}</span>
					</div>
					<span class="font-bold text-gray-900 text-center min-w-[60px]">{{ formatCurrency(taxAmount) }}</span>
				</div>
			</div>

			<!-- Grand Total -->
			<div class="bg-gradient-to-r from-blue-50 to-indigo-50 rounded-lg p-2.5 mb-1.5">
				<div class="flex items-center justify-between">
					<span class="text-sm font-extrabold text-gray-900">{{ __('Grand Total') }}</span>
					<span class="text-lg sm:text-xl font-extrabold text-blue-600 text-center min-w-[60px]">
						{{ formatCurrency(grandTotal) }}
					</span>
				</div>
			</div>

			<!-- Review progress (POS Setting "Require Cart Item Review"): select-all lives in the bar under Offers/Coupon -->
			<p
				v-if="requireCartItemReview && items.length > 0"
				data-test="review-progress"
				class="text-[11px] font-semibold mb-1 flex items-center gap-1 flex-wrap"
				:class="unreviewedItems.length === 0 ? 'text-green-700' : 'text-amber-700'"
			>
				<svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="3">
					<path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"/>
				</svg>
				<span>{{ __('{0} of {1} items reviewed', [reviewedCount, items.length]) }}</span>
				<span v-if="reviewedCount === 0" class="font-normal text-gray-500">
					— {{ __('tick items to checkout') }}
				</span>
			</p>

			<!-- Action Buttons -->
			<div class="flex gap-1.5">
				<!-- Checkout Button (Primary - 50% width) -->
				<button
					type="button"
					data-test="checkout-button"
					@click="handleCheckout"
					:disabled="!canCheckout"
					:class="[
						'flex-1 py-2.5 px-3 rounded-lg font-bold text-xs text-white transition-all flex items-center justify-center touch-manipulation',
						!canCheckout
							? 'bg-gray-300 cursor-not-allowed'
							: 'bg-blue-600 hover:bg-blue-700 active:bg-blue-800 shadow-lg hover:shadow-xl active:scale-[0.98]'
					]"
					:aria-label="__('Proceed to payment')"
					:title="canCheckout || !requireCartItemReview ? __('Proceed to payment') : __('Tick at least one item to checkout')"
				>
					<svg class="w-4 h-4 me-1.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
						<path stroke-linecap="round" stroke-linejoin="round" d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z"/>
					</svg>
					<span>{{ __('Checkout') }}</span>
				</button>

				<!-- Hold Order Button (Secondary - 50% width) -->
				<button
					type="button"
					v-if="items.length > 0"
					data-test="hold-button"
					:disabled="isSavingDraft"
					:aria-busy="isSavingDraft"
					@click="handleHoldOrder"
					:class="[
						'flex-1 py-2.5 px-2 rounded-lg font-semibold text-xs transition-all touch-manipulation flex items-center justify-center',
						isSavingDraft
							? 'bg-orange-100 text-orange-400 cursor-not-allowed opacity-75'
							: 'text-orange-700 bg-orange-50 hover:bg-orange-100 active:bg-orange-200 active:scale-[0.98]'
					]"
					:aria-label="isSavingDraft ? __('Saving draft...') : __('Hold order as draft')"
				>
					<svg
						v-if="isSavingDraft"
						class="animate-spin w-4 h-4 me-1.5 text-orange-600"
						xmlns="http://www.w3.org/2000/svg"
						fill="none"
						viewBox="0 0 24 24"
					>
						<circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
						<path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
					</svg>
					<svg v-else class="w-4 h-4 me-1.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
						<path stroke-linecap="round" stroke-linejoin="round" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"/>
					</svg>
					<span>{{ isSavingDraft ? __('Saving...') : __('Hold', null, 'order') }}</span>
				</button>
			</div>
		</div>

		<!-- Edit Item Dialog -->
		<EditItemDialog
			v-model="showEditDialog"
			:item="selectedItem"
			:warehouses="warehouses"
			:currency="currency"
			@update-item="handleUpdateItem"
		/>

		<!-- Unreviewed Items Confirmation: checkout removes unticked lines after the cashier confirms -->
		<Dialog
			v-model="showUnreviewedDialog"
			:options="{ title: __('Unreviewed items in cart'), size: unreviewedDialogExpanded ? '3xl' : 'lg' }"
			:dismissable="!removingUnreviewed"
		>
			<template #body-content>
				<div class="py-3 space-y-2">
					<p class="text-sm text-gray-600">
						{{ __('Only the {0} reviewed item(s) will be invoiced. The {1} unreviewed item(s) below will be removed from the cart.', [reviewedCount, unreviewedItems.length]) }}
					</p>
					<div class="border border-gray-200 rounded-md overflow-hidden">
						<div class="flex items-center justify-between gap-2 px-2 py-1 bg-gray-50 border-b border-gray-200 text-[11px] text-gray-500">
							<span class="font-semibold">{{ __('{0} item(s) to be removed', [unreviewedItems.length]) }}</span>
							<div class="flex items-center gap-2">
								<span v-if="unreviewedItems.length > UNREVIEWED_LIST_VISIBLE_ROWS" data-test="unreviewed-scroll-hint">
									{{ __('Scroll to see all') }}
								</span>
								<!-- Expand: widen the dialog and wrap names so long codes/names are fully readable -->
								<button
									type="button"
									data-test="unreviewed-expand"
									:aria-expanded="unreviewedDialogExpanded ? 'true' : 'false'"
									@click="unreviewedDialogExpanded = !unreviewedDialogExpanded"
									class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-gray-300 bg-white text-gray-700 hover:bg-gray-100 active:bg-gray-200 font-semibold touch-manipulation"
									:title="unreviewedDialogExpanded ? __('Collapse list') : __('Expand list to read full names')"
								>
									<svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
										<path v-if="unreviewedDialogExpanded" stroke-linecap="round" stroke-linejoin="round" d="M9 9L4 4m0 0v4m0-4h4m7 5l5-5m0 0v4m0-4h-4M9 15l-5 5m0 0v-4m0 4h4m7-5l5 5m0 0v-4m0 4h-4"/>
										<path v-else stroke-linecap="round" stroke-linejoin="round" d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4"/>
									</svg>
									{{ unreviewedDialogExpanded ? __('Collapse') : __('Expand') }}
								</button>
							</div>
						</div>
						<!-- Bounded height + always-visible scrollbar so a long list never hides rows -->
						<ul
							class="text-xs text-gray-700 overflow-y-auto divide-y divide-gray-100 unreviewed-scroll"
							:class="unreviewedDialogExpanded ? 'max-h-[65vh]' : 'max-h-64'"
							data-test="unreviewed-list"
						>
							<li
								v-for="item in unreviewedItems"
								:key="reviewKey(item)"
								class="flex items-baseline gap-2 px-2 py-1"
							>
								<span
									class="flex-1 min-w-0"
									:class="unreviewedDialogExpanded ? 'whitespace-normal break-words' : 'truncate'"
									:title="unreviewedDialogExpanded ? null : `${item.item_code ? item.item_code + ' : ' : ''}${item.item_name}`"
									data-test="unreviewed-name"
								>
									<span v-if="item.item_code" class="font-semibold">{{ item.item_code }} : </span>{{ item.item_name }}
								</span>
								<span class="text-gray-400 flex-shrink-0 tabular-nums">
									{{ item.quantity }} {{ item.uom }}
								</span>
							</li>
						</ul>
					</div>
				</div>
			</template>
			<template #actions>
				<div class="flex gap-2 w-full">
					<Button
						class="flex-1"
						variant="subtle"
						data-test="unreviewed-cancel"
						:disabled="removingUnreviewed"
						@click="showUnreviewedDialog = false"
					>
						{{ __('Go back') }}
					</Button>
					<Button
						class="flex-1"
						variant="solid"
						theme="red"
						data-test="unreviewed-confirm"
						:loading="removingUnreviewed"
						@click="confirmCheckoutReviewedOnly"
					>
						{{ __('Remove & Checkout') }}
					</Button>
				</div>
			</template>
		</Dialog>
	</div>
</template>

<script setup>
/**
 * ============================================================================
 * IMPORTS
 * ============================================================================
 */
import { usePOSCartStore } from "@/stores/posCart"
import { usePOSOffersStore } from "@/stores/posOffers"
import { usePOSOrderLossStore } from "@/stores/orderLoss"
import { usePOSSettingsStore } from "@/stores/posSettings"
import { useStockStore } from "@/stores/stock"
import { useToast } from "@/composables/useToast"
import { formatCurrency as formatCurrencyUtil } from "@/utils/currency"
import { useFormatters } from "@/composables/useFormatters"
import { isOffline } from "@/utils/offline"
import { FeatherIcon } from "frappe-ui"
import { offlineWorker } from "@/utils/offline/workerClient"
import { createResource } from "frappe-ui"
import { computed, onBeforeUnmount, onMounted, ref, watch, nextTick } from "vue"
import EditItemDialog from "./EditItemDialog.vue"

/**
 * ============================================================================
 * STORES & COMPOSABLES
 * ============================================================================
 */
const cartStore = usePOSCartStore()      // Pinia store for cart state management
const offersStore = usePOSOffersStore()  // Pinia store for offers/promotions
const settingsStore = usePOSSettingsStore()
const stockStore = useStockStore()
const orderLossStore = usePOSOrderLossStore()
const { showError, showWarning } = useToast()
const { formatQuantity } = useFormatters() // Quantity formatting utilities

/**
 * ============================================================================
 * PROPS
 * ============================================================================
 * @prop {Array} items - Cart items array with item details (item_code, quantity, rate, etc.)
 * @prop {Object} customer - Selected customer object (name, customer_name, mobile_no)
 * @prop {Number} subtotal - Cart subtotal before tax and discounts
 * @prop {Number} taxAmount - Total tax amount
 * @prop {Number} discountAmount - Total discount amount applied
 * @prop {Number} grandTotal - Final total (subtotal - discount + tax)
 * @prop {String} posProfile - Current POS Profile name
 * @prop {String} currency - Currency code for formatting (e.g., "USD", "EUR")
 * @prop {Array} appliedOffers - List of currently applied promotional offers
 * @prop {Array} warehouses - Available warehouses for item selection
 */
const props = defineProps({
	items: {
		type: Array,
		default: () => [],
	},
	customer: Object,
	subtotal: {
		type: Number,
		default: 0,
	},
	taxAmount: {
		type: Number,
		default: 0,
	},
	discountAmount: {
		type: Number,
		default: 0,
	},
	grandTotal: {
		type: Number,
		default: 0,
	},
	posProfile: String,
	currency: {
		type: String,
		default: "USD",
	},
	appliedOffers: {
		type: Array,
		default: () => [],
	},
	warehouses: {
		type: Array,
		default: () => [],
	},
	isSavingDraft: {
		type: Boolean,
		default: false,
	},
	allowPosExpense: Boolean,
	showReports: Boolean,
	trackOrderLoss: Boolean,
	currentDraftId: {
		type: String,
		default: null,
	},
})

/**
 * ============================================================================
 * EMITS
 * ============================================================================
 * Events emitted to parent component for cart operations
 */
const emit = defineEmits([
	"show-expense",
	"show-shift-history",
	"edit-customer",
	"show-reports",
	"record-unlisted",
	"close-draft",        // () - Close currently loaded draft and release lock
	"update-quantity",    // (lineRef, newQty, uom?) - Update line quantity
	"remove-item",        // (lineRef, uom?) - Remove line from cart
	"select-customer",    // (customer) - Select/change customer
	"create-customer",    // (searchText) - Open create customer dialog
	"proceed-to-payment", // () - Navigate to payment screen
	"clear-cart",         // () - Clear all items from cart
	"save-draft",         // () - Save current cart as draft/hold order
	"apply-coupon",       // () - Open coupon application dialog
	"show-coupons",       // () - Show available coupons
	"show-offers",        // () - Show available offers dialog
	"remove-offer",       // (offerId) - Remove applied offer
	"update-uom",         // (lineRef, newUom) - Change line's unit of measure
	"edit-item",          // (item) - Open item edit dialog
	"add-mrp-line",       // (item) - Bill this item again at a different MRP
	"view-shift",         // () - View current shift details
	"show-drafts",        // () - Show draft/held orders
	"show-history",       // () - Show invoice history
	"show-return",        // () - Open return invoice dialog
	"close-shift",        // () - Close current shift
])

/**
 * ============================================================================
 * REACTIVE STATE
 * ============================================================================
 */
// Customer search state
const customerSearch = ref("")              // Current search query
const customerSearchContainer = ref(null)   // Ref to search container for click-outside detection
const allCustomers = ref([])                // All customers loaded in memory for instant filtering
const customersLoaded = ref(false)          // Flag indicating customers are ready
const selectedIndex = ref(-1)               // Keyboard navigation index for search results
const availableGiftCards = ref([])          // Available gift cards for current customer
const previousCustomer = ref(null)          // Store previous customer for restore on blur

// Cart search state - filters the already-added cart lines by item code / name
const cartSearch = ref("")                  // Current in-cart search query

// Edit item dialog state
const showEditDialog = ref(false)           // Controls edit dialog visibility
const selectedItem = ref(null)              // Item being edited

// UOM dropdown state - tracks which item's UOM dropdown is open (by item_code)
const openUomDropdown = ref(null)

/**
 * ============================================================================
 * API RESOURCES
 * ============================================================================
 * These resources handle data fetching from the server with offline support.
 * Data is cached in the service worker for offline access.
 */

/**
 * Customers Resource
 *
 * Fetches all customers for the current POS Profile.
 * - Loads all customers into memory for instant in-memory filtering
 * - Caches customers in service worker for offline support
 * - On mount: First checks cache, then refreshes from server if online
 *
 * @endpoint pos_next.api.customers.get_customers
 * @cache Service Worker IndexedDB
 */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
const customersResource = createResource({
	url: "pos_next.api.customers.get_customers",
	makeParams() {
                return {
                        search_term: "", // Empty to get all customers
                        pos_profile: props.posProfile,
                        limit: 0, // Get all customers
                }
        },
	auto: false, // Don't auto-load - check offline status first
	async onSuccess(data) {
		const customers = data?.message || data || []
		allCustomers.value = customers
		customersLoaded.value = true

		// Replace cached customers with the POS Profile-scoped list for offline support.
		await offlineWorker.clearCustomersCache()
		await offlineWorker.cacheCustomers(customers)
	},
	onError(error) {
		console.error("Error loading customers:", error)
	},
})

// Load customers from cache first (instant), then from server if online
;(async () => {
        try {
                // Always try cache first for instant load
                const cachedCustomers = await offlineWorker.searchCachedCustomers("", 0)
                if (cachedCustomers && cachedCustomers.length > 0) {
                        allCustomers.value = cachedCustomers
			customersLoaded.value = true
		}
	} catch (error) {
		console.error("Error loading customers from cache:", error)
	}

	// Only fetch from server if online (to refresh cache)
	if (!isOffline()) {
		customersResource.reload()
	}
})()

/**
 * Offers Resource
 *
 * Fetches all promotional offers for the current POS Profile.
 * - Loads available offers and stores them in Pinia offers store
 * - Only fetches when online (offers not cached for offline use)
 * - Used for the "Offers" button badge count and offers dialog
 *
 * @endpoint pos_next.api.offers.get_offers
 */
// eslint-disable-next-line @typescript-eslint/no-unused-vars
const offersResource = createResource({
	url: "pos_next.api.offers.get_offers",
	makeParams() {
		return {
			pos_profile: props.posProfile,
			customer: props.customer?.name || props.customer || "",
		}
	},
	auto: false, // Don't auto-load - check offline status first
	onSuccess(data) {
		const offers = data?.message || data || []
		offersStore.setAvailableOffers(offers)
	},
	onError(error) {
		console.error("Error loading offers:", error)
	},
})

/**
 * Offers are customer-specific: a Pricing Rule can be restricted via
 * "Applicable For" (Customer / Customer Group / Territory). Until a customer is
 * selected we cannot know which offers apply, so nothing is shown. Offers are
 * (re)fetched whenever the selected customer changes so only the rules valid for
 * that customer's group/territory are listed.
 */
function refreshOffers() {
	const customer = props.customer?.name || props.customer

	// Always drop the previous customer's offers first. Otherwise, while the new
	// customer's offers are still loading, offers targeted at the previous
	// customer group would remain eligible and could be auto-applied.
	offersStore.clearOffers()

	if (customer && props.posProfile && !isOffline()) {
		offersResource.reload()
	}
}

function handleHoldOrder() {
	if (props.isSavingDraft) {
		return
	}

	const customerValue = props.customer?.name || props.customer

	if (!customerValue) {
		showWarning(__("Please select a customer before holding the order"))
		return
	}

	emit("save-draft")
}

// Fetch offers whenever the POS profile OR customer becomes available / changes.
// Using an immediate watcher (instead of a one-shot call during setup) avoids a
// mount-time race: if posProfile/customer isn't ready on first render, the fetch
// used to be skipped with nothing to retrigger it, so offers only appeared after
// a full page reload / cache clear. The watcher re-runs as soon as a prop lands.
watch(
	() => [props.posProfile, props.customer?.name || props.customer],
	() => refreshOffers(),
	{ immediate: true },
)

// Re-fetch when connectivity is restored - a transient offline state at load
// would otherwise skip the fetch with no retry.
function handleBackOnline() {
	refreshOffers()
}
onMounted(() => window.addEventListener("online", handleBackOnline))
onBeforeUnmount(() => window.removeEventListener("online", handleBackOnline))

/**
 * Gift Cards Resource
 *
 * Fetches active coupon codes and gift cards for the selected customer.
 * - Only fetches when a customer is selected and online
 * - Reloads when customer changes (via watcher)
 * - Used for the "Coupon" button badge count
 *
 * @endpoint pos_next.api.offers.get_active_coupons
 */
const giftCardsResource = createResource({
	url: "pos_next.api.offers.get_active_coupons",
	makeParams() {
		return {
			customer: props.customer?.name || props.customer,
			company: props.posProfile, // Will get company from profile
		}
	},
	auto: false,
	onSuccess(data) {
		availableGiftCards.value = data?.message || data || []
	},
})

/**
 * Watch for customer changes to load their gift cards.
 * Reloads gift cards resource when customer is selected (and online).
 * Clears gift cards when customer is removed or offline.
 */
watch(
	() => props.customer,
	(newCustomer) => {
		if (newCustomer && props.posProfile && !isOffline()) {
			giftCardsResource.reload()
		} else {
			availableGiftCards.value = []
		}
		// Offer (re)fetching on customer change is handled by the combined
		// posProfile/customer watcher above.
	},
)

/**
 * ============================================================================
 * COMPUTED PROPERTIES
 * ============================================================================
 */

/**
 * Count of currently applied promotional offers.
 * Used for the badge on the "Offers" button.
 * @returns {Number} Count of applied offers
 */
const appliedOfferCount = computed(() => (props.appliedOffers || []).length)

/**
 * Instant customer search results with in-memory filtering.
 *
 * Performs zero-latency filtering on the cached customer list.
 * Searches across customer_name, mobile_no, and customer ID.
 * Returns max 20 results to keep dropdown performant.
 *
 * @returns {Array} Filtered customer objects matching search query
 */
const customerSearchIndex = new Map()

watch(allCustomers, () => customerSearchIndex.clear())

function getCustomerIndex(cust) {
	let idx = customerSearchIndex.get(cust)
	if (!idx) {
		const name = (cust.customer_name || "").toLowerCase()
		idx = {
			name,
			mobile: (cust.mobile_no || "").toLowerCase(),
			id: (cust.name || "").toLowerCase(),
			vehicle: (cust.custom_vehicle_no || "").toLowerCase(),
			address: (cust.address || cust.primary_address || cust.customer_address || "").toLowerCase(),
			nameWords: name.split(" "),
		}
		customerSearchIndex.set(cust, idx)
	}
	return idx
}

function scoreCustomer(idx, term) {
	const { name, mobile, id, vehicle, address, nameWords } = idx

	if (name === term) return 100
	if (name.startsWith(term)) return 90
	if (mobile === term) return 88
	if (vehicle === term) return 86
	if (mobile.startsWith(term)) return 82
	if (vehicle.startsWith(term)) return 80

	for (const word of nameWords) {
		if (word.startsWith(term)) return 78
	}

	if (name.includes(term)) return 60
	if (mobile.includes(term)) return 55
	if (vehicle.includes(term)) return 52
	if (id.startsWith(term)) return 45
	if (id.includes(term)) return 30
	if (address.startsWith(term)) return 25
	if (address.includes(term)) return 15

	return 0
}

const customerResults = computed(() => {
	const searchValue = customerSearch.value.trim().toLowerCase()

	if (searchValue.length < 2) {
		return []
	}

	const matches = []
	for (const cust of allCustomers.value) {
		const score = scoreCustomer(getCustomerIndex(cust), searchValue)
		if (score > 0) matches.push({ cust, score })
	}

	matches.sort((a, b) => b.score - a.score)
	return matches.slice(0, 20).map((entry) => entry.cust)
})

/**
 * Reset keyboard selection index when search results change.
 * Ensures the selection doesn't point to a non-existent result.
 */
watch(customerResults, () => {
	selectedIndex.value = -1
})

/** Normalised "search in cart" query. Empty string means "show everything". */
const cartSearchQuery = computed(() => cartSearch.value.trim().toLowerCase())

/**
 * Instant in-memory match test for a single cart line.
 *
 * Mirrors the customer search: zero-latency, no server round-trip.
 * Matches on item_code and item_name so the operator can confirm whether a
 * given part is already in the cart. An empty query matches every line.
 *
 * @param {Object} item Cart line
 * @returns {Boolean} True when the line should stay visible
 */
const itemMatchesSearch = (item) => {
	const query = cartSearchQuery.value
	if (!query) return true

	const code = (item.item_code || "").toLowerCase()
	const name = (item.item_name || "").toLowerCase()

	return code.includes(query) || name.includes(query)
}

/** Number of cart lines matching the current query — drives the "not in cart" hint. */
const cartMatchCount = computed(() => {
	if (!cartSearchQuery.value) return props.items.length
	return props.items.filter(itemMatchesSearch).length
})

/** Clear the cart search whenever the cart empties, so a stale query can't hide a fresh cart. */
watch(
	() => props.items.length,
	(length) => {
		if (length === 0) cartSearch.value = ""
	},
)

/**
 * POS Setting "Require Cart Item Review". When off, no checkbox or progress
 * line is rendered and checkout only needs a non-empty cart.
 */
const requireCartItemReview = computed(
	() => settingsStore.requireCartItemReview,
)

/** POS Setting "Allow Multiple MRP Per Item". */
const allowMultipleMrp = computed(() => settingsStore.allowsMultipleMrp())

// A line's price only needs to announce itself as an MRP when the item is on
// more than one line.
const multiLineItemCodes = computed(() => {
	const seen = new Map()
	for (const item of props.items) {
		seen.set(item.item_code, (seen.get(item.item_code) || 0) + 1)
	}
	return new Set(
		[...seen.entries()].filter(([, count]) => count > 1).map(([code]) => code),
	)
})

/** True when this item is billed on more than one line of this invoice. */
const hasMultipleMrpLines = (item) =>
	multiLineItemCodes.value.has(item.item_code)

// The line's own id, falling back to item_code for lines held by an older build.
const lineRef = (item) => item.line_id || item.item_code

/**
 * Cart lines the operator has ticked during the final review before checkout.
 * Keyed by the line itself, so a tick survives quantity/price edits but not the
 * line being removed. Purely a visual confirmation aid: it is never written to
 * the invoice.
 */
const reviewedItems = ref(new Set())

/** Identity of a cart line for the reviewed set. */
const reviewKey = (item) => lineRef(item)

/** True when the operator has ticked this cart line. */
const isItemReviewed = (item) => reviewedItems.value.has(reviewKey(item))

/** Toggle the reviewed tick on a cart line. */
const toggleItemReviewed = (item) => {
	const key = reviewKey(item)
	const next = new Set(reviewedItems.value)
	if (next.has(key)) next.delete(key)
	else next.add(key)
	reviewedItems.value = next
}

/**
 * Drop reviewed ticks for lines that left the cart (removed, cleared, or the
 * invoice was submitted), so a stale tick never carries over to a new line
 * with the same code.
 */
watch(
	() => props.items.map(reviewKey),
	(keys) => {
		if (reviewedItems.value.size === 0) return
		const live = new Set(keys)
		const next = new Set(
			[...reviewedItems.value].filter((key) => live.has(key)),
		)
		if (next.size !== reviewedItems.value.size) reviewedItems.value = next
	},
)

/** Number of cart lines the operator has ticked. */
const reviewedCount = computed(() => props.items.filter(isItemReviewed).length)

/** Cart lines not yet ticked — while any exist, checkout stays blocked. */
const unreviewedItems = computed(() =>
	props.items.filter((item) => !isItemReviewed(item)),
)

/**
 * Checkout needs a non-empty cart and, when review is required, at least one
 * ticked line — only ticked lines are ever invoiced.
 */
const canCheckout = computed(
	() =>
		!props.isSavingDraft &&
		props.items.length > 0 &&
		(!requireCartItemReview.value || reviewedCount.value > 0),
)

/** Whether the "unreviewed items will be removed" confirmation is open. */
const showUnreviewedDialog = ref(false)

/** Rows that fit in the unreviewed list before it scrolls; drives the "scroll to see all" hint. */
const UNREVIEWED_LIST_VISIBLE_ROWS = 8

/**
 * Expanded mode widens the confirmation dialog, lets the list grow taller and
 * wraps item code + name instead of truncating, so long names are readable.
 */
const unreviewedDialogExpanded = ref(false)

/** Reopen the dialog in its compact size each time. */
watch(showUnreviewedDialog, (open) => {
	if (!open) unreviewedDialogExpanded.value = false
})

/** Every cart line is ticked. */
const allReviewed = computed(
	() => props.items.length > 0 && unreviewedItems.value.length === 0,
)

/** Tick every line at once, or clear every tick when all are already ticked. */
function toggleAllReviewed() {
	reviewedItems.value = allReviewed.value
		? new Set()
		: new Set(props.items.map(reviewKey))
}

/** True while unticked lines are being removed and offers resettle. */
const removingUnreviewed = ref(false)

/**
 * Checkout entry point. With review required, every line ticked goes straight
 * to payment; unticked lines first need the cashier to confirm their removal.
 */
function handleCheckout() {
	if (props.isSavingDraft || props.items.length === 0) return
	if (requireCartItemReview.value) {
		if (reviewedCount.value === 0) {
			showWarning(__("Tick the items you have reviewed before checkout"))
			return
		}
		if (unreviewedItems.value.length > 0) {
			showUnreviewedDialog.value = true
			return
		}
	}
	emit("proceed-to-payment")
}

/**
 * Wait for the cart store's offer recalculation (triggered by the removals,
 * flush: "post" + server calls) to settle, so the payment screen opens with
 * final totals instead of having discounts change under the cashier. The
 * timeout keeps checkout usable if the offers endpoint hangs.
 */
async function waitForOffersToSettle(timeoutMs = 10000) {
	await nextTick()
	const start = Date.now()
	while (cartStore.offersRecalcInProgress && Date.now() - start < timeoutMs) {
		await new Promise((resolve) => setTimeout(resolve, 50))
	}
}

/**
 * Drop every unreviewed line from the cart, wait for offers to resettle, then
 * proceed to payment with what is left.
 */
async function confirmCheckoutReviewedOnly() {
	if (removingUnreviewed.value) return
	removingUnreviewed.value = true
	try {
		const dropped = unreviewedItems.value.map((item) => ({
			ref: lineRef(item),
			uom: item.uom,
			batch_no: item.batch_no || null,
		}))
		for (const { ref, uom, batch_no } of dropped) {
			cartStore.removeItem(ref, uom, batch_no)
		}
		if (dropped.length > 0) {
			showWarning(
				__("{0} unreviewed item(s) removed from cart", [dropped.length]),
			)
		}
		await waitForOffersToSettle()
		showUnreviewedDialog.value = false
		emit("proceed-to-payment")
	} finally {
		removingUnreviewed.value = false
	}
}

/**
 * Cart lines newest-first, so the item just added is visible without scrolling.
 * This is display-only: props.items keeps its insertion order, which is the
 * order the lines are written to the invoice.
 * @returns {Array} Cart items in reverse insertion order
 */
const displayedItems = computed(() => [...props.items].reverse())

/**
 * Total quantity of all items in cart (including free items).
 * Sums quantity + free_qty for each cart item.
 * @returns {Number} Total item quantity
 */
const totalQuantity = computed(() => {
	return props.items.reduce((sum, item) => {
		const qty = item.quantity || 0
		const freeQty = item.free_qty || 0
		return sum + qty + freeQty
	}, 0)
})

/**
 * ============================================================================
 * FUNCTIONS
 * ============================================================================
 */

// ─────────────────────────────────────────────────────────────────────────────
// Customer Search Functions
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Handle customer search input with instant reactivity.
 * Updates the customerSearch ref which triggers computed filtering.
 * @param {Event} event - Input event from search field
 */
function handleSearchInput(event) {
	customerSearch.value = event.target.value
}

/**
 * Handle keyboard navigation in customer search dropdown.
 * Supports:
 * - ArrowDown/ArrowUp: Navigate through results
 * - Enter: Select current or auto-select single result
 * - Escape: Clear search
 *
 * @param {KeyboardEvent} event - Keyboard event from search input
 */
function handleKeydown(event) {
	if (customerResults.value.length === 0) return

	if (event.key === "ArrowDown") {
		event.preventDefault()
		selectedIndex.value = Math.min(
			selectedIndex.value + 1,
			customerResults.value.length - 1,
		)
	} else if (event.key === "ArrowUp") {
		event.preventDefault()
		selectedIndex.value = Math.max(selectedIndex.value - 1, -1)
	} else if (event.key === "Enter") {
		event.preventDefault()
		if (
			selectedIndex.value >= 0 &&
			selectedIndex.value < customerResults.value.length
		) {
			selectCustomer(customerResults.value[selectedIndex.value])
		} else if (customerResults.value.length === 1) {
			// Auto-select if only one result
			selectCustomer(customerResults.value[0])
		}
	} else if (event.key === "Escape") {
		customerSearch.value = ""
	}
}

/**
 * Select a customer from search results.
 * Emits select-customer event and resets search state.
 * @param {Object} cust - Customer object to select
 */
function selectCustomer(cust) {
	emit("select-customer", cust)
	customerSearch.value = ""
	selectedIndex.value = -1
	previousCustomer.value = null
}

/**
 * Switch to edit/search mode for customer.
 * Saves current customer to allow restoring on blur.
 */
async function editCustomer() {
	previousCustomer.value = props.customer
	await clearCustomer()
}

/**
 * Remove customer permanently.
 * Does not save for restore.
 */
async function removeCustomer() {
	previousCustomer.value = null
	await clearCustomer()
}

/**
 * Clear the currently selected customer.
 * Emits select-customer with null to deselect.
 */
async function clearCustomer() {
	emit("select-customer", null)
	await nextTick()
	const searchInput = document.getElementById("cart-customer-search")
	if (searchInput) {
		searchInput.focus()
	}
}

/**
 * Open customer creation dialog with current search text.
 * Pre-fills the new customer name with the search query.
 */
function createNewCustomer() {
	// Emit event to open customer creation dialog
	emit("create-customer", customerSearch.value)
	customerSearch.value = ""
}

// ─────────────────────────────────────────────────────────────────────────────
// Utility Functions
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Get initials from a customer name for avatar display.
 * Returns first letter of first two words, or first two letters if single word.
 *
 * @param {String} name - Customer name
 * @returns {String} 2-letter initials (uppercase)
 */
function getInitials(name) {
	if (!name) return "?"
	const parts = name.split(" ")
	if (parts.length >= 2) {
		return (parts[0][0] + parts[1][0]).toUpperCase()
	}
	return name.substring(0, 2).toUpperCase()
}

/**
 * Format a numeric amount as currency string.
 * Uses the component's currency prop for formatting.
 *
 * @param {Number} amount - Amount to format
 * @returns {String} Formatted currency string (e.g., "$1,234.56")
 */
function formatCurrency(amount) {
	return formatCurrencyUtil(Number.parseFloat(amount || 0), props.currency)
}

// ─────────────────────────────────────────────────────────────────────────────
// Quantity Control Functions
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Intelligently determine the step size based on current quantity.
 * - Whole numbers (1, 2, 3): step by 1
 * - Multiples of 0.5 (1.5, 2.5): step by 0.5
 * - Multiples of 0.25 (0.25, 0.75): step by 0.25
 * - Multiples of 0.1 (0.1, 0.3): step by 0.1
 * - Other decimals: step by 0.01
 */
function getSmartStep(quantity) {
	// Check if it's a whole number
	if (quantity === Math.floor(quantity)) {
		return 1
	}

	// Round to 4 decimal places to avoid floating point errors
	const rounded = Math.round(quantity * 10000) / 10000

	// Check if it's a multiple of 0.5
	if (Math.abs((rounded % 0.5)) < 0.0001) {
		return 0.5
	}

	// Check if it's a multiple of 0.25
	if (Math.abs((rounded % 0.25)) < 0.0001) {
		return 0.25
	}

	// Check if it's a multiple of 0.1
	if (Math.abs((rounded % 0.1)) < 0.0001) {
		return 0.1
	}

	// For other decimals, use 0.01 for fine control
	return 0.01
}

/**
 * Increment item quantity using smart step.
 * Uses getSmartStep to determine appropriate increment value.
 *
 * @param {Object} item - Cart item to increment
 */
function getItemAvailableStock(item) {
	const serverStock = stockStore.server.get(item.item_code)?.qty ?? item.actual_qty ?? item.stock_qty ?? 0
	const reservedQty = stockStore.reserved.get(item.item_code) || 0
	return serverStock - reservedQty
}

/**
 * Offer a refused quantity up as lost demand, without ever getting in the way.
 *
 * `available` is the quantity the line could still reach, so the cashier is
 * asked about the gap between that and what was actually wanted.
 */
function captureShortfall(item, requestedQty, availableQty, source) {
	try {
		orderLossStore.recordShortfall({ item, requestedQty, availableQty, source })
	} catch (error) {
		console.warn("Loss of order: could not capture shortfall", error)
	}
}

function getItemDisplayQty(item) {
	if (item?.ordered_qty !== undefined && item?.ordered_qty !== null && item.ordered_qty > 0) {
		return item.ordered_qty
	}
	return item?.quantity ?? 1
}

function clearItemOrderLoss(item) {
	item.ordered_qty = null
	orderLossStore.removeShortfall(item)
	if (item.quantity <= 0) {
		emit("remove-item", lineRef(item), item.uom)
	} else {
		emit("update-quantity", lineRef(item), item.quantity, item.uom)
	}
}

function batchLimit(item) {
	if (!item.batch_no || !settingsStore.allowMultipleBatchesPerItem) return 0
	return Number(item.actual_batch_qty) || 0
}

function incrementQuantity(item) {
	const currentQty = getItemDisplayQty(item)
	const isStockItem = item.is_stock_item !== false
	const shouldCheckStock = settingsStore.shouldEnforceStockValidation() || settingsStore.shouldRecordOrderLoss()
	const step = getSmartStep(currentQty)
	const newQty = Math.round((currentQty + step) * 10000) / 10000
	const limit = batchLimit(item)

	if (isStockItem && settingsStore.shouldEnforceStockValidation() && limit && newQty > limit) {
		showError(__('Only {0} available in batch {1}.', [limit, item.batch_no]))
		return
	}

	if (isStockItem && !item.has_serial_no && !item.has_batch_no && shouldCheckStock) {
		const availableStock = getItemAvailableStock(item)
		if (availableStock <= 0) {
			const currentShortfall = orderLossStore.getShortfall(item)
			const baseDemanded = item.ordered_qty || currentShortfall?.demanded_qty || item.quantity
			const step = getSmartStep(baseDemanded)
			const nextDemanded = baseDemanded + step
			if (settingsStore.shouldRecordOrderLoss()) {
				item.ordered_qty = nextDemanded
				captureShortfall(item, nextDemanded, item.quantity, "Qty Increment")
				emit("update-quantity", lineRef(item), nextDemanded, item.uom)
				return
				}
				captureShortfall(item, nextDemanded, item.quantity, "Qty Increment")
				showError(item.is_bundle
					? __('"{0}" cannot be incremented. Bundle quantity reaches 0.', [item.item_name])
					: __('"{0}" cannot be incremented. Quantity reaches 0.', [item.item_name]))
			return
			}
		}
	emit("update-quantity", lineRef(item), newQty, item.uom)
}

/**
 * Decrement item quantity using smart step.
 * Removes item if quantity would become zero or negative.
 *
 * @param {Object} item - Cart item to decrement
 */
function decrementQuantity(item) {
	const currentQty = getItemDisplayQty(item)
	const step = getSmartStep(currentQty)
	const newQty = Math.round((currentQty - step) * 10000) / 10000

	if (newQty <= 0) {
		// If quantity would be 0 or negative, remove the item
		emit("remove-item", lineRef(item), item.uom)
	} else {
		emit("update-quantity", lineRef(item), newQty, item.uom)
	}
}

/**
 * Update quantity from direct input (manual typing).
 * Allows any positive number during typing without rounding.
 *
 * @param {Object} item - Cart item to update
 * @param {String} value - New quantity value from input
 * @param {Event} [event] - The DOM input event
 */
function updateQuantity(item, value, event = null) {
	const qty = Number.parseFloat(value)
	// Allow any positive number during typing (don't round yet)
	if (!isNaN(qty) && qty > 0) {
		const isStockItem = item.is_stock_item !== false
		const shouldCheckStock = settingsStore.shouldEnforceStockValidation() || settingsStore.shouldRecordOrderLoss()
		const limit = batchLimit(item)

		if (isStockItem && limit && settingsStore.shouldEnforceStockValidation() && qty > limit) {
			showError(__('Only {0} available in batch {1}.', [limit, item.batch_no]))
			emit("update-quantity", lineRef(item), limit, item.uom)
			return
		}
		if (isStockItem && !limit && !item.has_serial_no && !item.has_batch_no && shouldCheckStock) {
			const availableStock = getItemAvailableStock(item)
			const maxAvailable = item.quantity + (availableStock || 0)
			if (qty > maxAvailable) {
				if (settingsStore.shouldRecordOrderLoss()) {
					// With loss tracking ON: record shortfall and emit requested quantity
					item.ordered_qty = qty
					captureShortfall(item, qty, maxAvailable, "Qty Update")
					emit("update-quantity", lineRef(item), qty, item.uom)
					return
				}

				// With loss tracking OFF: show error toast and clamp input
				showError(__('Cannot set quantity to {0} for "{1}". Only {2} available in stock.', [qty, item.item_name, Math.max(0, Math.floor(maxAvailable))]))
				const clamped = Math.max(0, Math.floor(maxAvailable))
				if (clamped > 0 && item.quantity !== clamped) {
					emit("update-quantity", lineRef(item), clamped, item.uom)
				}
				if (event?.target) {
					event.target.value = clamped
				}
				return
			}
		}

		item.ordered_qty = null
		emit("update-quantity", lineRef(item), qty, item.uom)
	}
}

function formatQtyNumber(val) {
	const num = Number(val) || 0
	return Number.isInteger(num)
		? num.toString()
		: num.toFixed(4).replace(/\.?0+$/, "")
}

function getItemOrderLoss(item) {
	if (!item?.item_code) return null
	const shortfall = orderLossStore.getShortfall(item)
	const sold = Number(item.quantity) || 0
	let demanded = 0

	if (item.ordered_qty !== undefined && item.ordered_qty !== null && Number(item.ordered_qty) > sold) {
		demanded = Number(item.ordered_qty)
	} else if (shortfall) {
		demanded = Number(shortfall.demanded_qty) || 0
	}

	const lost = Math.max(demanded - sold, 0)
	if (lost <= 0) return null

	return {
		sold,
		demanded,
		lost,
		text: `${formatQtyNumber(sold)}/${formatQtyNumber(demanded)} - ${formatQtyNumber(lost)}`,
		title: __("{0} sold, {1} loss, {2} ordered", [
			formatQtyNumber(sold),
			formatQtyNumber(lost),
			formatQtyNumber(demanded),
		]),
	}
}

/**
 * Handle quantity input blur - validate and round.
 * Called when user leaves the quantity input field.
 * - Removes item if quantity is 0 or invalid
 * - Rounds to 4 decimal places for consistency
 *
 * @param {Object} item - Cart item that lost focus
 * @param {Event} [event]
 */
function handleQuantityBlur(item, event = null) {
	const displayQty = getItemDisplayQty(item)
	if (!displayQty || displayQty <= 0) {
		emit("remove-item", lineRef(item), item.uom)
	} else {
		const roundedQty = Math.round(displayQty * 10000) / 10000
		if (roundedQty !== displayQty) {
			emit("update-quantity", lineRef(item), roundedQty, item.uom)
		}
	}
}

// ─────────────────────────────────────────────────────────────────────────────
// UOM (Unit of Measure) Functions
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Change item's unit of measure.
 * Updates via cart store and closes dropdown.
 *
 * @param {Object} item - Cart item to update
 * @param {String} newUom - New unit of measure (e.g., "Kg", "Box")
 */
async function handleUomChange(item, newUom) {
	await cartStore.changeItemUOM(lineRef(item), newUom)
	openUomDropdown.value = null // Close dropdown after selection
	// Also emit for parent component compatibility
	emit("update-uom", lineRef(item), newUom)
}

/**
 * Toggle UOM dropdown visibility. Keyed by line, or an item billed at two MRPs
 * opens both of its dropdowns at once.
 */
function toggleUomDropdown(ref) {
	openUomDropdown.value = openUomDropdown.value === ref ? null : ref
}

/**
 * Select a UOM from dropdown (convenience wrapper).
 *
 * @param {Object} item - Cart item
 * @param {String} uom - Selected UOM
 */
function selectUom(item, uom) {
	handleUomChange(item, uom)
}

// ─────────────────────────────────────────────────────────────────────────────
// Item Edit Dialog Functions
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Open the edit item dialog for an item.
 * Creates a copy of the item to avoid mutating the original.
 * Used for serial number items and advanced editing.
 *
 * @param {Object} item - Cart item to edit
 */
function openEditDialog(item) {
	selectedItem.value = { ...item }
	showEditDialog.value = true
}

/**
 * Handle item update from edit dialog.
 * Updates item via cart store and emits for parent compatibility.
 *
 * @param {Object} updatedItem - Updated item data from dialog
 */
async function handleUpdateItem(updatedItem) {
	// Use store method to update item
	await cartStore.updateItemDetails(lineRef(updatedItem), updatedItem)
	// Also emit for parent component compatibility
	emit("edit-item", updatedItem)
}

// ─────────────────────────────────────────────────────────────────────────────
// Event Handlers & Lifecycle
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Handle clicks outside interactive elements.
 * - Closes customer search dropdown when clicking outside
 * - Closes UOM dropdown when clicking outside
 *
 * @param {MouseEvent} event - Click event
 */
function handleOutsideClick(event) {
	const target = event.target

	// Close customer search if clicking outside
	if (
		customerSearchContainer.value &&
		target instanceof Node &&
		!customerSearchContainer.value.contains(target)
	) {
		customerSearch.value = ""

		// Restore previous customer if set and no customer selected
		if (previousCustomer.value && !props.customer) {
			emit("select-customer", previousCustomer.value)
			previousCustomer.value = null
		}
	}

	// Close UOM dropdown if clicking outside
	if (openUomDropdown.value !== null) {
		// Check if click is outside all UOM dropdowns
		const clickedInsideUomDropdown =
			target instanceof Element && target.closest(".group\\/uom")
		if (!clickedInsideUomDropdown) {
			openUomDropdown.value = null
		}
	}
}

/**
 * Component mounted - register global click listener.
 * Used for click-outside detection on dropdowns.
 */
onMounted(() => {
	if (typeof document === "undefined") return
	document.addEventListener("click", handleOutsideClick)
})

/**
 * Component unmounting - cleanup global click listener.
 * Prevents memory leaks by removing event listener.
 */
onBeforeUnmount(() => {
	if (typeof document === "undefined") return
	document.removeEventListener("click", handleOutsideClick)
})
</script>

<style scoped>
/*
 * Keep the scrollbar of the unreviewed-items list visible at all times.
 * Overlay scrollbars (macOS, some touch devices) hide until the user scrolls,
 * which makes a long list look complete when it is not.
 */
.unreviewed-scroll {
	scrollbar-width: thin;
	scrollbar-gutter: stable;
	scrollbar-color: #9ca3af #f3f4f6;
}
.unreviewed-scroll::-webkit-scrollbar {
	width: 8px;
}
.unreviewed-scroll::-webkit-scrollbar-track {
	background: #f3f4f6;
}
.unreviewed-scroll::-webkit-scrollbar-thumb {
	background: #9ca3af;
	border-radius: 4px;
}
</style>
