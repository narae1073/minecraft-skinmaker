// Item categories, in the order the gallery lists them.
export const CATEGORY_LIST = ['hair', 'hat', 'top', 'bottom', 'onepiece', 'shoes', 'accessory'];

export const CATEGORIES = {
  hair: { label: '헤어' },
  hat: { label: '모자' },
  top: { label: '상의' },
  bottom: { label: '하의' },
  onepiece: { label: '원피스' },
  shoes: { label: '신발' },
  accessory: { label: '액세서리' },
};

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
