import { describe, expect, it } from 'vitest';
import { filenameFrom, loginHref } from './api';
import { CATEGORIES, CATEGORY_LIST, outfitDye } from './categories';
import { CATEGORIES as COMPOSE_CATEGORIES } from '../community/compose';
import { WEB_DICT, WEB_PATTERNS } from '../i18n/en';
import { createI18n } from '../i18n/engine';

describe('site helpers', () => {
  it('reads the UTF-8 download name the server sends', () => {
    const header = 'attachment; filename="_____.png"; filename*=UTF-8\'\'%EB%B9%A8%EA%B0%84%20%EB%AA%A8%EC%9E%90.png';
    expect(filenameFrom(header)).toBe('빨간 모자.png');
    expect(filenameFrom('attachment; filename="skin.png"')).toBe('skin.png');
    expect(filenameFrom(null)).toBeNull();
  });

  it('sends sign-in back to the page it started on', () => {
    expect(loginHref('/items/abc?x=1')).toBe('/api/v1/auth/google/start?next=%2Fitems%2Fabc%3Fx%3D1');
  });

  it('knows every category the server stacks, each with a dye', () => {
    expect([...CATEGORY_LIST].sort()).toEqual([...COMPOSE_CATEGORIES].sort());
    for (const id of CATEGORY_LIST) expect(CATEGORIES[id].dye).toMatch(/^#[0-9a-f]{6}$/);
    expect(outfitDye({ top: 'x', hat: 'y' })).toBe(CATEGORIES.top.dye);
    expect(outfitDye({ accessory: [] , hat: 'y' })).toBe(CATEGORIES.hat.dye);
  });

  it('never translates the name inside a sentence that carries one', () => {
    const i18n = createI18n({ dict: WEB_DICT, patterns: WEB_PATTERNS });
    // "상의" is a dictionary word; inside a user's title it must survive.
    expect(i18n.tr("'상의 세트' 의상을 지울까요? 이 의상이 들어간 코디에서도 빠져요."))
      .toBe("Delete the outfit '상의 세트'? It also leaves every look that wears it.");
    expect(i18n.tr('상의 세트 앞모습과 뒷모습')).toBe('상의 세트, front and back');
  });
});
