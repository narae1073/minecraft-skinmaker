import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import './site.css';
import App from './App';
import { AuthProvider } from './auth';
import { NoticeProvider } from './components/notice';

export function mount(root) {
  document.title = '스킨메이커 · 마크 의상 갤러리';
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
