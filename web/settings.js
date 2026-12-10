// Piyon Log - Ayarlar sayfasının bağlantı bölümleri:
//   Yapay zekâ     sağlayıcı (Ollama / DeepSeek / özel), model, anahtar ve
//                  aç/kapa seçenekleri (metin gönder, otomatik özet, hafıza)
//   Günlük yazısı  hangi uygulama / sitede yazdıklarım günlüğe katılsın
//                  (WhatsApp, Telegram…) ve kendiliğinden yazılsın mı
//   Piyon Planner  tek tıkla bağlanma (tarayıcıda onay), hesap ve pano seçimi
// Anahtarlar panele hiçbir zaman geri gönderilmez; sadece "kayıtlı" bilgisi
// gelir. Sürüm / veri klasörü / tema kısmı app.js'tedir.

const PiyonSettings = (() => {
  const $ = (id) => document.getElementById(id);

  function feedback(node, text, ok) {
    node.hidden = !text;
    node.textContent = text || "";
    node.classList.toggle("ai-error", !ok);
  }

  // --- yapay zekâ ---

  const ai = {
    provider: $("ai-provider"),
    baseUrl: $("ai-base-url"),
    model: $("ai-model"),
    apiKey: $("ai-api-key"),
    clearKey: $("ai-clear-key"),
    includeText: $("ai-include-text"),
    autoDaily: $("ai-auto-daily"),
    autoMemory: $("ai-auto-memory"),
    privacy: $("ai-privacy"),
    save: $("ai-save"),
    test: $("ai-test"),
    feedback: $("ai-feedback"),
  };
  let aiConfig = null;

  function updatePrivacyNote() {
    const preset = aiConfig && aiConfig.presets[ai.provider.value];
    let host = "";
    try {
      host = new URL(ai.baseUrl.value).hostname;
    } catch (e) {
      host = "";
    }
    const local = ["localhost", "127.0.0.1", "::1"].includes(host);
    const textNote = ai.includeText.checked
      ? "Yazdığın metinler ve notların da gönderilir."
      : "Yazdığın metinler ve notların gönderilmez.";
    ai.privacy.textContent = local
      ? "Yerel model: hiçbir veri bilgisayardan çıkmaz."
      : `Özetlerken ve sohbette pencere başlıkları, sekme adresleri, süreler, hafıza ve Planner görevleri ${host || "sağlayıcıya"} gönderilir. ${textNote}`;
    ai.privacy.classList.toggle("ai-privacy-online", !local);
    ai.apiKey.placeholder = aiConfig && aiConfig.has_key
      ? "kayıtlı — değiştirmek için yeni anahtar yaz"
      : preset && preset.needs_key ? "API anahtarı (gerekli)" : "API anahtarı (gerekmiyorsa boş bırak)";
  }

  function fillAi() {
    ai.provider.innerHTML = "";
    for (const [id, preset] of Object.entries(aiConfig.presets)) ai.provider.appendChild(new Option(preset.label, id));
    ai.provider.value = aiConfig.provider || "deepseek";
    const preset = aiConfig.presets[ai.provider.value];
    ai.baseUrl.value = aiConfig.base_url || preset.base_url;
    ai.model.value = aiConfig.model || preset.model;
    ai.apiKey.value = "";
    ai.clearKey.hidden = !aiConfig.has_key;
    ai.includeText.checked = !!aiConfig.include_text;
    ai.autoDaily.checked = !!aiConfig.auto_daily;
    ai.autoMemory.checked = !!aiConfig.auto_memory;
    updatePrivacyNote();
  }

  async function saveAi(extra = {}) {
    try {
      aiConfig = await PiyonApi.saveAiConfig({
        provider: ai.provider.value,
        base_url: ai.baseUrl.value,
        model: ai.model.value,
        api_key: ai.apiKey.value,
        include_text: ai.includeText.checked,
        auto_daily: ai.autoDaily.checked,
        auto_memory: ai.autoMemory.checked,
        ...extra,
      });
    } catch (e) {
      feedback(ai.feedback, e.message, false);
      return false;
    }
    fillAi();
    feedback(ai.feedback, "Kaydedildi.", true);
    return true;
  }

  ai.provider.addEventListener("change", () => {
    const preset = aiConfig.presets[ai.provider.value];
    ai.baseUrl.value = preset.base_url;
    ai.model.value = preset.model;
    updatePrivacyNote();
  });
  ai.baseUrl.addEventListener("input", updatePrivacyNote);
  ai.includeText.addEventListener("change", updatePrivacyNote);
  ai.save.addEventListener("click", () => saveAi());
  ai.clearKey.addEventListener("click", () => saveAi({ clear_key: true }));
  ai.test.addEventListener("click", async () => {
    if (!(await saveAi())) return;
    feedback(ai.feedback, "Deneniyor…", true);
    try {
      feedback(ai.feedback, (await PiyonApi.testAi()).message, true);
    } catch (e) {
      feedback(ai.feedback, e.message, false);
    }
  });

  // --- günlük yazısı: yazdıklarımın kaynakları ---
  // Seçim (ve "kendiliğinden yaz") değişir değişmez kaydedilir.

  const { el } = PiyonCards;
  const src = {
    list: $("src-list"),
    autoDiary: $("ai-auto-diary"),
    privacy: $("src-privacy"),
    feedback: $("src-feedback"),
  };
  let lookbackDays = 30;

  const KIND_TAGS = { note: "Piyon Log", site: "site", app: "uygulama" };

  function amount(chars) {
    return chars >= 1000 ? `${Math.round(chars / 1000)} bin karakter` : `${chars} karakter`;
  }

  function sourceRow(s) {
    const row = el("label", "src-row");
    const box = el("input");
    box.type = "checkbox";
    box.value = s.id;
    box.checked = s.selected;
    box.addEventListener("change", () => saveOptions({ message_sources: selectedSources() }));
    const usage = s.days ? `son ${lookbackDays} günde ${s.days} gün · ${amount(s.chars)}` : `son ${lookbackDays} günde yazı yok`;
    // sitede alan adı yazılır (adı farklıysa); uygulamada exe adı sadece ipucunda
    const meta = [s.kind === "site" && s.detail !== s.name ? s.detail : "", usage].filter(Boolean).join(" · ");
    if (s.detail) row.title = s.detail;
    row.append(
      box,
      el("span", "src-name", s.name),
      el("span", `src-tag${s.messaging ? " src-tag-msg" : ""}`, s.messaging ? "mesajlaşma" : KIND_TAGS[s.kind] || ""),
      el("span", "src-meta", meta)
    );
    return row;
  }

  const selectedSources = () => [...src.list.querySelectorAll("input:checked")].map((b) => b.value);

  function updateSourcesNote() {
    const n = aiConfig ? aiConfig.message_sources.length : 0;
    let host = "";
    try {
      host = new URL(aiConfig.base_url).hostname;
    } catch (e) {
      host = "";
    }
    src.privacy.classList.toggle("ai-privacy-online", n > 0 && !(aiConfig && aiConfig.is_local));
    if (!n) {
      src.privacy.textContent = "Hiçbir yer seçili değil: günlük yazısı yalnızca günün kaydından (pencere başlıkları, süreler) yazılır.";
    } else if (aiConfig.is_local) {
      src.privacy.textContent = `Seçtiğin ${n} yerdeki yazdıkların günlük yazısı için yerel modele verilir; bilgisayardan çıkmaz.`;
    } else {
      src.privacy.textContent =
        `Seçtiğin ${n} yerdeki yazdıkların (sansürden geçmiş hâliyle) yalnızca günlük yazısı için ${host || "sağlayıcıya"} gönderilir. ` +
        "Mesajlarında geçen kişilerin adları ve onlarla ilgili yazdıkların da bu metnin içindedir.";
    }
  }

  async function saveOptions(options) {
    try {
      aiConfig = await PiyonApi.saveAiOptions(options);
    } catch (e) {
      feedback(src.feedback, e.message, false);
      return;
    }
    updateSourcesNote();
    feedback(src.feedback, "Kaydedildi.", true);
  }

  async function loadSources() {
    src.autoDiary.checked = !!(aiConfig && aiConfig.auto_diary);
    updateSourcesNote();
    let data;
    try {
      data = await PiyonApi.messageSources();
    } catch (e) {
      feedback(src.feedback, e.message, false);
      return;
    }
    lookbackDays = data.lookback_days || lookbackDays;
    src.list.innerHTML = "";
    for (const s of data.sources) src.list.appendChild(sourceRow(s));
    if (data.sources.length <= 1) {
      src.list.appendChild(el("div", "src-empty", `Son ${lookbackDays} günde hiçbir uygulamada yazı kaydı yok.`));
    }
  }

  src.autoDiary.addEventListener("change", () => saveOptions({ auto_diary: src.autoDiary.checked }));

  // --- Piyon Planner ---
  // "Planner'a bağlan" tarayıcıda Planner'ı açar; kullanıcı orada "İzin
  // ver"e basınca tarayıcı bu bilgisayardaki panele döner ve bağlantı kurulur
  // (bkz. planner.py). Bu arada kart, bağlantının kurulmasını bekler.

  const pl = {
    status: $("pl-status"),
    off: $("pl-off"),
    on: $("pl-on"),
    connect: $("pl-connect"),
    wait: $("pl-wait"),
    account: $("pl-account"),
    board: $("pl-board"),
    test: $("pl-test"),
    disconnect: $("pl-disconnect"),
    upgrade: $("pl-upgrade"),
    reconnect: $("pl-reconnect"),
    feedback: $("pl-feedback"),
    webUrl: $("pl-web-url"),
    apiUrl: $("pl-url"),
    saveUrls: $("pl-save-urls"),
  };
  const CONNECT_WAIT_MS = 10 * 60 * 1000;
  const CONNECT_POLL_MS = 2000;
  let waitTimer = null;

  function stopWaiting(text = "", ok = true) {
    clearInterval(waitTimer);
    waitTimer = null;
    pl.connect.disabled = false;
    feedback(pl.wait, text, ok);
  }

  async function fillPlanner(cfg) {
    pl.status.textContent = cfg.configured ? "bağlı" : "bağlı değil";
    pl.status.classList.toggle("pl-on", cfg.configured);
    pl.off.hidden = cfg.configured;
    pl.on.hidden = !cfg.configured;
    pl.webUrl.value = cfg.web_url || "";
    pl.apiUrl.value = cfg.api_url || "";
    pl.upgrade.hidden = !cfg.needs_reconnect;
    if (!cfg.configured) return;
    stopWaiting();
    pl.account.textContent = cfg.email || "bağlı";
    await fillBoards(cfg.board_id);
  }

  async function fillBoards(selected) {
    let boards = [];
    try {
      boards = await PiyonApi.plannerBoards();
    } catch (e) {
      feedback(pl.feedback, e.message, false);
    }
    if (!boards.some((b) => b.id === selected)) boards.unshift({ id: selected, name: selected });
    pl.board.innerHTML = "";
    for (const b of boards) {
      const option = el("option", "", b.role === "viewer" ? `${b.name} (yalnızca görüntüleme)` : b.name);
      option.value = b.id;
      pl.board.appendChild(option);
    }
    pl.board.value = selected;
  }

  async function waitForConnection() {
    const startedAt = Date.now();
    clearInterval(waitTimer);
    waitTimer = setInterval(async () => {
      if (Date.now() - startedAt > CONNECT_WAIT_MS) {
        stopWaiting("Süre doldu. Yeniden \"Planner'a bağlan\"a basabilirsin.", false);
        return;
      }
      let cfg;
      try {
        cfg = await PiyonApi.plannerConfig();
      } catch (e) {
        return; // bir sonraki denemede
      }
      if (cfg.connect_error) {
        stopWaiting(cfg.connect_error, false);
      } else if (cfg.configured) {
        await fillPlanner(cfg);
        feedback(pl.feedback, "Bağlandı ✓", true);
      }
    }, CONNECT_POLL_MS);
  }

  async function startConnect() {
    feedback(pl.feedback, "", true);
    pl.connect.disabled = true;
    try {
      await PiyonApi.connectPlanner();
    } catch (e) {
      stopWaiting(e.message, false);
      return;
    }
    feedback(pl.wait, "Tarayıcında Piyon Planner açıldı. Orada \"İzin ver\"e bas; bağlantı kurulunca burası kendiliğinden güncellenir…", true);
    waitForConnection();
  }

  pl.connect.addEventListener("click", startConnect);

  // Eski ("basic") bağlantı: önce kes, sonra yeni izinlerle bağlan
  pl.reconnect.addEventListener("click", async () => {
    try {
      await fillPlanner(await PiyonApi.disconnectPlanner());
    } catch (e) {
      feedback(pl.feedback, e.message, false);
      return;
    }
    startConnect();
  });

  pl.board.addEventListener("change", async () => {
    try {
      await PiyonApi.savePlannerConfig({ board_id: pl.board.value });
      feedback(pl.feedback, "Pano kaydedildi.", true);
    } catch (e) {
      feedback(pl.feedback, e.message, false);
    }
  });

  pl.test.addEventListener("click", async () => {
    feedback(pl.feedback, "Deneniyor…", true);
    try {
      feedback(pl.feedback, (await PiyonApi.testPlanner()).message, true);
    } catch (e) {
      feedback(pl.feedback, e.message, false);
    }
  });

  pl.disconnect.addEventListener("click", async () => {
    if (!confirm("Planner bağlantısı kesilsin mi? Piyon Log görevlerini artık göremez; istediğinde yeniden bağlanırsın.")) return;
    try {
      await fillPlanner(await PiyonApi.disconnectPlanner());
      feedback(pl.feedback, "Bağlantı kesildi.", true);
    } catch (e) {
      feedback(pl.feedback, e.message, false);
    }
  });

  pl.saveUrls.addEventListener("click", async () => {
    try {
      await fillPlanner(await PiyonApi.savePlannerConfig({ web_url: pl.webUrl.value, api_url: pl.apiUrl.value }));
      feedback(pl.feedback, "Adresler kaydedildi.", true);
    } catch (e) {
      feedback(pl.feedback, e.message, false);
    }
  });

  return {
    /** Ayarlar sayfası her açıldığında çağrılır. */
    async load() {
      feedback(ai.feedback, "", true);
      feedback(src.feedback, "", true);
      feedback(pl.feedback, "", true);
      try {
        aiConfig = await PiyonApi.aiConfig();
        fillAi();
      } catch (e) {
        feedback(ai.feedback, e.message, false);
      }
      await loadSources();
      try {
        fillPlanner(await PiyonApi.plannerConfig());
      } catch (e) {
        feedback(pl.feedback, e.message, false);
      }
    },
  };
})();
