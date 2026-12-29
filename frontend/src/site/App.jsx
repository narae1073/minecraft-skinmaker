import { lazy, Suspense } from 'react';
import { Route, Routes } from 'react-router-dom';
import Layout from './Layout';
import AdminPage from './pages/AdminPage';
import Gallery from './pages/Gallery';
import ItemPage from './pages/ItemPage';
import MyPage from './pages/MyPage';
import NotFound from './pages/NotFound';
import OutfitPage from './pages/OutfitPage';

// three.js comes with the editor; keep it out of the gallery's first load.
const EditorPage = lazy(() => import('./pages/EditorPage'));
const DressPage = lazy(() => import('./pages/DressPage'));
const SkinEditPage = lazy(() => import('./pages/SkinEditPage'));
const editor = (
  <Suspense fallback={<p className="page-loading">에디터를 준비하는 중...</p>}>
    <EditorPage />
  </Suspense>
);
const dressUp = (
  <Suspense fallback={<p className="page-loading">캐릭터를 준비하는 중...</p>}>
    <DressPage />
  </Suspense>
);

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Gallery key="items" kind="items" />} />
        <Route path="outfits" element={<Gallery key="outfits" kind="outfits" />} />
        <Route path="items/:id" element={<ItemPage />} />
        <Route path="outfits/:id" element={<OutfitPage />} />
        <Route path="me" element={<MyPage />} />
        <Route path="admin" element={<AdminPage />} />
        <Route path="create" element={editor} />
        <Route path="items/:id/edit" element={editor} />
        <Route path="dress" element={dressUp} />
        <Route path="edit/:token" element={(
          <Suspense fallback={<p className="page-loading">에디터를 준비하는 중...</p>}>
            <SkinEditPage />
          </Suspense>
        )} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
