import { test } from 'node:test';
import assert from 'node:assert/strict';
import { pickValue, rememberValue, resolveMaskTarget, nextHairLength, readHairFace, writeHairScope, forkHairFace,
         paintLayersOf, migratePaint, paintIsLayered, paintIsRendered } from './selection.js';

const HAIR_STYLE = ['short', 'pixie', 'bob', 'long_straight', 'long_wavy', 'curly', 'ponytail', 'bun'];
const HAIR_LENGTH = ['short', 'medium', 'long', 'very_long'];

test('a value shared by the new key is kept', () => {
  // hair_style.short -> hair_length keeps `short` instead of resetting.
  assert.equal(pickValue(HAIR_LENGTH, { current: 'short', key: 'hair_length', lastValue: {} }), 'short');
  assert.equal(pickValue(HAIR_STYLE, { current: 'short', key: 'hair_style', lastValue: {} }), 'short');
});

test('a previously chosen value is restored when the key has no such value', () => {
  const last = {};
  rememberValue(last, 'hair_style', 'curly');
  assert.equal(pickValue(HAIR_LENGTH, { current: 'curly', key: 'hair_length', lastValue: last }), 'short');
  rememberValue(last, 'hair_length', 'very_long');
  assert.equal(pickValue(HAIR_LENGTH, { current: 'curly', key: 'hair_length', lastValue: last }), 'very_long');
  assert.equal(pickValue(HAIR_STYLE, { current: 'very_long', key: 'hair_style', lastValue: last }), 'curly');
});

test('falls back to the first value for an unknown key or empty memory', () => {
  assert.equal(pickValue(HAIR_LENGTH, { current: 'curly', key: 'hood', lastValue: {} }), 'short');
  assert.equal(pickValue(['shallow'], { current: 'normal', key: 'hood_fit', lastValue: {} }), 'shallow');
  assert.equal(pickValue([], { current: 'x' }), null);
});

test('rememberValue stores per key without disturbing other keys', () => {
  const last = {};
  rememberValue(last, 'hair_style', 'bob');
  rememberValue(last, 'hair_length', 'long');
  rememberValue(last, 'hair_style', 'bun');
  assert.deepEqual(last, { hair_style: 'bun', hair_length: 'long' });
});

test('resolveMaskTarget reports a fallback instead of silently switching', () => {
  assert.deepEqual(resolveMaskTarget(HAIR_STYLE, 'curly'), { value: 'curly', fallback: false });
  assert.deepEqual(resolveMaskTarget(['shallow'], 'normal'), { value: 'shallow', fallback: true });
  assert.deepEqual(resolveMaskTarget([], 'x'), { value: null, fallback: false });
});

const LENGTHS = ['short', 'medium', 'long', 'very_long'];

test('the length selector follows the rendered combo', () => {
  // The combo is what the renderer reads, so it wins over a stale local pick.
  assert.equal(nextHairLength({ lengths: LENGTHS, current: 'short', comboLength: 'very_long' }), 'very_long');
});

test('a combo length the style does not offer falls back to the local pick', () => {
  assert.equal(nextHairLength({ lengths: ['short', 'medium'], current: 'medium', comboLength: 'very_long' }), 'medium');
});

test('no usable pick falls back to the first length', () => {
  assert.equal(nextHairLength({ lengths: LENGTHS, current: null, comboLength: null }), 'short');
  assert.equal(nextHairLength({ lengths: [], current: 'short', comboLength: 'short' }), null);
});

test('shared head faces are read from the shared grid', () => {
  // Regression: the atlas showed no hair for head.left/right because the editor
  // only looked in `lengths`, and clicking created an empty grid there.
  const entry = { L1: { 'head.left': [[1, 0], [0, 1]] }, lengths: { short: { L1: { 'head.bottom': [[1]] } } } };
  assert.deepEqual(readHairFace(entry, 'short', 'L1', 'head.left'), [[1, 0], [0, 1]]);
  assert.deepEqual(readHairFace(entry, 'short', 'L1', 'head.bottom'), [[1]]);
  assert.equal(readHairFace(entry, 'short', 'L1', 'head.front'), null);
});

