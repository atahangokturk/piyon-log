# Toast UI Editor 3.2.3 (MIT) — Piyon Log paketi

Panel çevrim dışı çalıştığı için editör CDN'den değil buradan yüklenir.
`toastui-editor.bundle.js`, npm paketinden esbuild ile tek bir IIFE
dosyası olarak üretildi (Türkçe dil dosyası dahil). Kullanım istatistiği
(Google Analytics) paketin içinde **her zaman kapalıdır**.

Yeniden üretmek için boş bir klasörde:

```sh
npm install @toast-ui/editor@3.2.3 esbuild
# entry.js:
#   import Editor from '@toast-ui/editor';
#   import '@toast-ui/editor/dist/i18n/tr-tr';
#   class PiyonEditor extends Editor {
#     constructor(options) { super({ ...options, usageStatistics: false }); }
#   }
#   window.toastui = { Editor: PiyonEditor };
npx esbuild entry.js --bundle --minify --format=iife --legal-comments=eof --outfile=toastui-editor.bundle.js
cp node_modules/@toast-ui/editor/dist/toastui-editor.css .
cp node_modules/@toast-ui/editor/dist/theme/toastui-editor-dark.css .
```
