// Moving 64x64 images between the network, PNG data URLs and RGBA arrays.
import { TEXTURE, blank } from '../../community/compose';
import { get } from '../api';

function canvas() {
  const c = document.createElement('canvas');
  c.width = TEXTURE;
  c.height = TEXTURE;
  return c;
}

async function decode(src) {
  const img = new Image();
  img.decoding = 'async';
  img.src = src;
  await img.decode();
  const c = canvas();
  const ctx = c.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  return new Uint8ClampedArray(ctx.getImageData(0, 0, TEXTURE, TEXTURE).data);
}

// Fetch with the session cookie (a hidden item's PNG is readable by its owner only).
export async function loadImage(url) {
  const res = await fetch(url, { credentials: 'same-origin' });
  if (!res.ok) throw new Error(`이미지를 불러오지 못했어요 (${res.status})`);
  const blob = await res.blob();
  const src = URL.createObjectURL(blob);
  try {
    return await decode(src);
  } finally {
    URL.revokeObjectURL(src);
  }
}

export function fromDataURL(dataUrl) {
  return decode(dataUrl);
}

export function toDataURL(image) {
  const c = canvas();
  c.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(image), TEXTURE, TEXTURE), 0, 0);
  return c.toDataURL('image/png');
}

let basesPromise = null;

// The base characters with every layer decoded: {id, name, model, layers}.
export function loadBases() {
  if (!basesPromise) {
    basesPromise = (async () => {
      const data = await get('/api/v1/bases');
      const bases = await Promise.all(data.bases.map(async (b) => {
        const entries = await Promise.all(Object.entries(b.layers).map(async ([name, url]) => [name, await loadImage(url)]));
        return { id: b.id, name: b.name, model: b.model, layers: Object.fromEntries(entries) };
      }));
      return bases;
    })();
    basesPromise.catch(() => { basesPromise = null; });
  }
  return basesPromise;
}

// A look as a background: its base and its items decoded.
export async function loadLook(id) {
  const { outfit } = await get(`/api/v1/outfits/${id}`);
  const items = await Promise.all(outfit.items.map(async (it) => ({
    id: it.id, category: it.category, model: it.model, image: await loadImage(it.png_url),
  })));
  return { id: outfit.id, name: outfit.name, base: outfit.base, items };
}

export { blank };
