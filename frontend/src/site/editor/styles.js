// The style cards of the skin editor: which attributes it offers and what they
// are called (the old editor's panel.js, cut down to the categories with cards).

export const STYLE_CATEGORIES = [
  { key: 'hair_style', label: '헤어' },
  // One 모자 menu for both head coverings: hat values, then hood up/down/none.
  { key: 'headwear', label: '모자', keys: ['headwear', 'hood'] },
  { key: 'top_garment', label: '상의' },
  { key: 'bottom_garment', label: '하의' },
  { key: 'neckwear', label: '목도리' },
  // Sunglasses sit on the lower half of the head front: seen from the front.
  { key: 'eyewear', label: '안경', view: 'face' },
];

export const catKeys = (cat) => cat.keys || [cat.key];

const ATTR_TEXT = {
  top_garment: {
    tee: '티셔츠', hoodie: '후디', jacket: '재킷', shirt: '셔츠', sweater: '스웨터',
    vest: '조끼', uniform: '교복', apron: '앞치마', overalls: '멜빵', dress: '원피스', none: '없음',
  },
  hood: { none: '후드 없음', up: '후드 올림', down: '후드 내림' },
  bottom_garment: { jeans: '청바지', pants: '바지', shorts: '반바지', skirt: '스커트', none: '없음' },
  hair_style: {
    short: '숏', pixie: '픽시', bob: '보브', long_straight: '롱 스트레이트',
    long_wavy: '롱 웨이브', curly: '컬리', ponytail: '포니테일', bun: '번',
  },
  hair_length: { short: '숏', medium: '미디엄', long: '롱', very_long: '베리 롱' },
  headwear: { none: '모자 없음', cap: '캡', beanie: '비니' },
  neckwear: { none: '없음', tie: '타이', scarf: '목도리' },
  eyewear: { none: '없음', sunglasses: '선글라스' },
};

export const styleText = (key, value) => (ATTR_TEXT[key] && ATTR_TEXT[key][value]) || value;
export const HAT_DEFAULT = { cap: '#e9eef3', beanie: '#1f1f1f' };
