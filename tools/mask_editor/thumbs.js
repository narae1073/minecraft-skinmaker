// Style-switch thumbnails: a small offscreen 3D render of one skin, showing only
// the parts a category is about (head for hair/hats, torso+arms for tops, legs
// for bottoms). One WebGL renderer is shared by every thumbnail.
import * as THREE from 'three';
import { boxWithUV, PART_UV, PART_UV2, PART_UV_SLIM, PART_UV2_SLIM } from './viewer.js';
import { thumbMeshes, THUMB_HAND_PX } from './selection.js';

const PX = 1.5 / 12;            // one skin pixel in model units (arms are 12px = 1.5)
const ARM_BOTTOM = 2.25 - 0.75; // arm centre y - half height
// Camera direction: 45 degrees on every axis (front-right-top), as the owner asked.
const VIEW_DIR = new THREE.Vector3(1, 1, 1).normalize();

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
    renderer.localClippingEnabled = true;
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

// Render one thumbnail. `parts` is the server's list (head, body, arms, legs).
// Returns a PNG data URL. The orthographic frame is fitted to the visible boxes
// INCLUDING the L2 shell, so hair that sticks out of the head is never cropped.
export async function renderThumb(skinUrl, parts, { model = 'classic', size = 160 } = {}) {
  const renderer = sharedRenderer(size);
  const texture = await loadTexture(skinUrl);
  const scene = new THREE.Scene();
  scene.add(new THREE.AmbientLight(0xffffff, 1.25));
  const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(4, 8, 6); scene.add(key);
  const fill = new THREE.DirectionalLight(0xffffff, 0.6); fill.position.set(-4, 4, -6); scene.add(fill);

  const slim = model === 'slim';
  const uv1 = slim ? PART_UV_SLIM : PART_UV;
  const uv2 = slim ? PART_UV2_SLIM : PART_UV2;
  const material = new THREE.MeshStandardMaterial({ map: texture, transparent: true, alphaTest: 0.5 });
  // Tops show the arms without the hands: cut the bottom of every arm box.
  const cutY = ARM_BOTTOM + THUMB_HAND_PX * PX;
  const armMaterial = material.clone();
  armMaterial.clippingPlanes = [new THREE.Plane(new THREE.Vector3(0, 1, 0), -cutY)];
  const { meshes: wanted, cutHands } = thumbMeshes(parts);
  const table = specs(model);
  const box = new THREE.Box3();
  const disposables = [texture, material, armMaterial];
  for (const part of wanted) {
    for (const [uvPart, layer, w, h, d, x, y, z] of table[part]) {
      const geo = boxWithUV(w, h, d, (layer === 1 ? uv1 : uv2)[uvPart]);
      disposables.push(geo);
      const isArm = part === 'r_arm' || part === 'l_arm';
      const mesh = new THREE.Mesh(geo, isArm && cutHands ? armMaterial : material);
      mesh.position.set(x, y, z);
      scene.add(mesh);
      const b = new THREE.Box3(new THREE.Vector3(x - w / 2, y - h / 2, z - d / 2),
                               new THREE.Vector3(x + w / 2, y + h / 2, z + d / 2));
      if (isArm && cutHands) b.min.y = Math.max(b.min.y, cutY);
      box.union(b);
    }
  }
  const center = box.getCenter(new THREE.Vector3());
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 100);
  camera.position.copy(center).addScaledVector(VIEW_DIR, 20);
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
