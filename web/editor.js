// Piyon Log - gelişmiş markdown editörü bileşeni.
// Toast UI Editor (web/vendor/toastui) üstüne kurulu: görsel (WYSIWYG) ve
// markdown sekmeleri, başlık, liste, yapılacak kutusu, tablo, bağlantı,
// alıntı, kod. Otomatik kayıt (yazmayı bırakınca), Ctrl+S ile anında kayıt.
//
// Ağır bir bileşen olduğu için kartlarda önce hafif bir önizleme
// (PiyonMarkdown) gösterilir; editör ancak tıklanınca kurulur. Kaydetme işini
// çağıran taraf onSave ile verir. Toast UI yüklenemezse düz metin kutusuna
// düşer.
//
// format: "html" ile metin markdown yerine HTML olarak girer ve çıkar
// (Piyon Planner görev açıklamaları): yalnızca görsel düzenleme, önizleme
// PiyonHtml ile temizlenerek gösterilir.

const PiyonEditor = (() => {
  const AUTOSAVE_MS = 900;
  const TOOLBAR = [
    ["heading", "bold", "italic", "strike"],
    ["ul", "ol", "task", "indent", "outdent"],
    ["quote", "hr", "table", "link"],
    ["code"],
  ];

  const isDark = () => document.documentElement.getAttribute("data-theme") !== "light";

  // Tema değişince açık editörlerin rengi de değişsin.
  new MutationObserver(() => {
    document.querySelectorAll(".md-host").forEach((h) => h.classList.toggle("toastui-editor-dark", isDark()));
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

  const isHtml = (opts) => opts.format === "html";

  /** Toast UI ya da (yüklenemezse) düz metin kutusu: {getValue, focus, destroy}. */
  function mountEngine(host, opts, onChange, onBlur) {
    if (window.toastui && window.toastui.Editor) {
      host.classList.toggle("toastui-editor-dark", isDark());
      const html = isHtml(opts);
      const ed = new window.toastui.Editor({
        el: host,
        initialValue: html ? "" : opts.value || "",
        initialEditType: html ? "wysiwyg" : opts.mode || "wysiwyg",
        hideModeSwitch: html,
        previewStyle: "tab",
        height: opts.height || "auto",
        minHeight: opts.minHeight || "180px",
        placeholder: opts.placeholder || "",
        language: "tr-TR",
        toolbarItems: TOOLBAR,
        autofocus: false,
        linkAttributes: { target: "_blank", rel: "noopener noreferrer" },
        events: { change: onChange, blur: onBlur },
      });
      if (html) {
        ed.setHTML(opts.value || "", false); // Toast UI içeri alırken temizler (DOMPurify)
        return {
          getValue: () => (ed.getMarkdown().trim() ? ed.getHTML() : ""),
          focus: () => ed.focus(),
          destroy: () => ed.destroy(),
        };
      }
      return {
        getValue: () => ed.getMarkdown(),
        focus: () => ed.focus(),
        destroy: () => ed.destroy(),
      };
    }
    const ta = document.createElement("textarea");
    ta.className = "md-textarea";
    ta.value = opts.value || "";
    ta.placeholder = opts.placeholder || "";
    ta.addEventListener("input", onChange);
    ta.addEventListener("blur", onBlur);
    host.appendChild(ta);
    return { getValue: () => ta.value, focus: () => ta.focus(), destroy: () => ta.remove() };
  }

  /**
   * @param {object} opts
   * @param {string} opts.value               başlangıç metni (markdown)
   * @param {(text: string) => Promise<void>} opts.onSave
   * @param {string} [opts.placeholder]
   * @param {boolean} [opts.preview]          önizlemeyle başla; "Bitti" önizlemeye döner
   * @param {() => void} [opts.onDone]        "Bitti"den sonra çağrılır
   * @param {string} [opts.height]            ör. "auto" ya da "calc(100vh - 260px)"
   * @param {string} [opts.minHeight]
   * @param {string} [opts.emptyText]         boş önizlemede görünen yazı
   * @param {string} [opts.format]            "html": HTML girer/çıkar (varsayılan markdown)
   */
  function create(opts) {
    let value = opts.value || "";
    let lastSaved = value;
    let engine = null;
    let timer = null;
    let saving = Promise.resolve();

    const root = document.createElement("div");
    root.className = "md-editor";
    const preview = document.createElement("div");
    preview.className = "md-preview md-body";
    preview.title = "Düzenlemek için tıkla";
    const host = document.createElement("div");
    host.className = "md-host";
    const bar = document.createElement("div");
    bar.className = "md-bar";
    const status = document.createElement("span");
    status.className = "md-status";
    bar.appendChild(status);

    const canPreview = !!opts.preview || !!opts.onDone;
    if (canPreview) {
      const done = document.createElement("button");
      done.type = "button";
      done.className = "pill-btn md-done";
      done.textContent = "Bitti";
      done.addEventListener("click", async () => {
        await saveNow();
        if (opts.onDone) opts.onDone();
        else showPreview();
      });
      bar.appendChild(done);
    }
    root.append(preview, host, bar);

    function current() {
      return engine ? engine.getValue() : value;
    }

    function setStatus(text, isError = false) {
      status.textContent = text;
      status.classList.toggle("md-status-error", isError);
    }

    async function doSave() {
      const text = current();
      if (text === lastSaved) return;
      setStatus("kaydediliyor…");
      try {
        await opts.onSave(text);
        lastSaved = text;
        value = text;
        setStatus("kaydedildi ✓");
      } catch (e) {
        setStatus(e && e.message ? e.message : "kaydedilemedi", true);
      }
    }

    function saveNow() {
      clearTimeout(timer);
      saving = saving.then(doSave); // kayıtlar sırayla gitsin
      return saving;
    }

    function scheduleSave() {
      clearTimeout(timer);
      setStatus("");
      timer = setTimeout(saveNow, AUTOSAVE_MS);
    }

    function showPreview() {
      value = current();
      if (engine) {
        engine.destroy();
        engine = null;
        host.innerHTML = "";
      }
      const empty = isHtml(opts) ? !PiyonHtml.text(value) : !value.trim();
      preview.innerHTML = empty
        ? `<p class="md-empty">${PiyonMarkdown.escapeHtml(opts.emptyText || opts.placeholder || "Boş — yazmak için tıkla")}</p>`
        : isHtml(opts)
          ? PiyonHtml.sanitize(value)
          : PiyonMarkdown.render(value);
      root.classList.add("md-previewing");
    }

    function showEditor() {
      root.classList.remove("md-previewing");
      if (!engine) {
        const wasSaved = value === lastSaved;
        engine = mountEngine(host, { ...opts, value }, scheduleSave, saveNow);
        // Editör metni kendi biçimine çevirebilir (ör. "*" -> "-"); bu bir
        // değişiklik sayılıp sadece açıp kapatınca kayıt yapılmasın.
        if (wasSaved) lastSaved = engine.getValue();
      }
      requestAnimationFrame(() => engine && engine.focus());
    }

    preview.addEventListener("click", (e) => {
      if (e.target.closest("a")) return; // bağlantıya tıklamak düzenlemeye geçirmesin
      showEditor();
    });
    root.addEventListener(
      "keydown",
      (e) => {
        if (e.ctrlKey && e.key.toLowerCase() === "s") {
          e.preventDefault();
          saveNow();
        }
      },
      true
    );

    if (opts.preview) showPreview();
    else showEditor();

    return {
      element: root,
      focus: showEditor,
      getValue: current,
      saveNow,
      /** Sayfadan ayrılırken: bekleyen kaydı yapar, editörü kaldırır. */
      async destroy() {
        await saveNow();
        if (engine) engine.destroy();
        engine = null;
      },
    };
  }

  return { create };
})();

/** Eski çağrılar için kısa ad. */
const createMarkdownEditor = PiyonEditor.create;
