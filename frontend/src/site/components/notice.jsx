import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';

const NoticeContext = createContext(() => {});

// One short status line at the bottom of the screen (saved, deleted, errors).
export function NoticeProvider({ children }) {
  const [notice, setNotice] = useState(null);
  const timer = useRef(null);
  const show = useCallback((text, tone = 'info') => {
    clearTimeout(timer.current);
    setNotice({ text, tone, key: Date.now() });
    timer.current = setTimeout(() => setNotice(null), 4000);
  }, []);
  useEffect(() => () => clearTimeout(timer.current), []);
  const value = useMemo(() => show, [show]);
  return (
    <NoticeContext.Provider value={value}>
      {children}
      <div className="notice-region" role="status" aria-live="polite">
        {notice && <p key={notice.key} className={`notice notice-${notice.tone}`}>{notice.text}</p>}
      </div>
    </NoticeContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useNotice() {
  return useContext(NoticeContext);
}
