// UI translation (English locale), owner request 2026-12-04.
//
// The pages are written in Korean. Instead of rewriting every string at its
// call site, the page is translated where it is shown: text nodes and the
// title / aria-label / placeholder / alt attributes, through
//   1. an exact dictionary (the whole string),
//   2. patterns, for strings with numbers or names in them (word order differs
//      in English), whose captured parts are translated recursively,
//   3. phrase substitution with the dictionary (longest first), for composed
//      status lines.
// A MutationObserver applies it to everything the app adds or changes later
// (React re-renders, editor notices, server messages). Every node keeps its
// Korean original, so switching back to 한국어 restores it without a reload.
//
// This file is used VERBATIM by the web page (frontend/src/i18n/engine.js) and
// the editors (tools/mask_editor/i18n.js); a test keeps the two copies equal.

const ATTRS = ['title', 'aria-label', 'placeholder', 'alt'];
const HANGUL = /[가-힣]/;
const SKIP = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'CODE']);

export function createI18n({ dict = {}, patterns = [], storageKey = 'skinmaker.lang' } = {}) {
  const phrases = Object.keys(dict).filter((k) => k.length >= 2).sort((a, b) => b.length - a.length);
  const missing = new Set();
  const textState = new WeakMap();
  const attrState = new WeakMap();
  const listeners = new Set();
  let lang = detect();
  let observer = null;

  function detect() {
    try {
      const saved = window.localStorage.getItem(storageKey);
      if (saved === 'ko' || saved === 'en') return saved;
    } catch { /* private mode */ }
    const langs = (navigator.languages && navigator.languages.length) ? navigator.languages : [navigator.language || ''];
    return langs.some((l) => /^ko\b/i.test(l || '')) ? 'ko' : 'en';
  }

  // Korean -> English for one string; the string itself when nothing matches.
  function tr(s) {
    if (typeof s !== 'string' || !HANGUL.test(s)) return s;
    const m = /^(\s*)([\s\S]*?)(\s*)$/.exec(s);
    const lead = m[1], core = m[2], trail = m[3];
    let out = Object.prototype.hasOwnProperty.call(dict, core) ? dict[core] : undefined;
    if (out === undefined) {
      for (const [re, rep] of patterns) {
        const hit = re.exec(core);
        if (!hit) continue;
        out = typeof rep === 'function' ? rep(tr, ...hit.slice(1)) : core.replace(re, rep);
        break;
      }
    }
    if (out === undefined) {
      let t = core;
      for (const p of phrases) if (t.includes(p)) t = t.split(p).join(dict[p]);
      if (t !== core) out = t;
    }
    if (out === undefined || HANGUL.test(out)) missing.add(core);
    return out === undefined ? s : lead + out + trail;
  }

  const t = (s) => (lang === 'en' ? tr(s) : s);

  function skipped(el) {
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      if (SKIP.has(e.tagName) || e.hasAttribute('data-i18n-skip')) return true;
    }
    return false;
  }

  function doText(node) {
    const cur = node.nodeValue;
    let st = textState.get(node);
    if (!st || cur !== st.out) {
      if (!st && !HANGUL.test(cur)) return;
      st = { orig: cur, out: cur };
      textState.set(node, st);
    }
    if (node.parentElement && skipped(node.parentElement)) return;
    const want = lang === 'en' ? tr(st.orig) : st.orig;
    st.out = want;
    if (cur !== want) node.nodeValue = want;
  }

  function doAttr(el, name) {
    const cur = el.getAttribute(name);
    if (cur === null) return;
    let map = attrState.get(el);
    let st = map && map[name];
    if (!st || cur !== st.out) {
      if (!st && !HANGUL.test(cur)) return;
      if (!map) { map = {}; attrState.set(el, map); }
      st = { orig: cur, out: cur };
      map[name] = st;
    }
    if (skipped(el)) return;
    const want = lang === 'en' ? tr(st.orig) : st.orig;
    st.out = want;
    if (cur !== want) el.setAttribute(name, want);
  }

  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) { doText(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let n = root.nodeType === 1 ? root : w.nextNode(); n; n = w.nextNode()) {
      if (n.nodeType === 3) doText(n);
      else for (const a of ATTRS) if (n.hasAttribute(a)) doAttr(n, a);
    }
  }

  function apply() {
    document.documentElement.lang = lang;
    walk(document.documentElement);
  }

  function start() {
    apply();
    if (observer) return;
    observer = new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === 'characterData') doText(r.target);
        else if (r.type === 'attributes') doAttr(r.target, r.attributeName);
        else for (const n of r.addedNodes) walk(n);
      }
    });
    observer.observe(document.documentElement, {
      subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS,
    });
  }

  function setLang(next) {
    lang = next === 'en' ? 'en' : 'ko';
    try { window.localStorage.setItem(storageKey, lang); } catch { /* private mode */ }
    apply();
    for (const fn of listeners) fn(lang);
  }

  return {
    t, tr, start, setLang,
    get lang() { return lang; },
    onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
    missing,
  };
}

// The language toggle: one button that names the OTHER language.
export function bindToggle(button, i18n) {
  if (!button) return;
  button.setAttribute('data-i18n-skip', '');
  const paint = () => {
    button.textContent = i18n.lang === 'en' ? '한국어' : 'English';
    button.setAttribute('aria-label', i18n.lang === 'en' ? '한국어로 보기' : 'Switch to English');
    button.setAttribute('lang', i18n.lang === 'en' ? 'ko' : 'en');
  };
  paint();
  i18n.onChange(paint);
  button.onclick = () => i18n.setLang(i18n.lang === 'en' ? 'ko' : 'en');
}
