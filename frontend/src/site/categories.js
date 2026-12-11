// Item categories, in the order the gallery lists them. Each wears the colour of
// a Minecraft dye: it tints the floor the character stands on, so a category
// reads at a glance across the whole site.
export const CATEGORY_LIST = ['hair', 'hat', 'top', 'bottom', 'onepiece', 'shoes', 'accessory'];

export const CATEGORIES = {
  hair: { label: '헤어', dye: '#835432' },
  hat: { label: '모자', dye: '#b02e26' },
  top: { label: '상의', dye: '#3ab3da' },
  bottom: { label: '하의', dye: '#3c44aa' },
  onepiece: { label: '원피스', dye: '#c74ebd' },
  shoes: { label: '신발', dye: '#474f52' },
  accessory: { label: '액세서리', dye: '#fed83d' },
};

// The colour of a look (코디): its top or one-piece, else the first item it wears.
export function outfitDye(slots = {}) {
  const key = ['onepiece', 'top', 'bottom', 'hair', 'hat', 'shoes', 'accessory']
    .find((k) => slots[k] && (!Array.isArray(slots[k]) || slots[k].length));
  return key ? CATEGORIES[key].dye : '#8b8b8b';
}

export const SORTS = [
  { id: 'popular', label: '인기' },
  { id: 'downloads', label: '많이 받은' },
  { id: 'new', label: '최신' },
];

export const LOGIN_ERRORS = {
  login_disabled: '로그인이 아직 열리지 않았어요.',
  cancelled: '로그인을 취소했어요.',
  bad_state: '로그인 시간이 지났어요. 다시 로그인해 주세요.',
  bad_token: 'Google 로그인 확인에 실패했어요. 다시 로그인해 주세요.',
  google_rejected: 'Google 로그인 확인에 실패했어요. 다시 로그인해 주세요.',
  google_unreachable: 'Google에 연결하지 못했어요. 잠시 후 다시 로그인해 주세요.',
  banned: '이용이 제한된 계정이에요.',
};
