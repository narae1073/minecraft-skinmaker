import { useEffect } from 'react';

export const SITE_TITLE = '스킨메이커 · 마크 의상 갤러리';

// The browser tab names the page ("파란 후드티 · 스킨메이커"), so tabs, history and
// bookmarks tell pages apart. null keeps the site title.
export default function useTitle(title) {
  useEffect(() => {
    document.title = title ? `${title} · 스킨메이커` : SITE_TITLE;
  }, [title]);
}
