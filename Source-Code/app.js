(() => {
  "use strict";

  const statusLabels = {
    pending: "Pending",
    shipped: "Shipped",
    delivered: "Delivered",
    delayed: "Delayed",
    cancelled: "Cancelled",
  };
  const filterTitles = {
    all: "Recent deliveries",
    pending: "Pending orders",
    shipped: "Shipped orders",
    delivered: "Delivered shipments",
    delayed: "Delayed orders",
    cancelled: "Cancelled orders",
  };
  const pageTitles = {
    dashboard: "Dashboard",
    add_order: "Add Order",
    my_orders: "My Order",
    history: "Delivery History",
    analytics: "Analytics",
    reports: "Report",
    settings: "Settings",
  };
  const preferencesKey = "smart-delivery-preferences-v1";
  const elements = {
    lateCount: document.querySelector("#lateCount"),
    pendingCount: document.querySelector("#pendingCount"),
    deliveredCount: document.querySelector("#deliveredCount"),
    onTimeCount: document.querySelector("#onTimeCount"),
    totalCount: document.querySelector("#totalCount"),
    lateNavCount: document.querySelector("#lateNavCount"),
    lateFilterCount: document.querySelector("#lateFilterCount"),
    attentionCount: document.querySelector("#attentionCount"),
    attentionList: document.querySelector("#attentionList"),
    upcomingList: document.querySelector("#upcomingList"),
    notificationDot: document.querySelector("#notificationDot"),
    deliveryRows: document.querySelector("#deliveryRows"),
    resultCount: document.querySelector("#resultCount"),
    tableSummary: document.querySelector("#tableSummary"),
    emptyState: document.querySelector("#emptyState"),
    searchInput: document.querySelector("#searchInput"),
    deliveryForm: document.querySelector("#deliveryForm"),
    detailsDialog: document.querySelector("#detailsDialog"),
    detailsContent: document.querySelector("#detailsContent"),
    toast: document.querySelector("#toast"),
    connectionStatus: document.querySelector(".sync-status"),
    myOrderRows: document.querySelector("#myOrderRows"),
    myOrdersEmpty: document.querySelector("#myOrdersEmpty"),
    myOrdersTableSummary: document.querySelector("#myOrdersTableSummary"),
    myOrdersCount: document.querySelector("#myOrdersCount"),
    myOrdersSummary: document.querySelector("#myOrdersSummary"),
    myOrdersSearch: document.querySelector("#myOrdersSearch"),
    reportPending: document.querySelector("#reportPending"),
    reportShipped: document.querySelector("#reportShipped"),
    reportCancelled: document.querySelector("#reportCancelled"),
    historyRows: document.querySelector("#historyRows"),
    historyEmpty: document.querySelector("#historyEmpty"),
    historyTableSummary: document.querySelector("#historyTableSummary"),
    historyCount: document.querySelector("#historyCount"),
    historySummary: document.querySelector("#historySummary"),
    historySearch: document.querySelector("#historySearch"),
    historyPlatformFilter: document.querySelector("#historyPlatformFilter"),
    historyStatusFilter: document.querySelector("#historyStatusFilter"),
    historyFromDate: document.querySelector("#historyFromDate"),
    historyToDate: document.querySelector("#historyToDate"),
    historyDelayedOnly: document.querySelector("#historyDelayedOnly"),
    workspaceProfileName: document.querySelector("#workspaceProfileName"),
    workspaceAvatar: document.querySelector(".avatar-small"),
    workspaceNameInput: document.querySelector("#workspaceNameInput"),
    settingsForm: document.querySelector("#settingsForm"),
    settingsSaveNote: document.querySelector("#settingsSaveNote"),
    registrationForm: document.querySelector("#registrationForm"),
    registrationFeedback: document.querySelector("#registrationFeedback"),
    authShell: document.querySelector("#authShell"),
    authViews: document.querySelectorAll("[data-auth-view]"),
    appLayout: document.querySelector("#appLayout"),
    profileForm: document.querySelector("#profileForm"),
    profileSaveNote: document.querySelector("#profileSaveNote"),
    loginForm: document.querySelector("#loginForm"),
    loginFeedback: document.querySelector("#loginFeedback"),
    logoutButton: document.querySelector("#logoutButton"),
    complaintOrderSelect: document.querySelector("#complaintOrderSelect"),
    complaintPrepareButton: document.querySelector("#complaintPrepareButton"),
    complaintPdfButton: document.querySelector("#complaintPdfButton"),
    complaintSummary: document.querySelector("#complaintSummary"),
    platformSummaryRows: document.querySelector("#platformSummaryRows"),
    platformSummaryEmpty: document.querySelector("#platformSummaryEmpty"),
  };

  let deliveries = [];
  let dashboard = null;
  let analytics = null;
  let notifications = [];
  let charts = {};
  let activeFilter = "all";
  let activeOrderFilter = "open";
  let activePage = "dashboard";
  let preferences = readPreferences();
  let authenticatedUser = null;
  let editingOrderId = null;
  let editingReturnPage = "my_orders";
  let toastTimer;

  function dateOffset(days) {
    const date = new Date();
    date.setDate(date.getDate() + days);
    return toDateInputValue(date);
  }

  function toDateInputValue(date) {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  }

  async function apiRequest(path, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = { "Content-Type": "application/json", ...options.headers };
    if (!["GET", "HEAD", "OPTIONS"].includes(method) &&
      !path.startsWith("/api/auth/login") &&
      !path.startsWith("/api/auth/register")) {
      const csrfCookie = document.cookie.split("; ")
        .find((cookie) => cookie.startsWith("sdt_csrf="));
      if (csrfCookie) headers["X-CSRF-Token"] = decodeURIComponent(csrfCookie.slice("sdt_csrf=".length));
    }
    const response = await fetch(path, {
      ...options,
      credentials: "same-origin",
      headers,
    });
    if (!response.ok) {
      let message = `Request failed (${response.status}).`;
      try {
        const body = await response.json();
        if (typeof body.detail === "string") message = body.detail;
        else if (Array.isArray(body.detail)) {
          message = body.detail.map((issue) => issue.msg).join(" ");
        }
      } catch (error) {
        console.warn("The server returned an unreadable error response.", error);
      }
      const error = new Error(message);
      error.status = response.status;
      if (response.status === 401 &&
        !path.startsWith("/api/auth/login") &&
        !path.startsWith("/api/auth/register")) {
        showAuthView("login", false);
      }
      throw error;
    }
    return response.status === 204 ? null : response;
  }

  async function loadDashboard() {
    elements.connectionStatus.innerHTML = '<span class="status-pulse"></span> Connecting to database';
    try {
      const responses = await Promise.all([
        apiRequest("/api/dashboard"),
        apiRequest("/api/analytics"),
        apiRequest("/api/notifications"),
      ]);
      dashboard = await responses[0].json();
      analytics = await responses[1].json();
      notifications = await responses[2].json();
      deliveries = dashboard.deliveries;
      elements.connectionStatus.innerHTML = '<span class="status-pulse"></span> SQLite database connected';
      render();
      return true;
    } catch (error) {
      elements.connectionStatus.innerHTML = '<span class="status-pulse is-offline"></span> Database unavailable';
      showToast(`Could not load deliveries. Start the FastAPI server and try again. ${error.message}`);
      return false;
    }
  }

  function effectiveStatus(delivery) {
    return delivery.status;
  }

  function formatDate(value) {
    const date = new Date(`${value}T00:00:00`);
    return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(date);
  }

  function daysOverdue(delivery) {
    return Number(delivery.delay_days || 0);
  }

  function matchesSearch(delivery, query) {
    if (!query) return true;
    return [
      delivery.tracking_number,
      delivery.product_name,
      delivery.shopping_platform,
      delivery.product_category,
      delivery.order_date,
      delivery.expected_delivery_date,
      delivery.actual_delivery_date,
      delivery.order_notes,
      delivery.recipient,
      delivery.destination,
      delivery.carrier,
      statusLabels[effectiveStatus(delivery)],
    ].some((value) => typeof value === "string" && value.toLowerCase().includes(query));
  }

  function visibleDeliveries() {
    const query = elements.searchInput.value.trim().toLowerCase();
    return deliveries.filter((delivery) => (
      (activeFilter === "all" ||
        (activeFilter === "delayed"
          ? Number(delivery.delay_days || 0) > 0 || effectiveStatus(delivery) === "delayed"
          : effectiveStatus(delivery) === activeFilter)) &&
      matchesSearch(delivery, query)
    ));
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (character) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[character]);
  }

  function shipmentIcon() {
    return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 7.5 8-4 8 4v9l-8 4-8-4v-9Z"/><path d="m4.5 7.7 7.5 3.8 7.5-3.8M12 11.5v9"/></svg>';
  }

  function tableRowsMarkup(rows, variant = "default") {
    return rows.map((delivery) => {
      const status = effectiveStatus(delivery);
      const overdueDays = status === "delayed" ? daysOverdue(delivery) : 0;
      const deliveredLate = status === "delivered" && Number(delivery.delay_days || 0) > 0;
      const badgeStatus = deliveredLate ? "delayed" : status;
      const badgeText = deliveredLate
        ? `Delivered ${delivery.delay_days}d late`
        : statusLabels[status];
      const etaNote = status === "delayed"
        ? (overdueDays ? `Overdue by ${overdueDays} day${overdueDays === 1 ? "" : "s"}` : "Marked for follow-up")
        : status === "delivered" ? "Received"
          : status === "cancelled" ? "Cancelled"
            : status === "pending" ? "Awaiting shipment" : "Expected";
      if (variant === "history") {
        return `<tr>
          <td><div class="shipment-cell"><span class="shipment-mark">${shipmentIcon()}</span><span class="shipment-info"><strong class="shipment-id">${escapeHtml(delivery.tracking_number)}</strong><span class="shipment-carrier">${escapeHtml(delivery.product_name || "Order")}</span></span></div></td>
          <td><span class="recipient-info"><strong class="recipient-name">${escapeHtml(delivery.product_name || "Unspecified product")}</strong><span class="recipient-sub">${escapeHtml(delivery.shopping_platform || "Unspecified platform")}</span></span></td>
          <td>${delivery.order_date ? formatDate(delivery.order_date) : "—"}</td>
          <td><span class="eta-cell"><span class="eta-main">${formatDate(delivery.eta)}</span><span class="eta-sub">${delivery.actual_delivery_date ? `Actual ${formatDate(delivery.actual_delivery_date)}` : "Not delivered"}</span></span></td>
          <td><span class="status-badge status-${badgeStatus}">${escapeHtml(badgeText)}</span>${Number(delivery.delay_days || 0) > 0 ? `<span class="history-delay-note">${delivery.delay_days} delayed day${Number(delivery.delay_days) === 1 ? "" : "s"}</span>` : ""}</td>
          <td><div class="row-actions"><button class="row-action" type="button" data-action="details" data-id="${escapeHtml(delivery.tracking_number)}">View</button><button class="row-action" type="button" data-action="pdf" data-id="${escapeHtml(delivery.tracking_number)}">PDF</button><button class="row-action" type="button" data-action="edit" data-id="${escapeHtml(delivery.tracking_number)}">Edit</button></div></td>
        </tr>`;
      }
      return `<tr>
        <td><div class="shipment-cell"><span class="shipment-mark">${shipmentIcon()}</span><span class="shipment-info"><strong class="shipment-id">${escapeHtml(delivery.tracking_number)}</strong><span class="shipment-carrier">${delivery.order_date ? formatDate(delivery.order_date) : "Order"}</span></span></div></td>
        <td><span class="recipient-info"><strong class="recipient-name">${escapeHtml(delivery.product_name || "Unspecified product")}</strong><span class="recipient-sub">${escapeHtml(delivery.shopping_platform || "Unspecified platform")}</span></span></td>
        <td class="destination-cell">${escapeHtml(delivery.product_category || "—")}</td>
        <td><span class="eta-cell"><span class="eta-main">${formatDate(delivery.eta)}</span><span class="eta-sub${status === "delayed" ? " is-overdue" : ""}">${etaNote}</span></span></td>
        <td><span class="status-badge status-${badgeStatus}">${escapeHtml(badgeText)}</span></td>
        <td><div class="row-actions"><button class="row-action" type="button" data-action="details" data-id="${escapeHtml(delivery.tracking_number)}">View</button><button class="row-action" type="button" data-action="pdf" data-id="${escapeHtml(delivery.tracking_number)}">PDF</button><button class="row-action" type="button" data-action="edit" data-id="${escapeHtml(delivery.tracking_number)}">Edit</button>${!["delivered", "cancelled"].includes(status) ? `<button class="row-action complete-action" type="button" data-action="complete" data-id="${escapeHtml(delivery.tracking_number)}">Complete</button>` : ""}</div></td>
      </tr>`;
    }).join("");
  }

  function renderTable(rows, tbody, emptyState, summary, label, variant = "default") {
    tbody.innerHTML = tableRowsMarkup(rows, variant);
    emptyState.hidden = rows.length > 0;
    tbody.hidden = rows.length === 0;
    summary.textContent = `Showing ${rows.length} of ${deliveries.length} ${deliveries.length === 1 ? "delivery" : "deliveries"}${label ? ` · ${label}` : ""}`;
  }

  function renderRows(rows) {
    renderTable(rows, elements.deliveryRows, elements.emptyState, elements.tableSummary);
    elements.resultCount.textContent = rows.length;
  }

  function renderOrderPages() {
    const orderQuery = elements.myOrdersSearch.value.trim().toLowerCase();
    const openOrders = deliveries.filter((delivery) => (
      effectiveStatus(delivery) !== "delivered" &&
      effectiveStatus(delivery) !== "cancelled" &&
      (activeOrderFilter === "open" || effectiveStatus(delivery) === activeOrderFilter) &&
      matchesSearch(delivery, orderQuery)
    ));
    const historyQuery = elements.historySearch.value.trim().toLowerCase();
    const historyPlatform = elements.historyPlatformFilter.value.toLowerCase();
    const historyStatus = elements.historyStatusFilter.value;
    const historyFrom = elements.historyFromDate.value;
    const historyTo = elements.historyToDate.value;
    const history = deliveries.filter((delivery) => {
      const status = effectiveStatus(delivery);
      const delayed = Number(delivery.delay_days || 0) > 0 || status === "delayed";
      return matchesSearch(delivery, historyQuery) &&
        (!historyPlatform || String(delivery.shopping_platform || "").toLowerCase() === historyPlatform) &&
        (!historyStatus || (historyStatus === "delayed" ? delayed : status === historyStatus)) &&
        (!elements.historyDelayedOnly.checked || delayed) &&
        (!historyFrom || String(delivery.order_date || "") >= historyFrom) &&
        (!historyTo || String(delivery.order_date || "") <= historyTo);
    });
    renderTable(openOrders, elements.myOrderRows, elements.myOrdersEmpty, elements.myOrdersTableSummary, "active");
    renderTable(history, elements.historyRows, elements.historyEmpty, elements.historyTableSummary, "all orders", "history");
    elements.myOrdersCount.textContent = openOrders.length;
    elements.myOrdersSummary.textContent = `${openOrders.length} active ${openOrders.length === 1 ? "order" : "orders"} in this view.`;
    elements.historyCount.textContent = history.length;
    elements.historySummary.textContent = `${history.length} recorded ${history.length === 1 ? "order" : "orders"} match your filters.`;

    document.querySelectorAll("[data-order-filter]").forEach((button) => {
      const selected = button.dataset.orderFilter === activeOrderFilter;
      button.classList.toggle("is-selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
  }

  function renderAttention(lateDeliveries) {
    elements.attentionCount.textContent = lateDeliveries.length;
    if (!lateDeliveries.length) {
      elements.attentionList.innerHTML = '<div class="attention-empty"><strong>You’re all caught up</strong><span>No late deliveries need attention.</span></div>';
      return;
    }

    elements.attentionList.innerHTML = lateDeliveries.map((delivery) => `
      <button class="attention-item" type="button" data-action="details" data-id="${escapeHtml(delivery.tracking_number)}">
        <span class="attention-symbol">${shipmentIcon()}</span>
        <span class="attention-copy"><strong class="attention-name">${escapeHtml(delivery.recipient)} · ${escapeHtml(delivery.destination)}</strong><span class="attention-meta">${escapeHtml(delivery.tracking_number)} · ${escapeHtml(delivery.carrier)}</span></span>
        <span class="attention-age">${delivery.eta < dateOffset(0) ? `${daysOverdue(delivery)}d late` : "Follow up"}</span>
      </button>`).join("");
  }

  function renderPerformance(performance) {
    const maximum = Math.max(1, ...performance.map((day) => day.on_time + day.late));
    const markup = performance.map((day) => {
      const onTimeHeight = day.on_time ? Math.max(4, (day.on_time / maximum) * 88) : 0;
      const lateHeight = day.late ? Math.max(4, (day.late / maximum) * 88) : 0;
      const label = day.date === dateOffset(0) ? "TODAY" : day.label;
      return `<div class="bar-group${day.date === dateOffset(0) ? " is-today" : ""}">
        <div class="bar-pair"><i class="bar-on" style="height:${onTimeHeight}%"></i><i class="bar-delay" style="height:${lateHeight}%"></i></div>
        <span>${label}</span>
      </div>`;
    }).join("");
    document.querySelectorAll(".chart-bars").forEach((chart) => {
      chart.innerHTML = markup;
      chart.closest(".chart").setAttribute(
        "aria-label",
        performance.map((day) => `${day.label}: ${day.on_time} on time, ${day.late} late`).join("; "),
      );
    });
  }

  function renderNotifications(items) {
    if (!items.length) {
      elements.upcomingList.innerHTML = '<p class="upcoming-empty">You have no overdue orders or upcoming delivery reminders.</p>';
      return;
    }
    elements.upcomingList.innerHTML = items.map((notification) => `
      <button class="upcoming-item" type="button" data-action="details" data-id="${escapeHtml(notification.order_id)}">
        <span><strong>${escapeHtml(notification.order_id)}</strong><small>${escapeHtml(notification.platform || "Unspecified platform")}</small></span>
        <span class="upcoming-date${notification.kind === "delayed" ? " is-overdue" : ""}">${escapeHtml(notification.message)}</span>
      </button>`).join("");
  }

  function renderFilterOptions() {
    const currentPlatform = elements.historyPlatformFilter.value;
    const platforms = [...new Set(deliveries.map((item) => item.shopping_platform).filter(Boolean))]
      .sort((first, second) => first.localeCompare(second));
    elements.historyPlatformFilter.innerHTML = '<option value="">All platforms</option>' +
      platforms.map((platform) => `<option value="${escapeHtml(platform)}">${escapeHtml(platform)}</option>`).join("");
    elements.historyPlatformFilter.value = platforms.includes(currentPlatform) ? currentPlatform : "";

    const lateOrders = deliveries.filter((item) => Number(item.delay_days || 0) > 0);
    const selectedOrder = elements.complaintOrderSelect.value;
    elements.complaintOrderSelect.innerHTML = '<option value="">Select a delayed order</option>' +
      lateOrders.map((item) => `<option value="${escapeHtml(item.tracking_number)}">${escapeHtml(item.tracking_number)} · ${escapeHtml(item.shopping_platform || "Unspecified platform")} · ${item.delay_days}d late</option>`).join("");
    elements.complaintOrderSelect.value = lateOrders.some((item) => item.tracking_number === selectedOrder) ? selectedOrder : "";
  }

  function renderAnalytics() {
    if (!analytics) return;
    const metrics = analytics.metrics;
    document.querySelector("#analyticsAverageDelay").textContent = metrics.average_delay_days;
    document.querySelector("#analyticsTotalDelayedDays").textContent = metrics.total_delayed_days;
    document.querySelector("#analyticsOnTimeRate").textContent = `${metrics.on_time_percentage}%`;
    document.querySelector("#analyticsMostDelayed").textContent = metrics.most_delayed_platform || "—";
    elements.platformSummaryRows.innerHTML = analytics.platforms.map((platform) => `
      <tr><td>${escapeHtml(platform.platform)}</td><td>${platform.total_orders}</td><td>${platform.delayed_orders}</td>
      <td>${platform.on_time_orders}</td><td>${platform.average_delay_days} days</td><td>${platform.on_time_percentage}%</td></tr>
    `).join("");
    elements.platformSummaryEmpty.hidden = analytics.platforms.length > 0;
    if (!window.Chart) {
      document.querySelectorAll(".chart-canvas-wrap").forEach((container) => {
        container.innerHTML = '<p class="chart-unavailable">Charts are unavailable. Check your connection and reload to load Chart.js.</p>';
      });
      return;
    }
    Object.values(charts).forEach((chart) => chart.destroy());
    const statusDistribution = analytics.status_distribution;
    charts.status = new Chart(document.querySelector("#statusChart"), {
      type: "doughnut",
      data: {
        labels: ["Pending", "Shipped", "Delivered", "Delayed", "Cancelled"],
        datasets: [{
          data: ["pending", "shipped", "delivered", "delayed", "cancelled"].map((key) => statusDistribution[key]),
          backgroundColor: ["#92b6e8", "#3b82f6", "#31a876", "#ec9a48", "#c5cfdb"],
          borderWidth: 0,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } },
    });
    charts.platform = new Chart(document.querySelector("#platformChart"), {
      type: "bar",
      data: {
        labels: analytics.platforms.map((item) => item.platform),
        datasets: [{
          label: "Delayed orders",
          data: analytics.platforms.map((item) => item.delayed_orders),
          backgroundColor: "#e9a058",
          borderRadius: 5,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
        plugins: { legend: { display: false } },
      },
    });
    charts.performance = new Chart(document.querySelector("#performanceChart"), {
      type: "line",
      data: {
        labels: analytics.performance_trend.map((item) => item.month),
        datasets: [
          { label: "On time", data: analytics.performance_trend.map((item) => item.on_time), borderColor: "#3478e5", backgroundColor: "#3478e51a", tension: 0.3 },
          { label: "Delayed", data: analytics.performance_trend.map((item) => item.delayed), borderColor: "#e09a4d", backgroundColor: "#e09a4d1a", tension: 0.3 },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  function renderSummaries() {
    const delayed = deliveries.filter((delivery) => (
      Number(delivery.delay_days || 0) > 0 || effectiveStatus(delivery) === "delayed"
    )).length;
    const pending = deliveries.filter((delivery) => effectiveStatus(delivery) === "pending").length;
    const shipped = deliveries.filter((delivery) => effectiveStatus(delivery) === "shipped").length;
    const delivered = deliveries.filter((delivery) => effectiveStatus(delivery) === "delivered").length;
    const cancelled = deliveries.filter((delivery) => effectiveStatus(delivery) === "cancelled").length;
    document.querySelector("#reportTotal").textContent = deliveries.length;
    document.querySelector("#reportPending").textContent = pending;
    document.querySelector("#reportShipped").textContent = shipped;
    document.querySelector("#reportLate").textContent = delayed;
    document.querySelector("#reportDelivered").textContent = delivered;
    document.querySelector("#reportCancelled").textContent = cancelled;
  }

  function render() {
    if (!dashboard) return;
    const { counts, attention, performance } = dashboard;
    elements.lateCount.textContent = counts.delayed;
    elements.pendingCount.textContent = counts.pending;
    elements.deliveredCount.textContent = counts.delivered;
    elements.onTimeCount.textContent = counts.on_time;
    elements.totalCount.textContent = counts.total;
    elements.lateNavCount.textContent = counts.delayed;
    elements.lateFilterCount.textContent = counts.delayed;
    elements.notificationDot.hidden = counts.delayed === 0 || !preferences.lateAlertsEnabled;
    renderAttention(attention);
    renderNotifications(notifications);
    renderPerformance(performance);
    renderFilterOptions();
    renderAnalytics();
    renderSummaries();
    renderRows(visibleDeliveries());
    renderOrderPages();

    document.querySelectorAll("[data-filter]").forEach((button) => {
      const selected = button.dataset.filter === activeFilter;
      button.classList.toggle("is-selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
  }

  function openDetails(id) {
    const delivery = deliveries.find((item) => item.tracking_number === id);
    if (!delivery) return;
    const status = effectiveStatus(delivery);
    elements.detailsContent.innerHTML = `
      <div class="details-top"><span class="details-mark">${shipmentIcon()}</span><button class="dialog-close" type="button" data-close-dialog aria-label="Close dialog">×</button></div>
      <p class="details-id">${escapeHtml(delivery.tracking_number)}</p>
      <h2 class="details-name" id="detailsTitle">${escapeHtml(delivery.product_name || delivery.recipient || "Order details")}</h2>
      <p class="details-destination">${escapeHtml(delivery.shopping_platform || delivery.destination || "Shopping platform not specified")}</p>
      <div class="details-status-row"><span class="details-label">Current status</span><span class="status-badge status-${status}">${statusLabels[status]}</span></div>
      <div class="details-grid">
        <div><span class="details-label">Product</span><strong class="details-value">${escapeHtml(delivery.product_name || "Not specified")}</strong></div>
        <div><span class="details-label">Shopping platform</span><strong class="details-value">${escapeHtml(delivery.shopping_platform || "Not specified")}</strong></div>
        <div><span class="details-label">Product category</span><strong class="details-value">${escapeHtml(delivery.product_category || "Not specified")}</strong></div>
        <div><span class="details-label">Order date</span><strong class="details-value">${delivery.order_date ? formatDate(delivery.order_date) : "Not specified"}</strong></div>
        <div><span class="details-label">Expected delivery</span><strong class="details-value">${delivery.expected_delivery_date ? formatDate(delivery.expected_delivery_date) : formatDate(delivery.eta)}</strong></div>
        <div><span class="details-label">Actual delivery</span><strong class="details-value">${delivery.actual_delivery_date ? formatDate(delivery.actual_delivery_date) : "Not delivered"}</strong></div>
        <div class="details-note"><span class="details-label">Order notes</span><strong class="details-value">${escapeHtml(delivery.order_notes || "No notes")}</strong></div>
        <div><span class="details-label">Carrier</span><strong class="details-value">${escapeHtml(delivery.carrier || "Not specified")}</strong></div>
        <div><span class="details-label">Added to tracker</span><strong class="details-value">${formatDate(delivery.created_at)}</strong></div>
        <div><span class="details-label">Delivery status</span><strong class="details-value">${Number(delivery.delay_days || 0) > 0 ? `Late by ${daysOverdue(delivery)} day${daysOverdue(delivery) === 1 ? "" : "s"}` : statusLabels[status]}</strong></div>
      </div>
      <div class="details-footer"><button class="button button-danger" type="button" data-action="delete" data-id="${escapeHtml(delivery.tracking_number)}">Delete order</button><span class="details-footer-spacer"></span><button class="button button-secondary" type="button" data-close-dialog>Close</button><button class="button button-secondary" type="button" data-action="edit" data-id="${escapeHtml(delivery.tracking_number)}">Edit order</button>${!["delivered", "cancelled"].includes(status) ? `<button class="button button-primary" type="button" data-action="complete" data-id="${escapeHtml(delivery.tracking_number)}">Mark delivered</button>` : ""}</div>`;
    elements.detailsDialog.showModal();
  }

  function setFilter(filter) {
    activeFilter = filter;
    document.querySelector("#deliveriesTitle").textContent = filterTitles[filter] || filterTitles.all;
    render();
  }

  function setPage(page, updateHash = true) {
    if (!Object.prototype.hasOwnProperty.call(pageTitles, page)) page = "dashboard";
    activePage = page;
    document.querySelectorAll("[data-page-view]").forEach((view) => {
      view.hidden = view.dataset.pageView !== page;
    });
    document.querySelectorAll(".nav-link[data-page]").forEach((button) => {
      const selected = button.dataset.page === (page === "register" ? "settings" : page);
      button.classList.toggle("is-active", selected);
      button.setAttribute("aria-current", selected ? "page" : "false");
    });
    document.querySelector("#pageBreadcrumb").textContent = pageTitles[page];
    if (updateHash && location.hash !== `#${page}`) history.pushState(null, "", `#${page}`);
  }

  function resetOrderForm() {
    elements.deliveryForm.reset();
    elements.deliveryForm.elements.order_date.value = dateOffset(0);
    elements.deliveryForm.elements.eta.value = dateOffset(1);
    editingOrderId = null;
    document.querySelector("#addOrderTitle").textContent = "Add Order";
    document.querySelector("#orderFormTitle").textContent = "Order details";
    document.querySelector("#submitOrderButton").textContent = "Save order";
    document.querySelector("#cancelOrderFormButton").textContent = "Clear form";
  }

  function editDelivery(id) {
    const delivery = deliveries.find((item) => item.tracking_number === id);
    if (!delivery) return;
    editingOrderId = delivery.tracking_number;
    editingReturnPage = activePage;
    elements.deliveryForm.elements.tracking.value = delivery.tracking_number;
    elements.deliveryForm.elements.product_name.value = delivery.product_name || "";
    elements.deliveryForm.elements.shopping_platform.value = delivery.shopping_platform || "";
    elements.deliveryForm.elements.product_category.value = delivery.product_category || "";
    elements.deliveryForm.elements.order_date.value = delivery.order_date || delivery.created_at || dateOffset(0);
    elements.deliveryForm.elements.eta.value = delivery.expected_delivery_date || delivery.eta;
    elements.deliveryForm.elements.actual_delivery_date.value = delivery.actual_delivery_date || "";
    elements.deliveryForm.elements.status.value = delivery.status;
    elements.deliveryForm.elements.recipient.value = delivery.recipient;
    elements.deliveryForm.elements.destination.value = delivery.destination;
    elements.deliveryForm.elements.carrier.value = delivery.carrier;
    elements.deliveryForm.elements.order_notes.value = delivery.order_notes || "";
    document.querySelector("#addOrderTitle").textContent = "Edit Order";
    document.querySelector("#orderFormTitle").textContent = `Edit ${delivery.tracking_number}`;
    document.querySelector("#submitOrderButton").textContent = "Update order";
    document.querySelector("#cancelOrderFormButton").textContent = "Cancel editing";
    if (elements.detailsDialog.open) elements.detailsDialog.close();
    setPage("add_order");
    document.querySelector("#pageBreadcrumb").textContent = "Edit Order";
  }

  function cancelOrderForm() {
    const returnPage = editingOrderId ? editingReturnPage : null;
    resetOrderForm();
    if (returnPage) setPage(returnPage);
  }

  async function addDelivery(event) {
    event.preventDefault();
    if (!elements.deliveryForm.reportValidity()) return;
    const formData = new FormData(elements.deliveryForm);
    const actualDeliveryDate = String(formData.get("actual_delivery_date") || "").trim();
    const payload = {
      tracking_number: String(formData.get("tracking")).trim() || null,
      product_name: String(formData.get("product_name")).trim(),
      shopping_platform: String(formData.get("shopping_platform")).trim(),
      product_category: String(formData.get("product_category")).trim(),
      order_date: String(formData.get("order_date")),
      actual_delivery_date: actualDeliveryDate || null,
      order_notes: String(formData.get("order_notes")).trim() || null,
      recipient: String(formData.get("recipient")).trim(),
      destination: String(formData.get("destination")).trim(),
      carrier: String(formData.get("carrier")).trim(),
      eta: String(formData.get("eta")),
      status: actualDeliveryDate ? "delivered" : String(formData.get("status")),
    };
    const submitButton = elements.deliveryForm.querySelector('button[type="submit"]');
    const orderBeingEdited = editingOrderId;
    submitButton.disabled = true;
    try {
      const path = orderBeingEdited
        ? `/api/deliveries/${encodeURIComponent(orderBeingEdited)}`
        : "/api/deliveries";
      await apiRequest(path, {
        method: orderBeingEdited ? "PUT" : "POST",
        body: JSON.stringify(payload),
      });
      resetOrderForm();
      activeOrderFilter = "open";
      setPage(payload.status === "delivered" ? "history" : "my_orders");
      if (await loadDashboard()) {
        showToast(
          orderBeingEdited
            ? "Order updated in your SQLite database."
            : "Order added to your SQLite database.",
        );
      } else {
        showToast(
          orderBeingEdited
            ? "Order was updated, but the dashboard could not refresh."
            : "Order was created, but the dashboard could not refresh.",
        );
      }
    } catch (error) {
      showToast(error.message);
    } finally {
      submitButton.disabled = false;
    }
  }

  async function completeDelivery(id) {
    const delivery = deliveries.find((item) => item.tracking_number === id);
    if (!delivery || ["delivered", "cancelled"].includes(delivery.status)) return;
    try {
      await apiRequest(`/api/deliveries/${encodeURIComponent(id)}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: "delivered" }),
      });
      if (elements.detailsDialog.open) elements.detailsDialog.close();
      if (await loadDashboard()) {
        showToast(`${id} marked as delivered.`);
      } else {
        showToast(`${id} was updated, but the dashboard could not refresh.`);
      }
    } catch (error) {
      showToast(error.message);
    }
  }

  async function deleteDelivery(id) {
    if (!window.confirm(`Delete order ${id}? This cannot be undone.`)) return;
    try {
      await apiRequest(`/api/deliveries/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (elements.detailsDialog.open) elements.detailsDialog.close();
      if (await loadDashboard()) {
        showToast(`${id} deleted.`);
      } else {
        showToast(`${id} was deleted, but the dashboard could not refresh.`);
      }
    } catch (error) {
      showToast(error.message);
    }
  }

  async function exportCsv(statusFilter = activeFilter, searchValue = elements.searchInput.value.trim()) {
    const parameters = new URLSearchParams();
    if (statusFilter !== "all") parameters.set("status", statusFilter);
    if (searchValue) parameters.set("search", searchValue);
    const encodedParameters = parameters.toString();
    const query = encodedParameters ? `?${encodedParameters}` : "";
    try {
      const response = await apiRequest(`/api/reports/deliveries.csv${query}`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `smart-delivery-report-${dateOffset(0)}.csv`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      showToast("Delivery report exported.");
    } catch (error) {
      showToast(`Could not export the report. ${error.message}`);
    }
  }

  async function downloadPdf(path, filename) {
    try {
      const response = await apiRequest(path);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      showToast("PDF report downloaded.");
    } catch (error) {
      showToast(`Could not download the PDF report. ${error.message}`);
    }
  }

  async function prepareComplaint() {
    const trackingNumber = elements.complaintOrderSelect.value;
    if (!trackingNumber) {
      showToast("Select a delayed order first.");
      return;
    }
    elements.complaintPrepareButton.disabled = true;
    try {
      const response = await apiRequest(`/api/complaints/${encodeURIComponent(trackingNumber)}`);
      const result = await response.json();
      elements.complaintSummary.value = result.summary;
      elements.complaintPdfButton.disabled = false;
      showToast("Complaint summary prepared from your order history.");
    } catch (error) {
      elements.complaintSummary.value = "";
      elements.complaintPdfButton.disabled = true;
      showToast(error.message);
    } finally {
      elements.complaintPrepareButton.disabled = false;
    }
  }

  function readPreferences() {
    const defaults = { workspaceName: "Operations team", lateAlertsEnabled: true, compactTables: false };
    try {
      const stored = JSON.parse(localStorage.getItem(preferencesKey) || "null");
      if (!stored || typeof stored !== "object") return defaults;
      return {
        workspaceName: typeof stored.workspaceName === "string" && stored.workspaceName.trim()
          ? stored.workspaceName.trim()
          : defaults.workspaceName,
        lateAlertsEnabled: typeof stored.lateAlertsEnabled === "boolean"
          ? stored.lateAlertsEnabled
          : defaults.lateAlertsEnabled,
        compactTables: typeof stored.compactTables === "boolean" ? stored.compactTables : defaults.compactTables,
      };
    } catch (error) {
      console.warn("Saved workspace preferences could not be read.", error);
      return defaults;
    }
  }

  function applyPreferences() {
    const profileName = authenticatedUser ? authenticatedUser.name : preferences.workspaceName;
    elements.workspaceProfileName.textContent = profileName;
    elements.workspaceAvatar.setAttribute("aria-label", profileName);
    elements.workspaceAvatar.textContent = profileName.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
    document.body.classList.toggle("compact-tables", preferences.compactTables);
    elements.notificationDot.hidden = !preferences.lateAlertsEnabled ||
      !dashboard || dashboard.counts.delayed === 0;
    elements.workspaceNameInput.value = preferences.workspaceName;
    elements.settingsForm.elements.lateAlertsEnabled.checked = preferences.lateAlertsEnabled;
    elements.settingsForm.elements.compactTables.checked = preferences.compactTables;
  }

  function fillProfileForm(user) {
    elements.profileForm.elements.name.value = user.name;
    elements.profileForm.elements.email.value = user.email;
  }

  async function saveProfile(event) {
    event.preventDefault();
    if (!elements.profileForm.reportValidity()) return;
    const formData = new FormData(elements.profileForm);
    const submitButton = elements.profileForm.querySelector('button[type="submit"]');
    elements.profileSaveNote.classList.remove("is-error");
    elements.profileSaveNote.textContent = "Saving profile…";
    submitButton.disabled = true;
    try {
      const response = await apiRequest("/api/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({
          name: String(formData.get("name")).trim(),
          email: String(formData.get("email")).trim(),
        }),
      });
      authenticatedUser = await response.json();
      fillProfileForm(authenticatedUser);
      applyPreferences();
      elements.profileSaveNote.textContent = "Profile changes saved to your account.";
      showToast("Your profile has been updated.");
    } catch (error) {
      elements.profileSaveNote.classList.add("is-error");
      elements.profileSaveNote.textContent = error.message;
    } finally {
      submitButton.disabled = false;
    }
  }

  function savePreferences(event) {
    event.preventDefault();
    const workspaceName = elements.workspaceNameInput.value.trim();
    if (!workspaceName) {
      elements.workspaceNameInput.focus();
      showToast("Enter a workspace name before saving.");
      return;
    }
    preferences = {
      workspaceName,
      lateAlertsEnabled: elements.settingsForm.elements.lateAlertsEnabled.checked,
      compactTables: elements.settingsForm.elements.compactTables.checked,
    };
    try {
      localStorage.setItem(preferencesKey, JSON.stringify(preferences));
      applyPreferences();
      elements.settingsSaveNote.textContent = "Settings saved on this device.";
      showToast("Workspace settings saved.");
    } catch (error) {
      console.error("Workspace settings could not be saved.", error);
      showToast("Settings could not be saved in this browser. Check its storage permissions.");
    }
  }

  function validateRegistrationConfirmation() {
    const password = elements.registrationForm.elements.password.value;
    const confirmation = elements.registrationForm.elements.password_confirmation;
    confirmation.setCustomValidity(
      confirmation.value && confirmation.value !== password ? "Passwords do not match." : "",
    );
  }

  async function registerUser(event) {
    event.preventDefault();
    validateRegistrationConfirmation();
    if (!elements.registrationForm.reportValidity()) return;
    const formData = new FormData(elements.registrationForm);
    const payload = {
      name: String(formData.get("name")).trim(),
      email: String(formData.get("email")).trim(),
      password: String(formData.get("password")),
      password_confirmation: String(formData.get("password_confirmation")),
    };
    const submitButton = elements.registrationForm.querySelector('button[type="submit"]');
    elements.registrationFeedback.hidden = true;
    submitButton.disabled = true;
    try {
      const response = await apiRequest("/api/auth/register", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const user = await response.json();
      elements.registrationForm.reset();
      elements.registrationForm.elements.password_confirmation.setCustomValidity("");
      elements.loginForm.elements.email.value = user.email;
      elements.registrationFeedback.hidden = true;
      showAuthView("login");
      elements.loginFeedback.classList.remove("is-error");
      elements.loginFeedback.textContent = "Account created. Sign in with your new credentials.";
      elements.loginFeedback.hidden = false;
    } catch (error) {
      elements.registrationFeedback.classList.add("is-error");
      elements.registrationFeedback.textContent = error.message;
      elements.registrationFeedback.hidden = false;
      showToast(error.message);
    } finally {
      submitButton.disabled = false;
    }
  }

  function showAuthView(view, updateHash = true) {
    authenticatedUser = null;
    dashboard = null;
    deliveries = [];
    elements.appLayout.hidden = true;
    elements.authShell.hidden = false;
    elements.authViews.forEach((authView) => {
      authView.hidden = authView.dataset.authView !== view;
    });
    if (updateHash && location.hash !== `#${view}`) history.replaceState(null, "", `#${view}`);
  }

  function showAuthenticatedApp(user) {
    authenticatedUser = user;
    elements.authShell.hidden = true;
    elements.appLayout.hidden = false;
    fillProfileForm(user);
    elements.profileSaveNote.classList.remove("is-error");
    elements.profileSaveNote.textContent = "Your profile is saved to your account.";
    applyPreferences();
    const requestedPage = location.hash.slice(1);
    setPage(Object.prototype.hasOwnProperty.call(pageTitles, requestedPage) ? requestedPage : "dashboard", false);
  }

  async function loginUser(event) {
    event.preventDefault();
    if (!elements.loginForm.reportValidity()) return;
    const formData = new FormData(elements.loginForm);
    const submitButton = elements.loginForm.querySelector('button[type="submit"]');
    elements.loginFeedback.hidden = true;
    submitButton.disabled = true;
    try {
      const response = await apiRequest("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: String(formData.get("email")).trim(),
          password: String(formData.get("password")),
        }),
      });
      const result = await response.json();
      elements.loginForm.reset();
      showAuthenticatedApp(result.user);
      if (await loadDashboard()) showToast(`Signed in as ${result.user.name}.`);
    } catch (error) {
      elements.loginFeedback.classList.add("is-error");
      elements.loginFeedback.textContent = error.message;
      elements.loginFeedback.hidden = false;
    } finally {
      submitButton.disabled = false;
    }
  }

  async function logoutUser() {
    elements.logoutButton.disabled = true;
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
      elements.detailsDialog.close();
      elements.loginFeedback.hidden = true;
      showAuthView("login");
      showToast("You have signed out.");
    } catch (error) {
      showToast(`Could not sign out. ${error.message}`);
    } finally {
      elements.logoutButton.disabled = false;
    }
  }

  function showToast(message) {
    window.clearTimeout(toastTimer);
    elements.toast.textContent = message;
    elements.toast.classList.add("is-visible");
    toastTimer = window.setTimeout(() => elements.toast.classList.remove("is-visible"), 3500);
  }

  document.querySelectorAll("[data-page]").forEach((button) => {
    button.addEventListener("click", () => setPage(button.dataset.page));
  });
  document.querySelectorAll("[data-page-link]").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.quickFilter) activeOrderFilter = button.dataset.quickFilter;
      setPage(button.dataset.pageLink);
      renderOrderPages();
    });
  });
  document.querySelectorAll("[data-filter]").forEach((button) => {
    button.addEventListener("click", () => setFilter(button.dataset.filter));
  });
  document.querySelectorAll("[data-order-filter]").forEach((button) => {
    button.addEventListener("click", () => {
      activeOrderFilter = button.dataset.orderFilter;
      renderOrderPages();
    });
  });
  document.querySelector("#exportButton").addEventListener("click", () => exportCsv());
  document.querySelector("#reportExportButton").addEventListener("click", () => {
    exportCsv(document.querySelector("#reportStatusFilter").value, "");
  });
  document.querySelector("#reportPdfButton").addEventListener("click", () => {
    const statusFilter = document.querySelector("#reportStatusFilter").value;
    const query = statusFilter === "all" ? "" : `?status=${encodeURIComponent(statusFilter)}`;
    downloadPdf(`/api/reports/deliveries.pdf${query}`, `smart-delivery-history-${dateOffset(0)}.pdf`);
  });
  elements.complaintPrepareButton.addEventListener("click", prepareComplaint);
  elements.complaintPdfButton.addEventListener("click", () => {
    const id = elements.complaintOrderSelect.value;
    if (id) downloadPdf(`/api/reports/complaints/${encodeURIComponent(id)}.pdf`, `complaint-evidence-${id}.pdf`);
  });
  elements.complaintOrderSelect.addEventListener("change", () => {
    elements.complaintSummary.value = "";
    elements.complaintPdfButton.disabled = true;
  });
  elements.deliveryForm.addEventListener("submit", addDelivery);
  document.querySelector("#cancelOrderFormButton").addEventListener("click", cancelOrderForm);
  elements.profileForm.addEventListener("submit", saveProfile);
  elements.settingsForm.addEventListener("submit", savePreferences);
  elements.loginForm.addEventListener("submit", loginUser);
  elements.logoutButton.addEventListener("click", logoutUser);
  elements.registrationForm.addEventListener("submit", registerUser);
  document.querySelectorAll("[data-auth-switch]").forEach((button) => {
    button.addEventListener("click", () => {
      elements.loginFeedback.hidden = true;
      elements.registrationFeedback.hidden = true;
      showAuthView(button.dataset.authSwitch);
    });
  });
  elements.registrationForm.elements.password.addEventListener("input", validateRegistrationConfirmation);
  elements.registrationForm.elements.password_confirmation.addEventListener("input", validateRegistrationConfirmation);
  elements.registrationForm.addEventListener("input", () => {
    elements.registrationFeedback.hidden = true;
  });
  resetOrderForm();
  elements.searchInput.addEventListener("input", () => renderRows(visibleDeliveries()));
  elements.myOrdersSearch.addEventListener("input", renderOrderPages);
  elements.historySearch.addEventListener("input", renderOrderPages);
  [
    elements.historyPlatformFilter,
    elements.historyStatusFilter,
    elements.historyFromDate,
    elements.historyToDate,
    elements.historyDelayedOnly,
  ].forEach((input) => input.addEventListener("input", renderOrderPages));
  document.querySelector("#historyExportButton").addEventListener("click", () => {
    exportCsv("all", "");
  });
  window.addEventListener("hashchange", () => {
    if (authenticatedUser) setPage(location.hash.slice(1), false);
    else showAuthView(location.hash === "#register" ? "register" : "login", false);
  });
  document.addEventListener("click", (event) => {
    const closeButton = event.target.closest("[data-close-dialog]");
    if (closeButton) {
      closeButton.closest("dialog").close();
      return;
    }
    const action = event.target.closest("[data-action]");
    if (!action) return;
    if (action.dataset.action === "details") openDetails(action.dataset.id);
    if (action.dataset.action === "edit") editDelivery(action.dataset.id);
    if (action.dataset.action === "complete") completeDelivery(action.dataset.id);
    if (action.dataset.action === "delete") deleteDelivery(action.dataset.id);
    if (action.dataset.action === "pdf") {
      const id = action.dataset.id;
      downloadPdf(`/api/reports/deliveries/${encodeURIComponent(id)}.pdf`, `delivery-${id}.pdf`);
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey ||
      elements.detailsDialog.open ||
      ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
    event.preventDefault();
    if (activePage === "my_orders") elements.myOrdersSearch.focus();
    else if (activePage === "history") elements.historySearch.focus();
    else elements.searchInput.focus();
  });

  async function initializeAuthentication() {
    try {
      const response = await apiRequest("/api/auth/session");
      const result = await response.json();
      showAuthenticatedApp(result.user);
      await loadDashboard();
    } catch (error) {
      if (error.status !== 401) {
        elements.loginFeedback.classList.add("is-error");
        elements.loginFeedback.textContent = `Could not reach the authentication service. ${error.message}`;
        elements.loginFeedback.hidden = false;
      }
      showAuthView(location.hash === "#register" ? "register" : "login", false);
    }
  }

  applyPreferences();
  initializeAuthentication();

  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("./service-worker.js").catch((error) => {
        console.warn("Offline app-shell caching is unavailable.", error);
      });
    });
  }
})();
