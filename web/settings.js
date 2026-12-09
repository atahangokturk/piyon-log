// Piyon Log - Ayarlar sayfasının bağlantı bölümleri:
//   Yapay zekâ     sağlayıcı (Ollama / DeepSeek / özel), model, anahtar ve
//                  aç/kapa seçenekleri (metin gönder, otomatik özet, hafıza)
//   Piyon Planner  API adresi, anahtar, kullanıcı (ve isteğe bağlı pano)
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

  // --- Piyon Planner ---

  const pl = {
    url: $("pl-url"),
    apiKey: $("pl-api-key"),
    clearKey: $("pl-clear-key"),
    userId: $("pl-user-id"),
    boardId: $("pl-board-id"),
    save: $("pl-save"),
    test: $("pl-test"),
    feedback: $("pl-feedback"),
    status: $("pl-status"),
  };

  function fillPlanner(cfg) {
    pl.url.value = cfg.api_url || "";
    pl.userId.value = cfg.user_id || "";
    pl.boardId.value = cfg.board_id || "";
    pl.boardId.placeholder = cfg.effective_board_id ? `boş bırakılırsa: ${cfg.effective_board_id}` : "boş bırakılırsa kişisel pano";
    pl.apiKey.value = "";
    pl.apiKey.placeholder = cfg.has_key ? "kayıtlı — değiştirmek için yeni anahtar yaz" : "Planner API anahtarı";
    pl.clearKey.hidden = !cfg.has_key;
    pl.status.textContent = cfg.configured ? "bağlı" : "bağlı değil";
    pl.status.classList.toggle("pl-on", cfg.configured);
  }

  async function savePlanner(extra = {}) {
    try {
      fillPlanner(
        await PiyonApi.savePlannerConfig({
          api_url: pl.url.value,
          api_key: pl.apiKey.value,
          user_id: pl.userId.value,
          board_id: pl.boardId.value,
          ...extra,
        })
      );
    } catch (e) {
      feedback(pl.feedback, e.message, false);
      return false;
    }
    feedback(pl.feedback, "Kaydedildi.", true);
    return true;
  }

  pl.save.addEventListener("click", () => savePlanner());
  pl.clearKey.addEventListener("click", () => savePlanner({ clear_key: true }));
  pl.test.addEventListener("click", async () => {
    if (!(await savePlanner())) return;
    feedback(pl.feedback, "Deneniyor…", true);
    try {
      feedback(pl.feedback, (await PiyonApi.testPlanner()).message, true);
    } catch (e) {
      feedback(pl.feedback, e.message, false);
    }
  });

  return {
    /** Ayarlar sayfası her açıldığında çağrılır. */
    async load() {
      feedback(ai.feedback, "", true);
      feedback(pl.feedback, "", true);
      try {
        aiConfig = await PiyonApi.aiConfig();
        fillAi();
      } catch (e) {
        feedback(ai.feedback, e.message, false);
      }
      try {
        fillPlanner(await PiyonApi.plannerConfig());
      } catch (e) {
        feedback(pl.feedback, e.message, false);
      }
    },
  };
})();
