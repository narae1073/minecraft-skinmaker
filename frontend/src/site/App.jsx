import { lazy, Suspense } from 'react';
import { Route, Routes } from 'react-router-dom';
import Layout from './Layout';
import Gallery from './pages/Gallery';
import ItemPage from './pages/ItemPage';
import MyPage from './pages/MyPage';
import NotFound from './pages/NotFound';
import OutfitPage from './pages/OutfitPage';
import Soon from './pages/Soon';

// three.js comes with the editor; keep it out of the gallery's first load.
const EditorPage = lazy(() => import('./pages/EditorPage'));
const editor = (
  <Suspense fallback={<p className="page-loading">에디터를 준비하는 중...</p>}>
    <EditorPage />
  </Suspense>
);

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Gallery kind="items" />} />
        <Route path="outfits" element={<Gallery kind="outfits" />} />
        <Route path="items/:id" element={<ItemPage />} />
        <Route path="outfits/:id" element={<OutfitPage />} />
        <Route path="me" element={<MyPage />} />
        <Route path="create" element={editor} />
        <Route path="items/:id/edit" element={editor} />
        <Route path="dress" element={<Soon title="입혀보기" body="여러 의상을 한 캐릭터에 입혀 보는 화면을 만들고 있어요." />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
