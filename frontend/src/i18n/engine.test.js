import { describe, expect, it } from 'vitest'
import { createI18n } from './engine.js'
import { WEB_DICT, WEB_PATTERNS } from './en.js'
import { SERVER_DICT, SERVER_PATTERNS } from './server_en.js'

const i18n = createI18n({ dict: { ...SERVER_DICT, ...WEB_DICT }, patterns: [...SERVER_PATTERNS, ...WEB_PATTERNS] })

describe('English locale', () => {
  it('translates page strings, server messages and numbered strings', () => {
    expect(i18n.tr('스킨 변환하기')).toBe('Make my skin')
    expect(i18n.tr('요청이 너무 잦아요. 잠시 후 다시 시도해주세요.')).toBe('Too many requests. Please try again in a moment.')
    expect(i18n.tr('저장된 스킨 3개를 모두 지울까요?')).toBe('Delete all 3 saved skins?')
    expect(i18n.tr('5일 남음')).toBe('5 days left')
    expect(i18n.tr('이미지는 8MB 이하여야 해요.')).toBe('Images must be 8 MB or smaller.')
  })
  it('leaves text without Korean untouched', () => {
    expect(i18n.tr('64x64 PNG')).toBe('64x64 PNG')
  })
})
