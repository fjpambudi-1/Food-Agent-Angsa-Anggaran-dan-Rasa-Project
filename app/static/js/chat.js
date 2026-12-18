(() => {
  const SESSION_KEY = "food_agent_angsa_session_id";
  const POLL_INTERVAL_MS = 5000;

  function createFreshSessionId() {
    const sid = "angsa-" + Math.random().toString(36).slice(2, 10) + "-" + Date.now().toString(36);
    try {
      localStorage.removeItem(SESSION_KEY);
      sessionStorage.setItem(SESSION_KEY, sid);
    } catch (_err) {
      // Abaikan bila akses storage dibatasi browser
    }
    return sid;
  }

  // Buat session baru setiap kali halaman dimuat / di-refresh agar ruang chat langsung bersih
  const sessionId = createFreshSessionId();

  const chatMessages = document.getElementById("chat-messages");
  const chatEmptyHint = document.getElementById("chat-empty-hint");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("send-btn");
  const btnConfirm = document.getElementById("btn-confirm");
  const btnCancel = document.getElementById("btn-cancel");
  const btnCheckStatus = document.getElementById("btn-check-status");
  const statusMain = document.getElementById("status-main");
  const statusDetail = document.getElementById("status-detail");

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }

  function formatRichText(text) {
    const escaped = escapeHtml(text);
    return escaped
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\n/g, "<br />");
  }

  function appendBubble(role, text, isTyping = false) {
    if (chatEmptyHint) {
      chatEmptyHint.style.display = "none";
    }
    if (!isTyping && role === "assistant") {
      const sk = extractStatusKeyFromText(text);
      if (sk) {
        renderedStatusKeys.add(sk);
      }
    }
    const row = document.createElement("div");
    row.className = `bubble-row ${role}`;
    const bubble = document.createElement("div");
    bubble.className = isTyping ? "bubble typing" : "bubble";
    bubble.innerHTML = isTyping ? escapeHtml(text) : formatRichText(text);
    row.appendChild(bubble);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return row;
  }

  let lastOrderKey = null;
  let initialPollDone = true;
  const renderedStatusKeys = new Set();

  const LIVE_STATUS_CHAT_NOTES = {
    PAID: "💳 Pembayaran **LUNAS (PAID)**! Pesanan Anda telah masuk ke antrean Dapur Angsa.",
    COOKING: "👨‍🍳 **Sedang Dimasak (COOKING)** — Dapur Angsa sedang menyiapkan hidangan Anda.",
    READY: "🛎️ **Masakan Sudah Jadi & Siap Disajikan! (READY)** — Pesanan Anda sudah matang dan siap disajikan / diambil.",
    COMPLETED: "✅ **Pesanan Selesai (COMPLETED)** — Hidangan telah selesai disajikan. Terima kasih telah memesan di Food Agent Angsa!",
  };

  function extractStatusKeyFromText(text) {
    if (!text) return null;
    const raw = String(text);
    const codeMatch = raw.match(/Kode Order:\s*\*\*([A-Z0-9-]+)\*\*/);
    if (!codeMatch) return null;
    const code = codeMatch[1];
    for (const st of ["PAID", "COOKING", "READY", "COMPLETED"]) {
      if (raw.includes(`(${st})`)) {
        return `${code}:${st}`;
      }
    }
    return null;
  }

  async function syncMissingStatusMessagesFromHistory() {
    try {
      const resp = await fetch(`/api/chat/history?session_id=${encodeURIComponent(sessionId)}`);
      if (!resp.ok) return;
      const data = await resp.json();
      if (!Array.isArray(data.messages)) return;
      data.messages.forEach((m) => {
        if (m.role !== "assistant") return;
        const sk = extractStatusKeyFromText(m.content);
        if (sk && !renderedStatusKeys.has(sk)) {
          appendBubble("assistant", m.content);
        }
      });
    } catch (_err) {
      // Abaikan jika sinkronisasi riwayat gagal sesaat
    }
  }

  function renderOrderStatus(data) {
    if (!data || !data.has_order) {
      statusMain.textContent = "Belum ada pesanan";
      statusDetail.textContent = "Belum ada pesanan";
      return;
    }
    statusMain.textContent = data.status_label || "Belum ada pesanan";
    statusDetail.textContent = data.detail_label || "Belum ada pesanan";
  }

  async function fetchOrderStatus() {
    try {
      const resp = await fetch(`/api/orders/status?session_id=${encodeURIComponent(sessionId)}`);
      if (!resp.ok) return null;
      const data = await resp.json();
      renderOrderStatus(data);

      const currentKey =
        data && data.has_order && data.order
          ? `${data.order.order_code}:${data.order.status}`
          : null;

      if (initialPollDone && currentKey && currentKey !== lastOrderKey) {
        await syncMissingStatusMessagesFromHistory();
        if (!renderedStatusKeys.has(currentKey)) {
          const note = LIVE_STATUS_CHAT_NOTES[data.order.status];
          if (note) {
            appendBubble("assistant", `${note}\nKode Order: **${data.order.order_code}**`);
          }
        }
      } else if (!initialPollDone && currentKey && LIVE_STATUS_CHAT_NOTES[data.order.status]) {
        renderedStatusKeys.add(currentKey);
      }
      lastOrderKey = currentKey;
      initialPollDone = true;
      return data;
    } catch (_err) {
      return null;
    }
  }

  function setBusy(isBusy) {
    sendBtn.disabled = isBusy;
    btnConfirm.disabled = isBusy;
    btnCancel.disabled = isBusy;
    btnCheckStatus.disabled = isBusy;
  }

  chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const message = chatInput.value.trim();
    if (!message) return;

    appendBubble("user", message);
    chatInput.value = "";
    const typingEl = appendBubble("assistant", "Food Agent Angsa sedang meracik rekomendasi...", true);
    setBusy(true);

    try {
      const resp = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, message }),
      });
      const data = await resp.json();
      typingEl.remove();

      if (!resp.ok) {
        appendBubble("assistant", data.detail || "Terjadi kesalahan saat memproses pesan.");
      } else {
        appendBubble("assistant", data.reply);
        await fetchOrderStatus();
      }
    } catch (_err) {
      typingEl.remove();
      appendBubble("assistant", "Koneksi ke server terputus. Silakan coba lagi.");
    } finally {
      setBusy(false);
      chatInput.focus();
    }
  });

  btnCancel.addEventListener("click", async () => {
    setBusy(true);
    try {
      const resp = await fetch("/api/orders/cancel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId }),
      });
      const data = await resp.json();
      renderOrderStatus({
        has_order: false,
        status_label: data.status_label || "Belum ada pesanan",
        detail_label: data.detail_label || "Belum ada pesanan",
      });
      appendBubble("assistant", data.message || "Pesanan dibatalkan.");
    } catch (_err) {
      appendBubble("assistant", "Gagal membatalkan draf pesanan.");
    } finally {
      setBusy(false);
    }
  });

  btnCheckStatus.addEventListener("click", async () => {
    const data = await fetchOrderStatus();
    if (!data || !data.has_order) {
      appendBubble("assistant", "📦 Status pesanan saat ini: **Belum ada pesanan**.");
    } else {
      appendBubble(
        "assistant",
        `📦 Status pesanan saat ini: **${data.status_label}**\nRincian: ${data.detail_label}`
      );
    }
  });

  btnConfirm.addEventListener("click", async () => {
    setBusy(true);
    try {
      const resp = await fetch("/api/orders/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        appendBubble("assistant", data.detail || "Gagal mengonfirmasi pesanan.");
        return;
      }

      await fetchOrderStatus();
      appendBubble("assistant", data.message);

      const orderCode = data.order && data.order.order_code;
      if (window.snap && data.snap_token) {
        window.snap.pay(data.snap_token, {
          onSuccess: async () => {
            if (orderCode) {
              await fetch(`/api/orders/${encodeURIComponent(orderCode)}/sync-payment`, {
                method: "POST",
              });
            }
            await fetchOrderStatus();
            appendBubble(
              "assistant",
              "✅ Pembayaran berhasil diterima! Struk dan peringatan telah dikirim ke Dapur Angsa."
            );
          },
          onPending: async () => {
            await fetchOrderStatus();
            appendBubble("assistant", "⏳ Pembayaran sedang menunggu penyelesaian Anda.");
          },
          onError: async () => {
            await fetchOrderStatus();
            appendBubble("assistant", "❌ Pembayaran gagal diproses oleh Midtrans.");
          },
          onClose: async () => {
            if (orderCode) {
              await fetch(`/api/orders/${encodeURIComponent(orderCode)}/sync-payment`, {
                method: "POST",
              });
            }
            await fetchOrderStatus();
          },
        });
      } else if (data.snap_redirect_url) {
        window.open(data.snap_redirect_url, "_blank", "noopener,noreferrer");
      } else {
        appendBubble(
          "assistant",
          "⚠️ Midtrans Snap JS belum termuat (periksa MIDTRANS_CLIENT_KEY di .env)."
        );
      }
    } catch (_err) {
      appendBubble("assistant", "Gagal menghubungkan ke layanan pembayaran Midtrans.");
    } finally {
      setBusy(false);
    }
  });

  // Setiap halaman dimuat / di-refresh, tampilkan ruang chat kosong + mulai polling 5 detik
  renderOrderStatus(null);
  setInterval(fetchOrderStatus, POLL_INTERVAL_MS);
})();