test('a per-length grid wins over the shared one for the same face', () => {
  const entry = { L1: { 'head.bottom': [[9]] }, lengths: { long: { L1: { 'head.bottom': [[1]] } } } };
  assert.deepEqual(readHairFace(entry, 'long', 'L1', 'head.bottom'), [[1]]);
});

test('writes go where the face already lives', () => {
  const entry = { L1: { 'head.left': [[1]] }, lengths: { short: { L1: { 'head.bottom': [[1]] } } } };
  assert.equal(writeHairScope(entry, 'short', 'L1', 'head.left'), 'shared');
  assert.equal(writeHairScope(entry, 'short', 'L1', 'head.bottom'), 'per-length');
});

test('"이 길이만" on a shared head face starts from a copy of it, not a blank grid', () => {
  // Regression 2026-12-04: one click on head.right created an all-zero per-length
  // grid; the renderer reads only that grid, so the whole face went bald.
  const shared = [[1, 1], [0, 1]];
  const entry = { L1: { 'head.right': shared }, lengths: { long: { L1: {} } } };
  const blank = () => [[0, 0], [0, 0]];
  const grid = forkHairFace(entry, 'long', 'L1', 'head.right', blank);
  assert.deepEqual(grid, [[1, 1], [0, 1]]);
  assert.equal(entry.lengths.long.L1['head.right'], grid);
  // A copy: the edit stays with this length and leaves the shared grid alone.
  grid[1][0] = 1;
  assert.deepEqual(shared, [[1, 1], [0, 1]]);
  assert.deepEqual(readHairFace(entry, 'long', 'L1', 'head.right'), [[1, 1], [1, 1]]);
  assert.deepEqual(readHairFace(entry, 'short', 'L1', 'head.right'), [[1, 1], [0, 1]]);
  // An existing per-length grid is returned as is.
  assert.equal(forkHairFace(entry, 'long', 'L1', 'head.right', blank), grid);
  // No shared grid (the nape, the drape) and no lengths yet: blank, created on demand.
  const bare = { L1: {} };
  assert.deepEqual(forkHairFace(bare, 'medium', 'L1', 'head.bottom', blank), [[0, 0], [0, 0]]);
  assert.ok(bare.lengths.medium.L1['head.bottom']);
});

test('a brand-new face follows the renderer rule', () => {
  const entry = { L1: {}, lengths: { short: {} } };
  assert.equal(writeHairScope(entry, 'short', 'L1', 'head.left'), 'shared');
  assert.equal(writeHairScope(entry, 'short', 'L1', 'head.bottom'), 'per-length');
  assert.equal(writeHairScope(entry, 'short', 'L1', 'body.front'), 'per-length');
});

test('"이 길이만" turns a shared face into a per-length one', () => {
  // The head silhouette is stored shared, so without this the L2 hair of every
  // length was necessarily identical.
  const entry = { L2: { 'head.front': [[1]] }, lengths: { long: { L2: {} } } };
  assert.equal(writeHairScope(entry, 'long', 'L2', 'head.front'), 'shared');
  assert.equal(writeHairScope(entry, 'long', 'L2', 'head.front', true), 'per-length');
  // An existing per-length grid still wins either way.
  const split = { L2: { 'head.front': [[1]] }, lengths: { long: { L2: { 'head.front': [[0]] } } } };
  assert.equal(writeHairScope(split, 'long', 'L2', 'head.front'), 'per-length');
  assert.equal(writeHairScope(split, 'long', 'L2', 'head.front', true), 'per-length');
});

test('the 3D layer button toggles between L1 and L2', async () => {
  const { nextLayer3d, layer3dMeshes } = await import('./selection.js');
  assert.equal(nextLayer3d('L1'), 'L2');
  assert.equal(nextLayer3d('L2'), 'L1');
  // Only the edited shell is shown, so the layer underneath stays visible.
  assert.deepEqual(layer3dMeshes('L1'), ['L1']);
  assert.deepEqual(layer3dMeshes('L2'), ['L2']);
});

test('right-click erases in 3D and left paints', async () => {
  const { strokeValueForButton } = await import('./selection.js');
  assert.equal(strokeValueForButton(0), 1);                       // left paints
  assert.equal(strokeValueForButton(2), 0);                       // right erases
  assert.equal(strokeValueForButton(0, { mode: 'erase' }), 0);    // 지우개 tool
  assert.equal(strokeValueForButton(0, { shift: true }), 0);      // shift-erase
  assert.equal(strokeValueForButton(2, { mode: 'paint' }), 0);    // right wins over paint
});

