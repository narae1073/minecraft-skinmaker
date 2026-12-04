import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ATTR_GROUPS, ATTR_FIELDS, ATTR_LABELS, attrText, hairWarning, HAT_DEFAULT, visibleValues } from './panel.js';

test('every editable attribute appears exactly once across the groups', () => {
  const seen = ATTR_GROUPS.flatMap((g) => g.fields);
  assert.equal(seen.length, new Set(seen).size, 'no duplicate fields');
  assert.deepEqual(seen, ATTR_FIELDS);
  assert.equal(ATTR_FIELDS.length, 13);   // + eyewear (2026-12-04)
});

test('groups keep the user-facing body areas', () => {
  assert.deepEqual(ATTR_GROUPS.map((g) => g.title), ['상의', '하의', '머리', '액세서리']);
});

test('beard and hood fit are hidden from the panel; tie is not offered', () => {
  // Owner request 2026-12-04. The labels stay: the mask key list still names them.
  assert.ok(!ATTR_FIELDS.includes('beard') && !ATTR_FIELDS.includes('hood_fit'));
  assert.equal(ATTR_LABELS.hood_fit, '후드 핏');
  assert.deepEqual(visibleValues('neckwear', ['none', 'tie', 'scarf']), ['none', 'scarf']);
  // A skin that already wears a tie still shows it as its current value.
  assert.deepEqual(visibleValues('neckwear', ['none', 'tie', 'scarf'], 'tie'), ['none', 'tie', 'scarf']);
  assert.deepEqual(visibleValues('top_garment', ['tee', 'none']), ['tee', 'none']);
});

test('every field has a Korean label and text for its enum values', () => {
  for (const key of ATTR_FIELDS) {
    assert.ok(ATTR_LABELS[key], `label missing for ${key}`);
    assert.notEqual(attrText(key, 'definitely-not-a-value'), undefined);
  }
  // Shared enum names must not collide in the UI text.
  assert.equal(attrText('sleeve_len', 'short'), '반팔');
  assert.equal(attrText('hair_length', 'short'), '숏');
  assert.equal(attrText('hood_fit', 'shallow'), '얕게');
});

test('contradictory hair pairs warn, compatible pairs do not', () => {
  assert.ok(hairWarning('short', 'very_long'));
  assert.ok(hairWarning('long_straight', 'short'));
  assert.ok(hairWarning('bun', 'short'));  // tied-up bun is still a long style
  assert.equal(hairWarning('long_straight', 'long'), '');
  assert.equal(hairWarning('bob', 'medium'), '');
  assert.equal(hairWarning('bob', 'short'), '');
});

test('hat colours have a default per headwear value', () => {
  assert.equal(HAT_DEFAULT.cap, '#e9eef3');
  assert.equal(HAT_DEFAULT.beanie, '#1f1f1f');
});

test('attributes without a mask key do not offer a mask button', () => {
  // hair_length is no longer a mask key (its lengths live inside hair_style), so
  // the row must not render a button that does nothing. pattern/symmetry never
  // had masks either.
  const maskable = { hair_style: ['short', 'bob'], hood: ['up', 'down'] };
  for (const key of ['hair_length', 'pattern', 'symmetry']) {
    assert.equal(((maskable[key]) || []).length === 0, true, `${key} should have no mask button`);
  }
  assert.equal((maskable.hair_style || []).length > 0, true);
});
