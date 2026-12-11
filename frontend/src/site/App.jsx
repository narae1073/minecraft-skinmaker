import { Route, Routes } from 'react-router-dom';
import Layout from './Layout';
import Gallery from './pages/Gallery';
import ItemPage from './pages/ItemPage';
import MyPage from './pages/MyPage';
import NotFound from './pages/NotFound';
import OutfitPage from './pages/OutfitPage';
import Soon from './pages/Soon';

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Gallery kind="items" />} />
        <Route path="outfits" element={<Gallery kind="outfits" />} />
        <Route path="items/:id" element={<ItemPage />} />
        <Route path="outfits/:id" element={<OutfitPage />} />
        <Route path="me" element={<MyPage />} />
        <Route path="create" element={<Soon title="의상 만들기" body="픽셀 에디터를 만들고 있어요. 곧 여기서 이름을 짓고 카테고리를 골라 의상을 그릴 수 있어요." />} />
        <Route path="items/:id/edit" element={<Soon title="의상 수정" body="픽셀 에디터를 만들고 있어요. 곧 여기서 내 의상을 고칠 수 있어요." />} />
        <Route path="dress" element={<Soon title="입혀보기" body="여러 의상을 한 캐릭터에 입혀 보는 화면을 만들고 있어요." />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
