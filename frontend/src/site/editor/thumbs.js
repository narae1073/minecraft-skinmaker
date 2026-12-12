// Style-card thumbnails (ported from the old editor's thumbs.js): a small
// offscreen 3D render of one skin, showing only the parts a style is about
// (head for hair and hats, torso and arms for tops, legs for bottoms). One WebGL
// renderer is shared by every card.
import * as THREE from 'three';
import { characterGeometries } from '../../skinModel';

const VIEWS = {
  iso: new THREE.Vector3(1, 1, 1).normalize(),
  // Sunglasses sit on the lower half of the head front: look at the face.
  face: new THREE.Vector3(0.55, 0.25, 1).normalize(),
};
// [geometry key, part group, x, y, w, h, d] for the inner layer; the outer
// shell (key + '2') shares the centre and is drawn with it.
const PARTS = (armX, armW) => ({
  head: [['head', 0, 3.5, 0, 1, 1, 1]],
  body: [['body', 0, 2.25, 0, 1, 1.5, 0.5]],
  arms: [['arm', armX, 2.25, 0, armW, 1.5, 0.5], ['larm', -armX, 2.25, 0, armW, 1.5, 0.5]],
  legs: [['leg', 0.25, 0.75, 0, 0.5, 1.5, 0.5], ['lleg', -0.25, 0.75, 0, 0.5, 1.5, 0.5]],
});
const PART_ROWS = { head: 8, body: 12, arms: 12, legs: 12 };
const GEOS = {};   // per body type, built once and shared by every card

let shared = null;
function renderer(size) {
  if (!shared) {
    const r = new THREE.WebGLRenderer({ antialias: false, alpha: true, preserveDrawingBuffer: true });
    r.outputColorSpace = THREE.SRGBColorSpace;
    shared = { r, size: 0 };
  }
  if (shared.size !== size) {
    shared.r.setPixelRatio(1);
    shared.r.setSize(size, size, false);
    shared.size = size;
  }
  return shared.r;
}

function loadTexture(url) {
  return new Promise((resolve, reject) => {
    new THREE.TextureLoader().load(url, (t) => {
      t.magFilter = THREE.NearestFilter;
      t.minFilter = THREE.NearestFilter;
      t.colorSpace = THREE.SRGBColorSpace;
      resolve(t);
    }, undefined, reject);
  });
}

// parts: the server's list (head, body, arms, legs); [] (a "none" garment) gives
// null. rows ({group: [first, last]}) narrows a garment's frame to the rows it
// covers. Returns a PNG data URL.
export async function renderThumb(skinUrl, parts, { model = 'classic', size = 128, rows = null, view = 'iso' } = {}) {
  const wanted = (parts || []).filter((p) => PART_ROWS[p]);
  if (!wanted.length) return null;
  const r = renderer(size);
  const texture = await loadTexture(skinUrl);
  const scene = new THREE.Scene();
  scene.add(new THREE.AmbientLight(0xffffff, 1.25));
  const key = new THREE.DirectionalLight(0xffffff, 1.6);
  key.position.set(4, 8, 6);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xffffff, 0.6);
  fill.position.set(-4, 4, -6);
  scene.add(fill);
  // Double-sided: a garment-only texture leaves holes, and through one the far
  // faces must read as the garment instead of vanishing.
  const material = new THREE.MeshStandardMaterial({ map: texture, transparent: true, alphaTest: 0.5, side: THREE.DoubleSide });
  GEOS[model] ||= characterGeometries(model);
  const { armX, geos } = GEOS[model];
  const table = PARTS(armX, model === 'slim' ? 0.375 : 0.5);
  const box = new THREE.Box3();
  for (const group of wanted) {
    for (const [g, x, y, z, w, h, d] of table[group]) {
      for (const geo of [geos[g], geos[`${g}2`]]) {
        const mesh = new THREE.Mesh(geo, material);
        mesh.position.set(x, y, z);
        scene.add(mesh);
      }
      const o = 0.03125;   // the outer shell is half a pixel bigger
      const b = new THREE.Box3(new THREE.Vector3(x - w / 2 - o, y - h / 2 - o, z - d / 2 - o),
        new THREE.Vector3(x + w / 2 + o, y + h / 2 + o, z + d / 2 + o));
      const range = rows && rows[group];
      if (range) {
        const per = h / PART_ROWS[group];
        b.max.y = y + h / 2 - range[0] * per;
        b.min.y = y + h / 2 - (range[1] + 1) * per;
      }
      box.union(b);
    }
  }
  const viewDir = VIEWS[view] || VIEWS.iso;
  const center = box.getCenter(new THREE.Vector3());
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 100);
  camera.position.copy(center).addScaledVector(viewDir, 20);
  camera.lookAt(center);
  camera.updateMatrixWorld();
  // Fit: project the 8 corners into camera space and frame them, square.
  let minX = Infinity; let maxX = -Infinity; let minY = Infinity; let maxY = -Infinity;
  for (const cx of [box.min.x, box.max.x]) {
    for (const cy of [box.min.y, box.max.y]) {
      for (const cz of [box.min.z, box.max.z]) {
        const p = new THREE.Vector3(cx, cy, cz).applyMatrix4(camera.matrixWorldInverse);
        minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
        minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y);
      }
    }
  }
  const half = (Math.max(maxX - minX, maxY - minY) / 2) * 1.08;
  const mx = (minX + maxX) / 2;
  const my = (minY + maxY) / 2;
  camera.left = mx - half; camera.right = mx + half;
  camera.top = my + half; camera.bottom = my - half;
  camera.updateProjectionMatrix();
  r.setClearColor(0x000000, 0);
  r.render(scene, camera);
  const url = r.domElement.toDataURL('image/png');
  texture.dispose();
  material.dispose();
  return url;
}
