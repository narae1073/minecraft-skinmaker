import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api, get } from './api';

const AuthContext = createContext(null);

// Who is signed in (GET /api/v1/me), and which sign-in methods the server offers.
export function AuthProvider({ children }) {
  const [state, setState] = useState({ loading: true, user: null, login: { google: false, dev: false } });

  const refresh = useCallback(async () => {
    try {
      const data = await get('/api/v1/me');
      setState({ loading: false, user: data.user, login: data.login });
    } catch {
      setState((s) => ({ ...s, loading: false }));
    }
  }, []);

  useEffect(() => {
    let live = true;
    get('/api/v1/me')
      .then((data) => live && setState({ loading: false, user: data.user, login: data.login }))
      .catch(() => live && setState((s) => ({ ...s, loading: false })));
    return () => { live = false; };
  }, []);

  const value = useMemo(() => ({
    ...state,
    refresh,
    setUser: (user) => setState((s) => ({ ...s, user })),
    logout: async () => {
      await api('POST', '/api/v1/auth/logout');
      setState((s) => ({ ...s, user: null }));
    },
  }), [state, refresh]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  return useContext(AuthContext);
}
