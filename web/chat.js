// Piyon Log - "Sohbet" sayfası: kayıtların, günlüğün ve Planner'ın
// üstünde yapay zekâyla konuşma. Model gerektiğinde geçmişe bakar (gün
// ayrıntısı, aralık özeti, arama, Planner görevleri) ve görev önerebilir;
// öneriler kart olarak gelir, "Planner'a ekle" ile tek tıkla eklenir.
// Sohbetlerden öğrendikleri Hafıza'ya yazılır (bkz. memory.py).

const PiyonChat = (() => {
  const { el } = PiyonCards;
  const $ = (id) => document.getElementById(id);
  const ui = {
    create: $("chat-new"),
    sessions: $("chat-sessions"),
    thread: $("chat-thread"),
    form: $("chat-form"),
    input: $("chat-input"),
    send: $("chat-send"),
  };

  const SUGGESTIONS = [
    "Bu hafta zamanım nereye gitti? Kısaca anlat.",
    "Yarın için bana bir plan öner.",
    "Geçen ay en çok hangi projede çalıştım, nasıl ilerledi?",
    "Gecikmiş görevlerim neler, hangisinden başlamalıyım?",
    "Odaklandığım saatler hangileri? Ona göre günümü nasıl kurayım?",
  ];

  const st = { sessions: [], sessionId: null, messages: [], sending: false, aiConfigured: true };

  // --- oturum listesi ---

  function renderSessions() {
    ui.sessions.innerHTML = "";
    if (!st.sessions.length) {
      ui.sessions.appendChild(el("div", "split-empty", "Henüz sohbet yok."));
      return;
    }
    for (const s of st.sessions) {
      const row = el("div", "split-item chat-session");
      if (s.id === st.sessionId) row.classList.add("active");
      const when = new Date(s.updated_at);
      row.append(
        el("div", "split-item-title", s.title || "Sohbet"),
        el("div", "split-item-meta", isNaN(when) ? "" : when.toLocaleString("tr-TR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))
      );
      const del = el("button", "chat-session-del", "✕");
      del.type = "button";
      del.title = "Sohbeti sil";
      del.addEventListener("click", async (e) => {
        e.stopPropagation();
        if (!confirm("Bu sohbet silinsin mi?")) return;
        await PiyonApi.chatDelete(s.id);
        if (s.id === st.sessionId) newChat();
        loadSessions();
      });
      row.appendChild(del);
      row.addEventListener("click", () => openSession(s.id));
      ui.sessions.appendChild(row);
    }
  }

  async function loadSessions() {
    try {
      st.sessions = await PiyonApi.chatSessions();
    } catch (e) {
      st.sessions = [];
    }
    renderSessions();
  }

  // --- mesajlar ---

  function proposals(message) {
    const items = (message.extra && message.extra.proposals) || [];
    if (!items.length) return null;
    const box = el("div", "chat-proposals");
    items.forEach((item, index) => {
      box.appendChild(
        PiyonCards.proposal(item, {
          onAdd: async () => {
            const res = await PiyonApi.chatProposal(message.id, index);
            message.extra.proposals = res.proposals;
          },
        })
      );
    });
    return box;
  }

  function bubble(message) {
    const row = el("div", `chat-msg chat-${message.role}`);
    const body = el("div", "chat-bubble");
    if (message.role === "assistant") {
      body.classList.add("md-body");
      body.innerHTML = PiyonMarkdown.render(message.content);
    } else {
      body.textContent = message.content;
    }
    row.appendChild(body);
    const cards = proposals(message);
    if (cards) row.appendChild(cards);
    return row;
  }

  function welcome() {
    const box = el("div", "chat-welcome");
    box.appendChild(el("div", "chat-welcome-title", "Piyon Log'a sor"));
    box.appendChild(
      el(
        "div",
        "chat-welcome-text",
        "Kayıtlarına, günlüğüne, notlarına ve Piyon Planner görevlerine bakarak cevap verir; seni Hafıza'dan tanır. Plan isteyebilir, görev önerisini tek tıkla Planner'a ekleyebilirsin."
      )
    );
    if (!st.aiConfigured) {
      box.appendChild(PiyonCards.hint("Önce yapay zekâyı ayarla.", "Ayarlar →", () => setPage("settings")));
      return box;
    }
    const chips = el("div", "chat-suggestions");
    for (const text of SUGGESTIONS) {
      const chip = el("button", "chat-chip", text);
      chip.type = "button";
      chip.addEventListener("click", () => send(text));
      chips.appendChild(chip);
    }
    box.appendChild(chips);
    return box;
  }

  function renderThread() {
    ui.thread.innerHTML = "";
    if (!st.messages.length) ui.thread.appendChild(welcome());
    for (const m of st.messages) ui.thread.appendChild(bubble(m));
    ui.thread.scrollTop = ui.thread.scrollHeight;
  }

  async function openSession(id) {
    st.sessionId = id;
    renderSessions();
    try {
      st.messages = await PiyonApi.chatMessages(id);
    } catch (e) {
      st.messages = [];
    }
    renderThread();
    ui.input.focus();
  }

  function newChat() {
    st.sessionId = null;
    st.messages = [];
    renderSessions();
    renderThread();
    ui.input.focus();
  }

  async function send(text) {
    text = (text || "").trim();
    if (!text || st.sending) return;
    st.sending = true;
    ui.send.disabled = true;
    ui.input.value = "";
    autoGrow();

    const welcomeBox = ui.thread.querySelector(".chat-welcome");
    if (welcomeBox) welcomeBox.remove();
    ui.thread.appendChild(bubble({ role: "user", content: text }));
    const thinking = el("div", "chat-msg chat-assistant chat-thinking");
    thinking.appendChild(el("div", "chat-bubble", "düşünüyor… (gerekirse kayıtlarına bakıyor)"));
    ui.thread.appendChild(thinking);
    ui.thread.scrollTop = ui.thread.scrollHeight;

    try {
      const res = await PiyonApi.chatSend(st.sessionId, text);
      const isNew = st.sessionId !== res.session_id;
      st.sessionId = res.session_id;
      st.messages.push(res.user, res.assistant);
      thinking.replaceWith(bubble(res.assistant));
      if (isNew) loadSessions();
    } catch (e) {
      thinking.replaceWith(Object.assign(el("div", "chat-msg chat-error"), { textContent: e.message }));
      ui.input.value = text; // tekrar denemek kolay olsun
    } finally {
      st.sending = false;
      ui.send.disabled = false;
      ui.thread.scrollTop = ui.thread.scrollHeight;
      ui.input.focus();
    }
  }

  // --- yazma kutusu ---

  function autoGrow() {
    ui.input.style.height = "auto";
    ui.input.style.height = `${Math.min(180, ui.input.scrollHeight + 2)}px`;
  }

  ui.input.addEventListener("input", autoGrow);
  ui.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(ui.input.value);
    }
  });
  ui.form.addEventListener("submit", (e) => {
    e.preventDefault();
    send(ui.input.value);
  });
  ui.create.addEventListener("click", newChat);

  return {
    /** Sayfa her açıldığında çağrılır. */
    async load() {
      try {
        st.aiConfigured = (await PiyonApi.aiConfig()).configured;
      } catch (e) {
        st.aiConfigured = true;
      }
      await loadSessions();
      if (!st.messages.length) renderThread();
      ui.input.focus();
    },
  };
})();
