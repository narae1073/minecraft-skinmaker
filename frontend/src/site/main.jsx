import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import './site.css';
import App from './App';
import { SITE_TITLE } from './components/useTitle';
import { AuthProvider } from './auth';
import { NoticeProvider } from './components/notice';

export function mount(root) {
  document.title = SITE_TITLE;
  createRoot(root).render(
    <StrictMode>
      <BrowserRouter>
        <AuthProvider>
          <NoticeProvider>
            <App />
          </NoticeProvider>
        </AuthProvider>
      </BrowserRouter>
    </StrictMode>,
  );
}
