// Piyon Log - panel sunucusuyla konuşan küçük yardımcılar.
// Sunucu kullanıcıya gösterilebilir hataları {"ok": false, "error": "..."}
// olarak döner; burada hepsi Error'a çevrilir ki sayfalar tek bir
// try/catch ile mesajı gösterebilsin.

const PiyonHttp = (() => {
  async function parse(res) {
    let data = null;
    try {
      data = await res.json();
    } catch (e) {
      throw new Error(res.ok ? "Sunucudan geçersiz yanıt geldi." : `Geçersiz istek (${res.status}).`);
    }
    if (!res.ok || (data && data.ok === false)) {
      throw new Error((data && data.error) || "Sunucu hatası.");
    }
    return data;
  }

  async function get(url, params) {
    const qs = params ? `?${new URLSearchParams(params)}` : "";
    let res;
    try {
      res = await fetch(url + qs, { cache: "no-store" });
    } catch (e) {
      throw new Error("Panel sunucusuna ulaşılamadı.");
    }
    return parse(res);
  }

  async function post(url, body = {}) {
    let res;
    try {
      res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (e) {
      throw new Error("Panel sunucusuna ulaşılamadı.");
    }
    return parse(res);
  }

  async function stream(url, body = {}, onEvent = () => {}) {
    let res;
    try {
      res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (e) {
      throw new Error("Panel sunucusuna ulaşılamadı.");
    }
    const ctype = (res.headers.get("Content-Type") || "").toLowerCase();
    if (!res.ok || !ctype.includes("text/event-stream")) {
      return parse(res);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buf = "";
    let done = null;

    const handleBlock = (block) => {
      const lines = block.split(/\r?\n/);
      const dataLines = [];
      for (const line of lines) {
        if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
      }
      if (!dataLines.length) return;
      let ev;
      try {
        ev = JSON.parse(dataLines.join("\n"));
      } catch (e) {
        return;
      }
      if (ev.type === "error") throw new Error(ev.error || "Sunucu hatası.");
      if (ev.type === "done") done = ev;
      onEvent(ev);
    };

    try {
      while (true) {
        const { value, done: eof } = await reader.read();
        if (value) buf += decoder.decode(value, { stream: !eof });
        let sep;
        while ((sep = buf.search(/\r?\n\r?\n/)) !== -1) {
          const block = buf.slice(0, sep);
          buf = buf.slice(sep).replace(/^\r?\n\r?\n/, "");
          if (block.trim()) handleBlock(block);
        }
        if (eof) break;
      }
      if (buf.trim()) handleBlock(buf);
    } catch (e) {
      try {
        await reader.cancel();
      } catch (_) {}
      throw e;
    }

    if (!done) throw new Error("Akış tamamlanmadan kesildi.");
    return done;
  }

  return { get, post, stream };
})();

/** Panelin kullandığı uç noktalar (tek yerde; bkz. api.py). */
const PiyonApi = (() => {
  const { get, post, stream } = PiyonHttp;
  return {
    // yapay zekâ
    aiConfig: () => get("/api/ai/config"),
    saveAiConfig: (body) => post("/api/ai/config", body),
    saveAiOptions: (body) => post("/api/ai/options", body),
    testAi: () => post("/api/ai/test"),
    messageSources: () => get("/api/ai/sources"),
    // kind: day | week | month (özet) ya da diary (günlük yazısı)
    generateReport: (kind, date) => post("/api/ai/report", { kind, date }).then((d) => d.report),
    generateReportStream: (kind, date, onEvent) => stream("/api/ai/report/stream", { kind, date }, onEvent).then((d) => d.report),
    editReport: (kind, date, content) => post("/api/ai/report/edit", { kind, date, content }).then((d) => d.report),
    plan: (start) => get("/api/ai/plan", { start }).then((d) => d.plan),
    makePlan: (start) => post("/api/ai/plan", { start }).then((d) => d.plan),
    addPlanTask: (start, index) => post("/api/ai/plan/add", { start, index }).then((d) => d.plan),

    // günlük
    journalRange: (start, end) => get("/api/journal/range", { start, end }),
    saveJournalNote: (date, content) => post("/api/journal/note", { date, content }),

    // Piyon Planner
    plannerConfig: () => get("/api/planner/config"),
    savePlannerConfig: (body) => post("/api/planner/config", body),
    testPlanner: () => post("/api/planner/test"),
    connectPlanner: () => post("/api/planner/connect"),
    disconnectPlanner: () => post("/api/planner/disconnect"),
    plannerBoards: () => get("/api/planner/boards").then((d) => d.boards),
    plannerOverview: () => get("/api/planner/overview"),
    addPlannerTask: (title, dueDate, description = "") =>
      post("/api/planner/task", { title, due_date: dueDate, description }).then((d) => d.task),
    plannerTask: (id) => get(`/api/planner/task?id=${encodeURIComponent(id)}`),
    updatePlannerTask: (id, fields) => post("/api/planner/task/update", { id, fields }).then((d) => d.task),
    deletePlannerTask: (id) => post("/api/planner/task/delete", { id }),
    logPlannerHabit: (habitId, date, done) => post("/api/planner/habit", { habit_id: habitId, date, done }),
    addPlannerMoney: (body) => post("/api/planner/money", body).then((d) => d.transaction),
    deletePlannerMoney: (id) => post("/api/planner/money/delete", { id }),
    plannerToday: (date) => get("/api/planner/today", date ? { date } : null),
    startPlannerFocus: (body) => post("/api/planner/focus/start", body),
    pausePlannerFocus: (paused) => post("/api/planner/focus/pause", paused === undefined ? {} : { paused }),
    stopPlannerFocus: (complete = false, date = null) =>
      post("/api/planner/focus/stop", date ? { complete, date } : { complete }),
    closeDayReview: (date) => post("/api/planner/close-day", { date }),
    applyCloseDayProposal: (proposal) => post("/api/planner/close-day/apply", { proposal }).then((d) => d.proposal),
    analyticsPlanner: (days = 14) => get("/api/analytics/planner", { days }),

    // notlar
    notes: (q) => get("/api/notes", q ? { q } : null).then((d) => d.notes),
    note: (kind, id) => get("/api/notes/item", { kind, id }).then((d) => d.note),
    createNote: (title = "", content = "") => post("/api/notes/create", { title, content }).then((d) => d.note),
    updateNote: (id, fields) => post("/api/notes/update", { id, ...fields }),
    deleteNote: (id) => post("/api/notes/delete", { id }),

    // hafıza
    memory: () => get("/api/memory"),
    addMemory: (category, content) => post("/api/memory/add", { category, content }),
    updateMemory: (id, category, content) => post("/api/memory/update", { id, category, content }),
    deleteMemory: (id) => post("/api/memory/delete", { id }),
    tidyMemory: () => post("/api/memory/tidy", {}),

    // sohbet
    chatSessions: () => get("/api/chat/sessions").then((d) => d.sessions),
    chatMessages: (session) => get("/api/chat/messages", { session }).then((d) => d.messages),
    chatSend: (sessionId, text) => post("/api/chat/send", { session_id: sessionId, text }),
    chatSendStream: (sessionId, text, onEvent) => stream("/api/chat/stream", { session_id: sessionId, text }, onEvent),
    chatDelete: (sessionId) => post("/api/chat/delete", { session_id: sessionId }),
    chatProposal: (messageId, index) => post("/api/chat/proposal", { message_id: messageId, index }),

    // yedekleme ve Google Drive
    backupStatus: () => get("/api/backup"),
    setBackupPassword: (password) => post("/api/backup/password", { password }),
    setBackupOptions: (options) => post("/api/backup/options", options),
    runBackup: () => post("/api/backup/run"),
    driveBackups: () => get("/api/backup/drive").then((d) => d.files),
    restoreBackup: (body) => post("/api/backup/restore", body),
    cancelRestore: () => post("/api/backup/restore/cancel"),
    saveGoogleClient: (clientId, clientSecret) => post("/api/google/client", { client_id: clientId, client_secret: clientSecret }),
    connectGoogle: () => post("/api/google/connect"),
    disconnectGoogle: () => post("/api/google/disconnect"),
    restartApp: () => post("/api/app/restart"),
    notify: (title, message) => post("/api/notify", { title, message }),
    current: () => get("/api/current"),
  };
})();
