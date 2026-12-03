// English locale guards (node, no DOM): every Korean string the editor's
// HTML shows must translate, and the engine's three steps behave.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import { createI18n } from './i18n.js';
import { EDITOR_DICT, EDITOR_PATTERNS } from './i18n_en.js';
import { SERVER_DICT, SERVER_PATTERNS } from './i18n_server_en.js';

const i18n = createI18n({ dict: { ...SERVER_DICT, ...EDITOR_DICT }, patterns: [...SERVER_PATTERNS, ...EDITOR_PATTERNS] });
const HANGUL = /[가-힣]/;

test('every Korean text and tooltip in index.html has an English translation', () => {
  const html = fs.readFileSync(new URL('./index.html', import.meta.url), 'utf8')
    .replace(/<!--[\s\S]*?-->/g, '').replace(/<style[\s\S]*?<\/style>/g, '').replace(/<script[\s\S]*?<\/script>/g, '');
  const strings = new Set();
  for (const m of html.matchAll(/>([^<>]*[가-힣][^<>]*)</g)) strings.add(m[1].replace(/\s+/g, ' ').trim());
  for (const m of html.matchAll(/(?:title|aria-label|placeholder|alt)="([^"]*[가-힣][^"]*)"/g)) strings.add(m[1]);
  const left = [...strings].filter((s) => HANGUL.test(i18n.tr(s)));
  assert.deepEqual(left, []);
});

test('patterns translate the parts they capture', () => {
  assert.equal(i18n.tr('수정 중 · 상의 › 티셔츠'), 'Editing · Top › T-shirt');
  assert.equal(i18n.tr('모자: 캡'), 'Hat: Cap');
  assert.equal(i18n.tr('후드 올림'), 'Hood up');
  assert.equal(i18n.tr('실행 취소 (3) — Ctrl+Z'), 'Undo (3) — Ctrl+Z');
  assert.equal(i18n.tr('생성 실패: 요청이 너무 잦아요. 잠시 후 다시 시도해주세요.'), 'Render failed: Too many requests. Please try again in a moment.');
  assert.equal(i18n.tr('이미지는 8MB 이하여야 해요.'), 'Images must be 8 MB or smaller.');
});

test('surrounding whitespace is kept and unknown text is left alone', () => {
  assert.equal(i18n.tr('  저장  '), '  Save  ');
  assert.equal(i18n.tr('top_garment.tee'), 'top_garment.tee');
  assert.equal(i18n.tr('알 수 없는 문장이에요 123'), '알 수 없는 문장이에요 123');
  assert.ok(i18n.missing.has('알 수 없는 문장이에요 123'));
});
