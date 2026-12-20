/* Catalog localizabil, păstrat separat de logica UI (implicit română). */
(() => {
  "use strict";
  const catalog = {
    ro: {
      "nav.projects": "Proiecte",
      "nav.transcribe": "Transcriere",
      "nav.editor": "Editor",
      "nav.dictionary": "Dicționar",
      "nav.chat": "Chat AI",
      "nav.settings": "Setări",
      "page.projects": "Proiecte",
      "page.transcribe": "Transcriere",
      "page.editor": "Editor",
      "page.dictionary": "Dicționar",
      "page.chat": "Chat AI",
      "page.settings": "Setări",
      "workspace": "Workspace",
    },
    en: {
      "nav.projects": "Projects",
      "nav.transcribe": "Transcription",
      "nav.editor": "Editor",
      "nav.dictionary": "Dictionary",
      "nav.chat": "AI Chat",
      "nav.settings": "Settings",
      "page.projects": "Projects",
      "page.transcribe": "Transcription",
      "page.editor": "Editor",
      "page.dictionary": "Dictionary",
      "page.chat": "AI Chat",
      "page.settings": "Settings",
      "workspace": "Workspace",
    },
  };
  let locale = "ro";
  function t(key) { return catalog[locale]?.[key] || catalog.ro[key] || key; }
  function apply(root = document) {
    root.querySelectorAll("[data-i18n]").forEach(element => { element.textContent = t(element.dataset.i18n); });
    document.documentElement.lang = locale;
  }
  function use(language) {
    locale = Object.hasOwn(catalog, language) ? language : "ro";
    apply();
  }
  window.AutoSubI18n = { t, apply, use, get locale() { return locale; }, available: Object.keys(catalog) };
})();
