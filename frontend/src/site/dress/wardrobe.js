// What the dress-up page is wearing: a base and one item per category
// (accessories: up to three). Pure functions over a plain object, so it can be
// kept in localStorage and tested.
import { MAX_ACCESSORIES } from '../../community/compose';

export const SLOT_ORDER = ['hair', 'hat', 'top', 'bottom', 'onepiece', 'shoes', 'accessory'];

export function emptyWardrobe(baseId = 'a') {
  return { baseId, slots: { accessory: [] } };
}

// The fields of an item the page needs (also what is stored between visits).
export function pick(item) {
  return {
    id: item.id, name: item.name, category: item.category, model: item.model,
    png_url: item.png_url, thumb_url: item.thumb_url,
  };
}

export function wear(w, item) {
  const slots = { ...w.slots, accessory: [...(w.slots.accessory || [])] };
  const it = pick(item);
  if (it.category === 'accessory') {
    if (!slots.accessory.some((a) => a.id === it.id)) {
      slots.accessory.push(it);
      if (slots.accessory.length > MAX_ACCESSORIES) slots.accessory.shift();
    }
  } else {
    slots[it.category] = it;
    // A one-piece and a top or bottom cannot be worn together.
    if (it.category === 'onepiece') { delete slots.top; delete slots.bottom; }
    if (it.category === 'top' || it.category === 'bottom') delete slots.onepiece;
  }
  return { ...w, slots };
}

export function takeOff(w, category, id) {
  const slots = { ...w.slots, accessory: [...(w.slots.accessory || [])] };
  if (category === 'accessory') slots.accessory = slots.accessory.filter((a) => a.id !== id);
  else delete slots[category];
  return { ...w, slots };
}

export function worn(w) {
  const out = [];
  for (const c of SLOT_ORDER) {
    if (c === 'accessory') out.push(...(w.slots.accessory || []));
    else if (w.slots[c]) out.push(w.slots[c]);
  }
  return out;
}

// The slots as POST /api/v1/outfits wants them.
export function toSlots(w) {
  const out = {};
  for (const it of worn(w)) {
    if (it.category === 'accessory') (out.accessory ||= []).push(it.id);
    else out[it.category] = it.id;
  }
  return out;
}

// A saved look (GET /api/v1/outfits/:id) as a wardrobe.
export function fromLook(outfit) {
  let w = emptyWardrobe(outfit.base);
  for (const it of outfit.items) w = wear(w, it);
  return { ...w, lookId: outfit.id, lookName: outfit.name, lookMine: outfit.mine };
}

export function sameSlots(a, b) {
  return JSON.stringify(toSlots(a)) === JSON.stringify(toSlots(b)) && a.baseId === b.baseId;
}

