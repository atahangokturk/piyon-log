// Piyon Log - dışarıdan gelen HTML'i (Piyon Planner görev açıklamaları,
// TinyMCE çıktısı) güvenle göstermek için küçük bir beyaz liste temizleyicisi.
// HTML önce DOMParser ile cansız bir belgede ayrıştırılır (orada betik çalışmaz,
// resim yüklenmez); yalnızca izin verilen etiketler, özniteliksiz olarak yeniden
// kurulur. Bağlantılar yalnızca http(s)/mailto, resimler yalnızca gömülü
// (data:) olabilir: panel dışarıdan hiçbir şey yüklemez.

const PiyonHtml = (() => {
  const KEEP = new Set([
    "P", "BR", "STRONG", "B", "EM", "I", "U", "S", "STRIKE", "DEL", "SUB", "SUP", "MARK",
    "UL", "OL", "LI", "H1", "H2", "H3", "H4", "H5", "H6", "BLOCKQUOTE", "PRE", "CODE",
    "A", "TABLE", "THEAD", "TBODY", "TR", "TH", "TD", "HR", "IMG",
  ]);
  // İçeriğiyle birlikte atılanlar (geri kalan bilinmeyen etiketler açılır, metni kalır)
  const DROP = new Set([
    "SCRIPT", "STYLE", "IFRAME", "OBJECT", "EMBED", "TEMPLATE", "NOSCRIPT", "SVG", "MATH",
    "FORM", "INPUT", "BUTTON", "TEXTAREA", "SELECT", "LINK", "META", "BASE", "HEAD", "TITLE",
  ]);

  function linkUrl(value) {
    const url = String(value || "").trim();
    return /^(https?:|mailto:)/i.test(url) ? url : null;
  }

  function imageUrl(value) {
    const url = String(value || "").trim();
    return /^data:image\/(png|jpe?g|gif|webp);base64,/i.test(url) ? url : null;
  }

  function copyInto(source, target) {
    for (const node of source.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) {
        target.appendChild(document.createTextNode(node.textContent));
        continue;
      }
      if (node.nodeType !== Node.ELEMENT_NODE || DROP.has(node.tagName)) continue;
      if (!KEEP.has(node.tagName)) {
        copyInto(node, target); // span, div, font...: etiketi at, içeriği tut
        continue;
      }
      const tag = node.tagName.toLowerCase();
      if (tag === "img") {
        const src = imageUrl(node.getAttribute("src"));
        if (src) {
          const img = document.createElement("img");
          img.src = src;
          img.alt = node.getAttribute("alt") || "";
          target.appendChild(img);
        } else {
          target.appendChild(document.createTextNode("[görsel]"));
        }
        continue;
      }
      const out = document.createElement(tag);
      if (tag === "a") {
        const href = linkUrl(node.getAttribute("href"));
        if (href) {
          out.href = href;
          out.target = "_blank";
          out.rel = "noopener noreferrer";
        }
      }
      copyInto(node, out);
      target.appendChild(out);
    }
  }

  function parse(html) {
    return new DOMParser().parseFromString(String(html || ""), "text/html").body;
  }

  /** Gösterilebilir, temizlenmiş HTML metni. */
  function sanitize(html) {
    const box = document.createElement("div");
    copyInto(parse(html), box);
    return box.innerHTML;
  }

  /** Düz metin (boşluklar sadeleşir). */
  function text(html) {
    return (parse(html).textContent || "").replace(/\s+/g, " ").trim();
  }

  return { sanitize, text };
})();
