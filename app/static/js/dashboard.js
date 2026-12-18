(() => {
  const DASHBOARD_POLL_MS = 5000;
  let activeFilter = "";

  const ordersList = document.getElementById("orders-list");
  const filterPills = document.getElementById("filter-pills");
  const lastSync = document.getElementById("last-sync");

  const NEXT_ACTION = {
    PAID: { target: "COOKING", label: "🍳 Mulai Masak (COOKING)" },
    COOKING: { target: "READY", label: "🛎️ Tandai Siap (READY)" },
    READY: { target: "COMPLETED", label: "✅ Selesaikan (COMPLETED)" },
  };

  function formatIdr(amount) {
    return "Rp" + Number(amount || 0).toLocaleString("id-ID");
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = String(text || "");
    return div.innerHTML;
  }

  function formatTime(isoStr) {
    if (!isoStr) return "-";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return isoStr;
    return d.toLocaleString("id-ID", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function updateCounts(counts) {
    ["PAID", "COOKING", "READY", "COMPLETED"].forEach((st) => {
      const el = document.getElementById(`count-${st}`);
      if (el) el.textContent = counts && counts[st] !== undefined ? counts[st] : 0;
    });
  }

  function renderOrders(orders) {
    if (!orders || orders.length === 0) {
      ordersList.innerHTML =
        '<div class="empty-orders">Belum ada pesanan yang masuk untuk filter ini.</div>';
      return;
    }

    ordersList.innerHTML = orders
      .map((order) => {
        const itemsHtml = (order.items || [])
          .map(
            (it) =>
              `<li>${escapeHtml(it.menu_name)} &times; ${it.quantity} (${formatIdr(it.subtotal)})</li>`
          )
          .join("");

        const next = NEXT_ACTION[order.status];
        const actionBtn = next
          ? `<button class="btn-purple action-status-btn" data-id="${order.id}" data-target="${next.target}">${next.label}</button>`
          : "";

        return `
          <article class="order-card">
            <div class="order-meta">
              <div class="order-top">
                <span class="order-code">${escapeHtml(order.order_code)}</span>
                <span class="badge badge-${escapeHtml(order.status)}">${escapeHtml(order.status)}</span>
                <span style="font-size: 0.8rem; color: #6c6680;">${formatTime(order.updated_at)}</span>
              </div>
              <ul class="order-items-list">${itemsHtml}</ul>
              <div class="order-note">Catatan pelanggan: ${escapeHtml(order.customer_note || "-")}</div>
            </div>
            <div class="order-actions">
              <div class="order-total">${formatIdr(order.total_amount)}</div>
              ${actionBtn}
            </div>
          </article>
        `;
      })
      .join("");
  }

  async function fetchOrders() {
    const query = activeFilter ? `?status=${encodeURIComponent(activeFilter)}` : "";
    try {
      const resp = await fetch(`/api/dashboard/orders${query}`);
      if (!resp.ok) return;
      const data = await resp.json();
      updateCounts(data.counts);
      renderOrders(data.orders);
      lastSync.textContent = `Terakhir diperbarui: ${new Date().toLocaleTimeString("id-ID")}`;
    } catch (_err) {
      lastSync.textContent = "Menunggu koneksi server...";
    }
  }

  filterPills.addEventListener("click", (e) => {
    const btn = e.target.closest(".filter-pill");
    if (!btn) return;
    activeFilter = btn.dataset.status || "";
    filterPills.querySelectorAll(".filter-pill").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    fetchOrders();
  });

  ordersList.addEventListener("click", async (e) => {
    const btn = e.target.closest(".action-status-btn");
    if (!btn) return;
    const orderId = btn.dataset.id;
    const targetStatus = btn.dataset.target;

    btn.disabled = true;
    btn.textContent = "Memperbarui...";
    try {
      const resp = await fetch(`/api/orders/${orderId}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: targetStatus }),
      });
      if (!resp.ok) {
        const err = await resp.json();
        alert(err.detail || "Gagal mengubah status pesanan.");
      }
      await fetchOrders();
    } catch (_err) {
      alert("Koneksi gagal saat mengubah status pesanan.");
      btn.disabled = false;
    }
  });

  fetchOrders();
  setInterval(fetchOrders, DASHBOARD_POLL_MS);
})();
