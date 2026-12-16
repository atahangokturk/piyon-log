// Piyon Log - sayfa içi arama (Ctrl+F).
// Masaüstü penceresi (pywebview + WebView2) tarayıcının yerleşik bul çubuğunu
// açmadığı için tüm sayfalarda (Bugün, Günlük, gün çekmecesi, Hafıza, Sohbet,
// Notlar, Projeler, Ayarlar) Türkçe harf duyarsız, anlık vurgulu arama sağlar.

const PiyonFind = (() => {
  const MAX_MARKS = 500;
  const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "SVG", "TEXTAREA", "INPUT", "SELECT", "OPTION"]);

  const TR_MAP = {
    "İ": "i",
    "I": "ı",
    "Ş": "ş",
    "Ğ": "ğ",
    "Ü": "ü",
    "Ö": "ö",
    "Ç": "ç",
  };

  /** 1'e 1 karakter uzunluğunu koruyan Türkçe küçük harf katlama. */
  function foldTr(text) {
    let out = "";
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (TR_MAP[ch]) {
        out += TR_MAP[ch];
      } else {
        const code = ch.charCodeAt(0);
        out += code >= 65 && code <= 90 ? String.fromCharCode(code + 32) : ch;
      }
    }
    return out;
  }

  let bar = null;
  let input = null;
  let countEl = null;
  let prevBtn = null;
  let nextBtn = null;
  let marks = [];
  let activeIndex = -1;
  let debounceTimer = null;

  function build() {
    if (bar) return;
    bar = document.createElement("div");
    bar.className = "pf-bar";
    bar.setAttribute("role", "search");
    bar.setAttribute("aria-label", "Sayfada ara");
    bar.hidden = true;

    input = document.createElement("input");
    input.className = "pf-input";
    input.type = "text";
    input.placeholder = "Sayfada ara…";
    input.autocomplete = "off";
    input.spellcheck = false;

    countEl = document.createElement("span");
    countEl.className = "pf-count";

    prevBtn = document.createElement("button");
    prevBtn.className = "pf-btn";
    prevBtn.type = "button";
    prevBtn.title = "Önceki (Shift+Enter)";
    prevBtn.textContent = "↑";

    nextBtn = document.createElement("button");
    nextBtn.className = "pf-btn";
    nextBtn.type = "button";
    nextBtn.title = "Sonraki (Enter)";
    nextBtn.textContent = "↓";

    const closeBtn = document.createElement("button");
    closeBtn.className = "pf-btn";
    closeBtn.type = "button";
    closeBtn.title = "Kapat (Esc)";
    closeBtn.textContent = "✕";

    bar.append(input, countEl, prevBtn, nextBtn, closeBtn);
    document.body.appendChild(bar);

    input.addEventListener("input", () => {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => search(true), 60);
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        step(e.shiftKey ? -1 : 1);
      } else if (e.key === "Escape") {
        e.preventDefault();
        close();
      }
    });
    prevBtn.addEventListener("click", () => step(-1));
    nextBtn.addEventListener("click", () => step(1));
    closeBtn.addEventListener("click", close);
  }

  function isVisible(node) {
    let cur = node;
    while (cur && cur.nodeType === 1) {
      if (cur.hidden) return false;
      const style = window.getComputedStyle(cur);
      if (style.display === "none" || style.visibility === "hidden") return false;
      cur = cur.parentElement;
    }
    return true;
  }

  function searchRoots() {
    const dayClose = document.querySelector(".dc-backdrop:not([hidden]) .dc-body");
    if (dayClose) return [dayClose];
    const drawer = document.querySelector(".drawer:not([hidden]) .drawer-body");
    if (drawer) return [drawer];
    const modal = document.querySelector(".te-modal:not([hidden])");
    if (modal) return [modal];
    return Array.from(document.querySelectorAll(".page:not([hidden])"));
  }

  function clearMarks() {
    const parents = new Set();
    for (const mark of marks) {
      if (!mark.isConnected) continue;
      const parent = mark.parentNode;
      if (!parent) continue;
      parent.replaceChild(document.createTextNode(mark.textContent || ""), mark);
      parents.add(parent);
    }
    for (const p of parents) p.normalize();
    marks = [];
    activeIndex = -1;
  }

  function updateCount(query) {
    if (!countEl) return;
    if (!query) {
      countEl.textContent = "";
      countEl.classList.remove("pf-none");
      prevBtn.disabled = nextBtn.disabled = true;
      return;
    }
    if (!marks.length) {
      countEl.textContent = "0 / 0";
      countEl.classList.add("pf-none");
      prevBtn.disabled = nextBtn.disabled = true;
      return;
    }
    countEl.classList.remove("pf-none");
    countEl.textContent = `${activeIndex + 1} / ${marks.length}${marks.length >= MAX_MARKS ? "+" : ""}`;
    prevBtn.disabled = nextBtn.disabled = false;
  }

  function activate(index, scroll = true) {
    if (!marks.length) return;
    if (activeIndex >= 0 && marks[activeIndex]) {
      marks[activeIndex].classList.remove("pf-active");
    }
    activeIndex = ((index % marks.length) + marks.length) % marks.length;
    const target = marks[activeIndex];
    target.classList.add("pf-active");
    if (scroll) {
      target.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    }
    updateCount(input ? input.value : "");
  }

  function collectTextNodes(root) {
    const nodes = [];
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        if (!node.nodeValue || !node.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
        const parent = node.parentElement;
        if (!parent) return NodeFilter.FILTER_REJECT;
        if (SKIP_TAGS.has(parent.tagName)) return NodeFilter.FILTER_REJECT;
        if (parent.closest(".pf-bar, .ProseMirror, [contenteditable='true']")) return NodeFilter.FILTER_REJECT;
        if (!isVisible(parent)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      },
    });
    let n;
    while ((n = walker.nextNode())) nodes.push(n);
    return nodes;
  }

  function search(scrollToFirst = false) {
    clearMarks();
    const rawQuery = (input && input.value) || "";
    const needle = foldTr(rawQuery);
    if (!needle) {
      updateCount("");
      return;
    }

    const roots = searchRoots();
    let total = 0;

    for (const root of roots) {
      const textNodes = collectTextNodes(root);
      for (const node of textNodes) {
        if (total >= MAX_MARKS) break;
        const text = node.nodeValue || "";
        const folded = foldTr(text);
        let pos = folded.indexOf(needle);
        if (pos === -1) continue;

        const frag = document.createDocumentFragment();
        let last = 0;
        while (pos !== -1 && total < MAX_MARKS) {
          if (pos > last) frag.appendChild(document.createTextNode(text.slice(last, pos)));
          const mark = document.createElement("mark");
          mark.className = "pf-mark";
          mark.textContent = text.slice(pos, pos + needle.length);
          frag.appendChild(mark);
          marks.push(mark);
          total++;
          last = pos + needle.length;
          pos = folded.indexOf(needle, last);
        }
        if (last < text.length) frag.appendChild(document.createTextNode(text.slice(last)));
        if (node.parentNode) node.parentNode.replaceChild(frag, node);
      }
      if (total >= MAX_MARKS) break;
    }

    if (marks.length) {
      activate(0, scrollToFirst);
    } else {
      updateCount(rawQuery);
    }
  }

  function step(delta) {
    if (!input || !input.value) return;
    if (!marks.length || !marks[0].isConnected) {
      search(true);
      return;
    }
    activate(activeIndex + delta, true);
  }

  function open(prefill = null) {
    build();
    const selected = prefill !== null ? prefill : (window.getSelection ? window.getSelection().toString().trim() : "");
    if (selected && selected.length <= 120 && !selected.includes("\n") && document.activeElement !== input) {
      input.value = selected;
    }
    bar.hidden = false;
    input.focus();
    input.select();
    search(true);
  }

  function close() {
    if (!bar || bar.hidden) return;
    clearTimeout(debounceTimer);
    clearMarks();
    bar.hidden = true;
  }

  function refresh() {
    if (!bar || bar.hidden) return;
    // Sayfa/çekmece yeniden çizilirken DOM'un oturmasını bekle
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => search(false), 120);
  }

  function isOpen() {
    return !!(bar && !bar.hidden);
  }

  // Kısayollar: Ctrl+F açar, F3/Shift+F3 eşleşmeler arasında gezer, Esc kapatır.
  window.addEventListener(
    "keydown",
    (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "f") {
        e.preventDefault();
        open();
        return;
      }
      if (e.key === "F3" && isOpen()) {
        e.preventDefault();
        step(e.shiftKey ? -1 : 1);
        return;
      }
      if (e.key === "Escape" && isOpen()) {
        e.preventDefault();
        e.stopImmediatePropagation();
        close();
      }
    },
    true
  );

  const btn = document.getElementById("find-btn");
  if (btn) btn.addEventListener("click", () => (isOpen() ? close() : open()));

  return { open, close, refresh, isOpen };
})();