test('painting turns the mask on, erasing turns it off', async () => {
  const { paintCellWrites } = await import('./selection.js');
  assert.deepEqual(paintCellWrites(false, 100), { maskOn: true, shade: 100 });
  assert.deepEqual(paintCellWrites(true, 100), { maskOn: true, shade: 100 });
  // Erasing in shade mode removes the cell: shade AND mask.
  assert.deepEqual(paintCellWrites(true, 0), { maskOn: false, shade: 0 });
  assert.deepEqual(paintCellWrites(false, 0), { maskOn: false, shade: 0 });
});

test('paint shades are brightness percentages, never zero', async () => {
  const { PAINT_SHADES, clampPaintShade } = await import('./selection.js');
  assert.ok(PAINT_SHADES.length >= 4);
  assert.ok(PAINT_SHADES.every((v) => v > 0 && v <= 255));
  assert.equal(clampPaintShade(100), 100);
  assert.equal(clampPaintShade(0), 0);      // the "empty" sentinel
  assert.equal(clampPaintShade(-5), 0);
  assert.equal(clampPaintShade(999), 255);  // clamped, not thrown
});


// Paint is per layer (2026-12-01): one shared grid made an L1 shade show on L2.
test('legacy flat paint splits onto the layer whose mask holds the cell', () => {
  const entry = {
    L1: { 'head.front': [[1, 1, 0, 0]] },
    L2: { 'head.front': [[1, 0, 1, 0]] },
    paint: { 'head.front': [[120, 80, 60, 0]] },
  };
  const layers = paintLayersOf(entry);
  assert.deepEqual(layers.L1['head.front'], [[120, 80, 0, 0]]);   // L1 wins where both are on
  assert.deepEqual(layers.L2['head.front'], [[0, 0, 60, 0]]);
  assert.ok(!paintIsLayered(entry.paint), 'paintLayersOf must not mutate the entry');
  migratePaint(entry);
  assert.ok(paintIsLayered(entry.paint));
  assert.deepEqual(entry.paint, layers);
});

test('layered paint is returned as-is and migrate is idempotent', () => {
  const entry = { L1: {}, L2: {}, paint: { L2: { 'head.top': [[100]] } } };
  assert.equal(paintLayersOf(entry), entry.paint);
  migratePaint(entry);
  assert.deepEqual(entry.paint, { L2: { 'head.top': [[100]] } });
});

test('pixel paint is only accepted on keys the renderer reads', () => {
  assert.ok(paintIsRendered('headwear'));
  assert.ok(!paintIsRendered('hair_style'));
  // Garments render their shading too (2026-12-04).
  assert.ok(paintIsRendered('top_garment'));
  assert.ok(paintIsRendered('bottom_garment'));
});

import { thumbMeshes, STYLE_CATEGORIES, LAYER3D_ORDER as _L } from './selection.js';

test('the 3D preview stamps a mask target only while the skin wears it', async () => {
  // Regression 2026-12-04: beanie on, then 모자 없음 - the target stayed
  // headwear.beanie and its painted L2 cells kept a hat on the 3D head.
  const { targetIsWorn } = await import('./selection.js');
  assert.equal(targetIsWorn('beanie', 'beanie'), true);
  assert.equal(targetIsWorn('none', 'beanie'), false);
  assert.equal(targetIsWorn('cap', 'beanie'), false);
  assert.equal(targetIsWorn(null, 'beanie'), true);       // nothing to compare: unchanged
  assert.equal(targetIsWorn(undefined, 'beanie'), true);
});

test('thumbnail parts map to whole meshes; an empty list draws nothing', () => {
  assert.deepEqual(thumbMeshes(['head']).meshes, ['head']);
  assert.deepEqual(thumbMeshes(['body', 'arms']).meshes, ['body', 'r_arm', 'l_arm']);
  assert.deepEqual(thumbMeshes(['body', 'arms', 'legs']).meshes, ['body', 'r_arm', 'l_arm', 'r_leg', 'l_leg']);
  assert.deepEqual(thumbMeshes(['legs']).meshes, ['r_leg', 'l_leg']);
  assert.deepEqual(thumbMeshes([]).meshes, []);
});

