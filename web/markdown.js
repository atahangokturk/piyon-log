// Piyon Log - küçük, güvenli markdown çevirici (salt görüntüleme).
// Önce HTML kaçışı yapılır, sonra şunlar çizilir: başlık, paragraf, liste
// (iç içe), görev kutusu (- [ ] / - [x]), alıntı, kod bloğu, yatay çizgi,
// tablo; satır içinde kalın, eğik, üstü çizili, kod ve bağlantı. Bağlantılar
// yalnızca http(s)/mailto olabilir ve sistem tarayıcısında açılır.
// Düzenleme Toast UI editöründe (editor.js) yapılır; burası kartlarda ve
// sohbette hızlı önizleme içindir.

const PiyonMarkdown = (() => {
  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  }

  function safeHref(url) {
    const clean = url.replace(/&amp;/g, "&");
    return /^(https?:\/\/|mailto:)/i.test(clean) ? clean : null;
  }

  function inline(s) {
    const codes = [];
    let out = escapeHtml(s).replace(/`([^`]+)`/g, (_m, code) => {
      codes.push(code);
      return `\u0000${codes.length - 1}\u0000`;
    });
    out = out
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, text, url) => {
        const href = safeHref(url);
        return href ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${text}</a>` : m;
      })
      .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, (_m, pre, url) =>
        `${pre}<a href="${url}" target="_blank" rel="noopener noreferrer">${url.replace(/^https?:\/\/(www\.)?/, "")}</a>`)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/__(.+?)__/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\s][^*]*?)\*/g, "$1<em>$2</em>")
      .replace(/~~(.+?)~~/g, "<del>$1</del>");
    return out.replace(/\u0000(\d+)\u0000/g, (_m, i) => `<code>${codes[Number(i)]}</code>`);
  }

  function listItem(text) {
    const task = text.match(/^\[( |x|X)\]\s+(.*)$/);
    if (!task) return `<li>${inline(text)}`;
    const done = task[1].toLowerCase() === "x";
    return `<li class="md-task${done ? " md-task-done" : ""}"><span class="md-box">${done ? "✓" : ""}</span>${inline(task[2])}`;
  }

  const isTableRow = (line) => /^\s*\|.*\|\s*$/.test(line);
  const isTableRule = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);
  const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

  function table(lines) {
    const [head, , ...body] = lines;
    const th = cells(head).map((c) => `<th>${inline(c)}</th>`).join("");
    const rows = body.map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("");
    return `<div class="md-table-wrap"><table><thead><tr>${th}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function render(md) {
    const lines = (md || "").replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    const lists = []; // açık listeler: {type, indent}
    let para = [];

    const closeLists = (toIndent = -1) => {
      while (lists.length && lists[lists.length - 1].indent > toIndent) {
        out.push(`</li></${lists.pop().type}>`);
      }
    };
    const flushPara = () => {
      if (para.length) out.push(`<p>${para.map(inline).join("<br>")}</p>`);
      para = [];
    };
    const closeAll = () => {
      flushPara();
      closeLists();
    };

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i].replace(/\s+$/, "");
      let m;

      if ((m = line.match(/^\s*(```|~~~)/))) {
        closeAll();
        const fence = m[1];
        const code = [];
        while (++i < lines.length && !lines[i].trim().startsWith(fence)) code.push(lines[i]);
        out.push(`<pre><code>${escapeHtml(code.join("\n"))}</code></pre>`);
      } else if (isTableRow(line) && i + 1 < lines.length && isTableRule(lines[i + 1])) {
        closeAll();
        const rows = [line, lines[i + 1]];
        i += 1;
        while (i + 1 < lines.length && isTableRow(lines[i + 1])) rows.push(lines[++i]);
        out.push(table(rows));
      } else if ((m = line.match(/^(#{1,6})\s+(.*)$/))) {
        closeAll();
        const level = Math.min(5, m[1].length + 1);
        out.push(`<h${level}>${inline(m[2])}</h${level}>`);
      } else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
        closeAll();
        out.push("<hr>");
      } else if ((m = line.match(/^\s*>\s?(.*)$/))) {
        closeAll();
        const quote = [m[1]];
        while (i + 1 < lines.length && (m = lines[i + 1].match(/^\s*>\s?(.*)$/))) {
          quote.push(m[1]);
          i++;
        }
        out.push(`<blockquote>${render(quote.join("\n"))}</blockquote>`);
      } else if ((m = line.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/))) {
        flushPara();
        const indent = m[1].replace(/\t/g, "  ").length;
        const type = /\d/.test(m[2]) ? "ol" : "ul";
        closeLists(indent);
        const top = lists[lists.length - 1];
        if (top && top.indent === indent && top.type !== type) {
          out.push(`</li></${lists.pop().type}>`);
        }
        const current = lists[lists.length - 1];
        if (current && current.indent === indent) {
          out.push("</li>");
        } else {
          out.push(`<${type}>`);
          lists.push({ type, indent });
        }
        out.push(listItem(m[3]));
      } else if (line.trim() === "") {
        closeAll();
      } else if (lists.length && /^\s+/.test(line)) {
        out.push(` ${inline(line.trim())}`); // liste maddesinin devamı
      } else {
        closeLists();
        para.push(line.trim());
      }
    }
    closeAll();
    return out.join("");
  }

  /** Kart önizlemesi için düz metin: işaretler atılır, ilk n karakter. */
  function plain(md, n = 160) {
    const text = (md || "")
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/^\s*#{1,6}\s+/gm, "")
      .replace(/^\s*[-*+]\s+\[[ xX]\]\s+/gm, "☐ ")
      .replace(/^\s*([-*+]|\d+[.)])\s+/gm, "• ")
      .replace(/[*_~`>|]/g, "")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/\s+/g, " ")
      .trim();
    return text.length > n ? `${text.slice(0, n - 1)}…` : text;
  }

  return { render, plain, escapeHtml };
})();
