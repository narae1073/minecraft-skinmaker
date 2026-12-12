// What the flat skin calls its faces (the labels and the line under it).
import { i18n } from '../../i18n/index.js';
import { texelMap } from './pixels';

export const PART_NAMES = { head: '머리', body: '몸', r_arm: '오른팔', l_arm: '왼팔', r_leg: '오른다리', l_leg: '왼다리' };
export const FACE_NAMES = { front: '앞', back: '뒤', left: '왼쪽', right: '오른쪽', top: '위', bottom: '아래' };

// "오른팔 · 앞 · 바깥 층" for a texel (null where the skin has none).
export function describeTexel(model, i) {
  const t = texelMap(model).get(i);
  if (!t) return null;
  return [PART_NAMES[t.part], FACE_NAMES[t.face], t.layer ? '바깥 층' : '안쪽 층'].map((s) => i18n.t(s)).join(' · ');
}
