// English for the messages the SERVER sends (errors, progress stages). Shared
// verbatim by the web page (frontend/src/i18n/server_en.js) and the editors;
// a test keeps the copies equal.

export const SERVER_DICT = {
  '그 후보가 없어요.': 'That candidate does not exist.',
  '스킨 편집 기능이 현재 꺼져 있어요.': 'Skin editing is turned off right now.',
  '이 스킨은 만든 브라우저에서만 편집할 수 있어요.': 'This skin can only be edited in the browser that made it.',
  'AI 서버가 바빠요. 잠시 후 다시 눌러주세요.': 'The AI server is busy. Please try again in a moment.',
  'AI 연결이 설정되지 않았어요. 잠시 후 다시 시도해주세요.': 'The AI connection is not set up. Please try again later.',
  'JSON 객체가 필요해요.': 'A JSON object is required.',
  'JSON 요청만 받아요.': 'Only JSON requests are accepted.',
  'crop은 {x,y,w,h} 픽셀 좌표여야 해요.': 'crop must be {x,y,w,h} pixel coordinates.',
  'index 는 정수여야 해요.': 'index must be an integer.',
  'revision 은 정수여야 해요.': 'revision must be an integer.',
  '그 리비전이 없어요.': 'That revision does not exist.',
  '그 스킨을 찾을 수 없어요.': 'That skin could not be found.',
  '기본 스킨을 불러오지 못했어요.': 'Could not load the default skin.',
  '렌더 검증 실패. 같은 사진으로 다시 시도해주세요.': 'The render failed validation. Please try the same photo again.',
  '바꿀 속성이 없어요.': 'Nothing to change.',
  '사진에서 얼굴을 찾지 못했어요. 정면 실사 얼굴 사진으로 다시 시도해주세요.': 'No face was found in the photo. Please try a real photo with the face toward the camera.',
  '알 수 없는 마스크 키예요.': 'Unknown mask key.',
  '없는 파일이에요.': 'No such file.',
  '요청이 너무 잦아요. 잠시 후 다시 시도해주세요.': 'Too many requests. Please try again in a moment.',
  '요청이 취소되었어요.': 'The request was cancelled.',
  '이미지 파일을 올려주세요.': 'Please upload an image file.',
  '잘못된 요청이에요.': 'Invalid request.',
  '잠시 후 다시 시도해주세요.': 'Please try again in a moment.',
  '지원하지 않는 범주예요.': 'Unsupported category.',
  '초기화할 속성이 없어요.': 'Nothing to reset.',
  '한 번에 너무 많은 속성을 초기화해요.': 'Too many attributes to reset at once.',
  // Progress stages of a conversion.
  '사진을 올리는 중이에요': 'Uploading the photo',
  '인물과 얼굴을 찾는 중이에요': 'Finding the person and face',
  '의상을 분석하는 중이에요': 'Analysing the outfit',
  '옷 영역을 나누는 중이에요': 'Separating the clothing',
  '색을 추출하는 중이에요': 'Picking the colours',
  '스킨을 그리는 중이에요': 'Drawing the skin',
  '마무리하는 중이에요': 'Finishing up',
  '이미지를 저장하는 중이에요': 'Saving the images',
  '완료': 'Done',
};

export const SERVER_PATTERNS = [
  [/^이미지는 (\d+)MB 이하여야 해요\.$/, 'Images must be $1 MB or smaller.'],
  [/^이미지를 읽지 못했어요: (.*)$/, 'Could not read the image: $1'],
  [/^분류 실패: ([\s\S]*)$/, 'Classification failed: $1'],
  [/^noise_level은 숫자여야 해요: (.*)$/, 'noise_level must be a number: $1'],
  [/^skin_model 값은 (.*) 중 하나여야 해요: (.*)$/, 'skin_model must be one of $1: $2'],
  [/^(\w+) 값은 (.*) 중 하나여야 해요: (.*)$/, '$1 must be one of $2: $3'],
  [/^지원하지 않는 속성 또는 값: (.*)$/, 'Unsupported attribute or value: $1'],
  [/^지원하지 않는 속성: (.*)$/, 'Unsupported attribute: $1'],
];