test('style categories cover hair, hat (with the hood), top, bottom, neckwear and eyewear', async () => {
  const { styleCatKeys } = await import('./selection.js');
  assert.deepEqual(STYLE_CATEGORIES.map((c) => c.key),
    ['hair_style', 'headwear', 'top_garment', 'bottom_garment', 'neckwear', 'eyewear']);
  // No separate 후드 button: hood up/down/none sit in the 모자 menu (2026-12-03).
  assert.deepEqual(styleCatKeys(STYLE_CATEGORIES[1]), ['headwear', 'hood']);
  assert.deepEqual(styleCatKeys(STYLE_CATEGORIES[0]), ['hair_style']);
});

test('the pixel editor stores full colour, and the eraser clears', async () => {
  const { overlayCellFor, sameOverlayCell, hexToRgb, rgbToHex } = await import('./selection.js');
  assert.deepEqual(overlayCellFor('paint', '#00ff00'), [0, 255, 0, 255]);
  assert.deepEqual(overlayCellFor('paint', '#c0392b'), [192, 57, 43, 255]);
  // The eraser clears even though a colour is selected.
  assert.equal(overlayCellFor('erase', '#00ff00'), null);
  assert.equal(overlayCellFor('paint', '#00ff00', 0), null);
  assert.ok(sameOverlayCell(null, null));
  assert.ok(sameOverlayCell([1, 2, 3, 255], [1, 2, 3, 255]));
  assert.ok(!sameOverlayCell([1, 2, 3, 255], [1, 2, 4, 255]));
  assert.ok(!sameOverlayCell(null, [0, 0, 0, 255]));
  // Round-trips through hex, which is what the colour input gives us back.
  assert.equal(rgbToHex(hexToRgb('#abcdef')), '#abcdef');
  assert.equal(rgbToHex([255, 0, 0]), '#ff0000');
});

test('a fresh overlay grid is all empty', async () => {
  const { emptyOverlayGrid, OVERLAY_SIZE } = await import('./selection.js');
  const g = emptyOverlayGrid();
  assert.equal(g.length, OVERLAY_SIZE);
  assert.ok(g.every((row) => row.length === OVERLAY_SIZE && row.every((c) => c === null)));
});

test('a pixel-mode stroke is not rejected by the mask-box hit test', async () => {
  // beginStroke used to bail on `!boxAt(...)`, so in pixel mode (no mask box
  // under the cursor) every stroke was dropped - the "직접 픽셀 수정이 작동
  // 안 돼" report. The guard now only applies to the mask editor.
  const { strokeAllowed } = await import('./selection.js');
  assert.equal(strokeAllowed('mask', false), false, 'mask mode still needs a box');
  assert.equal(strokeAllowed('mask', true), true);
  assert.equal(strokeAllowed('pixel', false), true, 'pixel mode paints anywhere');
  assert.equal(strokeAllowed('pixel', true), true);
});

test('eyedropper snaps a noisy texel to the face colour', async () => {
  const { baseTone, isNoiseVariant } = await import('./selection.js');
  // Measured on a production render: one cheek patch of head.front.
  const patch = [
    [205, 166, 145], [205, 166, 145], [205, 166, 145], [205, 166, 145], [205, 166, 145],
    [205, 166, 145], [205, 166, 145], [205, 166, 145], [205, 166, 145],
    [201, 158, 135], [201, 158, 135], [201, 158, 135], [193, 152, 130], [193, 152, 130],
    [72, 60, 57], [87, 76, 73], [242, 242, 242], [243, 243, 243],
  ];
  // Clicking a darker noise cell still picks the skin colour itself.
  assert.deepEqual(baseTone([193, 152, 130], patch), [205, 166, 145]);
  assert.deepEqual(baseTone([201, 158, 135], patch), [205, 166, 145]);
  // Other materials on the face are not skin variants and keep their colour.
  assert.deepEqual(baseTone([72, 60, 57], patch), [72, 60, 57]);
  assert.deepEqual(baseTone([242, 242, 242], patch), [242, 242, 242]);
  // An 8% noise step is the same family; a different hue is not.
  assert.ok(isNoiseVariant([205, 166, 145], [189, 153, 133]));
  assert.ok(!isNoiseVariant([205, 166, 145], [145, 166, 205]));
});
