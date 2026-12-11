import { describe, expect, it } from 'vitest';
import { emptyWardrobe, fromLook, sameSlots, takeOff, toSlots, wear, worn } from './wardrobe';

const item = (id, category, extra = {}) => ({ id, name: id, category, model: 'classic', png_url: `/p/${id}`, thumb_url: `/t/${id}`, ...extra });

describe('wardrobe', () => {
  it('wears one item per category, replacing the previous one', () => {
    let w = wear(emptyWardrobe(), item('h1', 'hair'));
    w = wear(w, item('h2', 'hair'));
    expect(toSlots(w)).toEqual({ hair: 'h2' });
  });

  it('keeps a one-piece and a top or bottom apart', () => {
    let w = wear(wear(emptyWardrobe(), item('t', 'top')), item('b', 'bottom'));
    w = wear(w, item('d', 'onepiece'));
    expect(toSlots(w)).toEqual({ onepiece: 'd' });
    w = wear(w, item('t', 'top'));
    expect(toSlots(w)).toEqual({ top: 't' });
  });

  it('wears up to three accessories, dropping the oldest', () => {
    let w = emptyWardrobe();
    for (const id of ['a1', 'a2', 'a3', 'a4', 'a4']) w = wear(w, item(id, 'accessory'));
    expect(toSlots(w)).toEqual({ accessory: ['a2', 'a3', 'a4'] });
    w = takeOff(w, 'accessory', 'a3');
    expect(toSlots(w)).toEqual({ accessory: ['a2', 'a4'] });
  });

  it('lists what is worn and keeps only the fields it needs', () => {
    const w = wear(wear(emptyWardrobe('b'), item('s', 'shoes', { heart_count: 9 })), item('h', 'hat'));
    expect(worn(w).map((it) => it.id)).toEqual(['h', 's']);
    expect(worn(w)[1]).not.toHaveProperty('heart_count');
    expect(toSlots(takeOff(w, 'hat'))).toEqual({ shoes: 's' });
  });

  it('opens a saved look and tells when it changed', () => {
    const look = { id: 'L', name: 'look', base: 'b', mine: true, items: [item('t', 'top'), item('a', 'accessory')] };
    const w = fromLook(look);
    expect(w).toMatchObject({ baseId: 'b', lookId: 'L', lookMine: true });
    expect(sameSlots(w, fromLook(look))).toBe(true);
    expect(sameSlots(w, takeOff(w, 'top'))).toBe(false);
    expect(sameSlots(w, { ...w, baseId: 'a' })).toBe(false);
  });
});
