// Style-switch thumbnails: a small offscreen 3D render of one skin, showing only
// the parts a category is about (head for hair/hats, torso+arms for tops, legs
// for bottoms). One WebGL renderer is shared by every thumbnail.
import * as THREE from 'three';
import { boxWithUV, PART_UV, PART_UV2, PART_UV_SLIM, PART_UV2_SLIM } from './viewer.js';
import { thumbMeshes } from './selection.js';

// Camera direction: 45 degrees on every axis (front-right-top), as the owner asked.
// `face` looks at the face more frontally: from 45 degrees above, sunglasses (on
// the lower half of the head front) were hidden behind the crown and every
// eyewear thumbnail looked the same (2026-12-04).
const VIEWS = {
  iso: new THREE.Vector3(1, 1, 1).normalize(),
  face: new THREE.Vector3(0.55, 0.25, 1).normalize(),
};

// Mesh specs: [uvPart, layer, w, h, d, x, y, z]. Mirrors viewer.js placement.
function specs(model) {
  const slim = model === 'slim';
  const armW = slim ? 0.375 : 0.5;
  const armX = slim ? 0.6875 : 0.75;
  const o = 0.0625; // the L2 shell is half a pixel bigger on every side
  return {
    head: [['head', 1, 1, 1, 1, 0, 3.5, 0], ['head', 2, 1 + o, 1 + o, 1 + o, 0, 3.5, 0]],
    body: [['body', 1, 1, 1.5, 0.5, 0, 2.25, 0], ['body', 2, 1 + o, 1.5 + o, 0.5 + o, 0, 2.25, 0]],
    r_arm: [['r_arm', 1, armW, 1.5, 0.5, armX, 2.25, 0], ['r_arm', 2, armW + o, 1.5 + o, 0.5 + o, armX, 2.25, 0]],
    l_arm: [['l_arm', 1, armW, 1.5, 0.5, -armX, 2.25, 0], ['l_arm', 2, armW + o, 1.5 + o, 0.5 + o, -armX, 2.25, 0]],
    r_leg: [['r_leg', 1, 0.5, 1.5, 0.5, 0.25, 0.75, 0], ['r_leg', 2, 0.5 + o, 1.5 + o, 0.5 + o, 0.25, 0.75, 0]],
    l_leg: [['l_leg', 1, 0.5, 1.5, 0.5, -0.25, 0.75, 0], ['l_leg', 2, 0.5 + o, 1.5 + o, 0.5 + o, -0.25, 0.75, 0]],
  };
}

let shared = null;
function sharedRenderer(size) {
  if (!shared) {
    const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, preserveDrawingBuffer: true });
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    shared = { renderer, size: 0 };
  }
  if (shared.size !== size) {
    shared.renderer.setPixelRatio(1);
    shared.renderer.setSize(size, size, false);
    shared.size = size;
  }
  return shared.renderer;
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

// Mesh -> server body group (for the visible-row framing).
const GROUP = { head: 'head', body: 'body', r_arm: 'arms', l_arm: 'arms', r_leg: 'legs', l_leg: 'legs' };
const PART_ROWS = { head: 8, body: 12, arms: 12, legs: 12 };

// Render one thumbnail. `parts` is the server's list (head, body, arms, legs);
// an empty list (the "none" garment) returns null. Returns a PNG data URL.
// The orthographic frame is fitted to the visible boxes INCLUDING the L2 shell,
// so hair sticking out of the head is never cropped; `rows` ({group: [first,
// last]}) narrows a garment's frame to the rows it actually covers.
export async function renderThumb(skinUrl, parts, { model = 'classic', size = 160, rows = null, view = 'iso' } = {}) {
  const viewDir = VIEWS[view] || VIEWS.iso;
  const { meshes: wanted } = thumbMeshes(parts);
  if (!wanted.length) return null;
  const renderer = sharedRenderer(size);
  const texture = await loadTexture(skinUrl);
  const scene = new THREE.Scene();
  scene.add(new THREE.AmbientLight(0xffffff, 1.25));
  const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(4, 8, 6); scene.add(key);
  const fill = new THREE.DirectionalLight(0xffffff, 0.6); fill.position.set(-4, 4, -6); scene.add(fill);

  const slim = model === 'slim';
  const uv1 = slim ? PART_UV_SLIM : PART_UV;
  const uv2 = slim ? PART_UV2_SLIM : PART_UV2;
  // Double-sided: a garment-only texture leaves holes (no skin), and through a
  // hole the inside of the far faces must read as the garment, not vanish.
  const material = new THREE.MeshStandardMaterial({
    map: texture, transparent: true, alphaTest: 0.5, side: THREE.DoubleSide,
  });
  const table = specs(model);
  const box = new THREE.Box3();
  const disposables = [texture, material];
  for (const part of wanted) {
    for (const [uvPart, layer, w, h, d, x, y, z] of table[part]) {
      const geo = boxWithUV(w, h, d, (layer === 1 ? uv1 : uv2)[uvPart]);
      disposables.push(geo);
      const mesh = new THREE.Mesh(geo, material);
      mesh.position.set(x, y, z);
      scene.add(mesh);
      const b = new THREE.Box3(new THREE.Vector3(x - w / 2, y - h / 2, z - d / 2),
                               new THREE.Vector3(x + w / 2, y + h / 2, z + d / 2));
      const range = rows && rows[GROUP[part]];
      if (range) {
        const per = h / PART_ROWS[GROUP[part]];
        b.max.y = y + h / 2 - range[0] * per;
        b.min.y = y + h / 2 - (range[1] + 1) * per;
      }
      box.union(b);
    }
  }
  const center = box.getCenter(new THREE.Vector3());
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 100);
  camera.position.copy(center).addScaledVector(viewDir, 20);
  camera.lookAt(center);
  camera.updateMatrixWorld();
  // Fit: project the 8 corners into camera space and frame them, square.
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  const inv = camera.matrixWorldInverse;
  for (const cx of [box.min.x, box.max.x]) for (const cy of [box.min.y, box.max.y]) for (const cz of [box.min.z, box.max.z]) {
    const p = new THREE.Vector3(cx, cy, cz).applyMatrix4(inv);
    minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
    minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y);
  }
  const half = Math.max(maxX - minX, maxY - minY) / 2 * 1.08;
  const mx = (minX + maxX) / 2, my = (minY + maxY) / 2;
  camera.left = mx - half; camera.right = mx + half;
  camera.top = my + half; camera.bottom = my - half;
  camera.updateProjectionMatrix();

  renderer.setClearColor(0x000000, 0);
  renderer.render(scene, camera);
  const url = renderer.domElement.toDataURL('image/png');
  for (const d of disposables) d.dispose();
  return url;
}
