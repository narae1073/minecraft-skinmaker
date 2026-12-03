import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';

// UV rects are ported from frontend/src/skinModel.js (classic layout) so the
// editor viewer and the production viewer agree on the 64x64 atlas.
const S = 64;
const rectUV = ([x, y, w, h]) => [x / S, 1 - (y + h) / S, (x + w) / S, 1 - y / S];
const shiftFaces = (faces, dx, dy) => Object.fromEntries(
  Object.entries(faces).map(([k, [x, y, w, h]]) => [k, [x + dx, y + dy, w, h]]),
);

export function boxWithUV(w, h, d, faces) {
  const geo = new THREE.BoxGeometry(w, h, d);
  const uv = geo.attributes.uv;
  const order = ['px', 'nx', 'py', 'ny', 'pz', 'nz'];
  order.forEach((key, i) => {
    const [u0, v0, u1, v1] = rectUV(faces[key]);
    const [top, bot] = key === 'ny' ? [v0, v1] : [v1, v0];
    uv.setXY(i * 4 + 0, u0, top);
    uv.setXY(i * 4 + 1, u1, top);
    uv.setXY(i * 4 + 2, u0, bot);
    uv.setXY(i * 4 + 3, u1, bot);
  });
  uv.needsUpdate = true;
  return geo;
}

const HEAD = { px: [16, 8, 8, 8], nx: [0, 8, 8, 8], py: [8, 0, 8, 8], ny: [16, 0, 8, 8], pz: [8, 8, 8, 8], nz: [24, 8, 8, 8] };
const BODY = { px: [28, 20, 4, 12], nx: [16, 20, 4, 12], py: [20, 16, 8, 4], ny: [28, 16, 8, 4], pz: [20, 20, 8, 12], nz: [32, 20, 8, 12] };
const ARM = { px: [48, 20, 4, 12], nx: [40, 20, 4, 12], py: [44, 16, 4, 4], ny: [48, 16, 4, 4], pz: [44, 20, 4, 12], nz: [52, 20, 4, 12] };
const LEG = { px: [8, 20, 4, 12], nx: [0, 20, 4, 12], py: [4, 16, 4, 4], ny: [8, 16, 4, 4], pz: [4, 20, 4, 12], nz: [12, 20, 4, 12] };
const LARM = { px: [40, 52, 4, 12], nx: [32, 52, 4, 12], py: [36, 48, 4, 4], ny: [40, 48, 4, 4], pz: [36, 52, 4, 12], nz: [44, 52, 4, 12] };
const LLEG = { px: [24, 52, 4, 12], nx: [16, 52, 4, 12], py: [20, 48, 4, 4], ny: [24, 48, 4, 4], pz: [20, 52, 4, 12], nz: [28, 52, 4, 12] };
export const PART_UV = { head: HEAD, body: BODY, r_arm: ARM, l_arm: LARM, r_leg: LEG, l_leg: LLEG };
// Face names must match skinmaker/format.py, which names the ±x sides
// differently per part: head/body use _cuboid_faces ("right" is the rect at x,
// i.e. the -x side), limbs use _limb_faces ("right" is the +x side). One shared
// table made a 3D click on the head's left paint head.right (2026-12-03).
const LIMB_FACE_NAME = { px: 'right', nx: 'left', py: 'top', ny: 'bottom', pz: 'front', nz: 'back' };
const CUBOID_FACE_NAME = { ...LIMB_FACE_NAME, px: 'left', nx: 'right' };
export const PART_FACE_NAME = {
  head: CUBOID_FACE_NAME, body: CUBOID_FACE_NAME,
  r_arm: LIMB_FACE_NAME, l_arm: LIMB_FACE_NAME, r_leg: LIMB_FACE_NAME, l_leg: LIMB_FACE_NAME,
};
const HEAD2 = shiftFaces(HEAD, 32, 0);
const BODY2 = shiftFaces(BODY, 0, 16);
const ARM2 = shiftFaces(ARM, 0, 16);
const LARM2 = shiftFaces(LARM, 16, 0);
const LEG2 = shiftFaces(LEG, 0, 16);
const LLEG2 = shiftFaces(LLEG, -16, 0);
export const PART_UV2 = { head: HEAD2, body: BODY2, r_arm: ARM2, l_arm: LARM2, r_leg: LEG2, l_leg: LLEG2 };

// Slim model: head/body/legs share the classic rects; arm width is 3px
// (right/left faces stay 4px). Mirrors skinmaker/format.py get_layout("slim").
const SLIM_ARM = { px: [47, 20, 4, 12], nx: [40, 20, 4, 12], py: [44, 16, 3, 4], ny: [47, 16, 3, 4], pz: [44, 20, 3, 12], nz: [51, 20, 3, 12] };
const SLIM_LARM = { px: [39, 52, 4, 12], nx: [32, 52, 4, 12], py: [36, 48, 3, 4], ny: [39, 48, 3, 4], pz: [36, 52, 3, 12], nz: [43, 52, 3, 12] };
export const PART_UV_SLIM = { head: HEAD, body: BODY, r_arm: SLIM_ARM, l_arm: SLIM_LARM, r_leg: LEG, l_leg: LLEG };
const SLIM_ARM2 = shiftFaces(SLIM_ARM, 0, 16);
const SLIM_LARM2 = shiftFaces(SLIM_LARM, 16, 0);
export const PART_UV2_SLIM = { head: HEAD2, body: BODY2, r_arm: SLIM_ARM2, l_arm: SLIM_LARM2, r_leg: LEG2, l_leg: LLEG2 };

export function initViewer(container) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.domElement.style.display = 'block';
  renderer.domElement.style.width = '100%';
  renderer.domElement.style.height = '100%';
  renderer.domElement.addEventListener('contextmenu', (e) => e.preventDefault());
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#17130f');
  const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 100);
  camera.position.set(0, 2.2, 6.5);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enablePan = false;
  controls.enableDamping = true;
  // Left-drag paints (app.js), right-drag erases (app.js). Orbit is on the WHEEL
  // drag, which OrbitControls has no button for, so it is wired below; the wheel
  // alone still zooms.
  controls.mouseButtons = { LEFT: null, MIDDLE: null, RIGHT: null };
  controls.touches = { ONE: null, TWO: THREE.TOUCH.DOLLY_ROTATE };
  controls.dampingFactor = 0.08;
  controls.target.set(0, 0, 0);

  // Orbit on a WHEEL (middle-button) drag. OrbitControls only maps buttons, so
  // the rotation is driven through its public rotateLeft/rotateUp. A plain wheel
  // scroll still zooms (controls.handleMouseWheel), so the two do not conflict:
  // we only take over while the middle button is held.
  const ORBIT_SPEED = 0.0075;
  let orbiting = false;
  let orbitX = 0;
  let orbitY = 0;
  renderer.domElement.addEventListener('pointerdown', (event) => {
    if (event.button !== 1) return;
    orbiting = true;
    orbitX = event.clientX;
    orbitY = event.clientY;
    try { renderer.domElement.setPointerCapture(event.pointerId); } catch {}
    event.preventDefault();
  });
  renderer.domElement.addEventListener('pointermove', (event) => {
    if (!orbiting) return;
    controls.rotateLeft(-(event.clientX - orbitX) * ORBIT_SPEED);
    controls.rotateUp(-(event.clientY - orbitY) * ORBIT_SPEED);
    orbitX = event.clientX;
    orbitY = event.clientY;
    event.preventDefault();
  });
  const endOrbit = (event) => {
    if (!orbiting) return;
    orbiting = false;
    try { renderer.domElement.releasePointerCapture(event.pointerId); } catch {}
  };
  renderer.domElement.addEventListener('pointerup', endOrbit);
  renderer.domElement.addEventListener('pointercancel', endOrbit);

  scene.add(new THREE.AmbientLight(0xffffff, 1.1));
  const key = new THREE.DirectionalLight(0xffffff, 1.8); key.position.set(4, 8, 6); scene.add(key);
  const fill = new THREE.DirectionalLight(0xffffff, 0.7); fill.position.set(-4, 4, -6); scene.add(fill);

  const material = new THREE.MeshStandardMaterial({ transparent: true, alphaTest: 0.5 });
  const group = new THREE.Group();
  group.position.set(0, -2, 0);
  scene.add(group);
  const geos = {
    head: boxWithUV(1, 1, 1, HEAD),
    head2: boxWithUV(1.0625, 1.0625, 1.0625, HEAD2),
    body: boxWithUV(1, 1.5, 0.5, BODY),
    body2: boxWithUV(1.0625, 1.5625, 0.5625, BODY2),
    arm: boxWithUV(0.5, 1.5, 0.5, ARM),
    arm2: boxWithUV(0.5625, 1.5625, 0.5625, ARM2),
    larm: boxWithUV(0.5, 1.5, 0.5, LARM),
    larm2: boxWithUV(0.5625, 1.5625, 0.5625, LARM2),
    slimArm: boxWithUV(0.375, 1.5, 0.5, SLIM_ARM),
    slimArm2: boxWithUV(0.4375, 1.5625, 0.5625, SLIM_ARM2),
    slimLarm: boxWithUV(0.375, 1.5, 0.5, SLIM_LARM),
    slimLarm2: boxWithUV(0.4375, 1.5625, 0.5625, SLIM_LARM2),
    leg: boxWithUV(0.5, 1.5, 0.5, LEG),
    leg2: boxWithUV(0.5625, 1.5625, 0.5625, LEG2),
    lleg: boxWithUV(0.5, 1.5, 0.5, LLEG),
    lleg2: boxWithUV(0.5625, 1.5625, 0.5625, LLEG2),
  };
  const meshes = {};
  const add = (geo, x, y, z, name) => {
    const mesh = new THREE.Mesh(geo, material);
    mesh.position.set(x, y, z);
    mesh.name = name;
    group.add(mesh);
    meshes[name] = mesh;
    return mesh;
  };
  add(geos.head, 0, 3.5, 0, 'head'); add(geos.head2, 0, 3.5, 0, 'head2');
  add(geos.body, 0, 2.25, 0, 'body'); add(geos.body2, 0, 2.25, 0, 'body2');
  add(geos.larm, -0.75, 2.25, 0, 'larm'); add(geos.larm2, -0.75, 2.25, 0, 'larm2');
  add(geos.arm, 0.75, 2.25, 0, 'arm'); add(geos.arm2, 0.75, 2.25, 0, 'arm2');
  add(geos.lleg, -0.25, 0.75, 0, 'lleg'); add(geos.lleg2, -0.25, 0.75, 0, 'lleg2');
  add(geos.leg, 0.25, 0.75, 0, 'leg'); add(geos.leg2, 0.25, 0.75, 0, 'leg2');

  let texture = null;
  let loadToken = 0;
  // Instant preview: show a canvas texture (client-side overlay) until the
  // server render for the same edit arrives.
  // One reusable texture for the instant overlay. Building a fresh CanvasTexture
  // per call (and flagging material.needsUpdate) forced a shader/texture upload
  // many times per second while a stroke was live, which stalled the renderer.
  let canvasTexture = null;

  function setSkinCanvas(canvas) {
    loadToken++;
    if (!canvasTexture) {
      canvasTexture = new THREE.CanvasTexture(canvas);
      canvasTexture.magFilter = THREE.NearestFilter;
      canvasTexture.minFilter = THREE.NearestFilter;
      canvasTexture.colorSpace = THREE.SRGBColorSpace;
      if (texture) texture.dispose();
      texture = canvasTexture;
      material.map = canvasTexture;
      material.needsUpdate = true;
    }
    canvasTexture.image = canvas;
    canvasTexture.needsUpdate = true;
  }

  function setSkin(url) {
    const token = ++loadToken;
    // TextureLoader's loader defaults to withCredentials = false, so a
    // cookie-authenticated URL 401s. The 3D view therefore showed nothing even
    // after a successful login, while the 2D atlas (a plain <img>, which does
    // send cookies same-origin) kept working.
    const loader = new THREE.TextureLoader();
    loader.setWithCredentials?.(true);
    loader.load(url, (t) => {
      if (token !== loadToken) { t.dispose(); return; }
      t.magFilter = THREE.NearestFilter;
      t.minFilter = THREE.NearestFilter;
      t.colorSpace = THREE.SRGBColorSpace;
      t.needsUpdate = true;
      if (texture && texture !== t) texture.dispose();
      // The cached overlay texture dies with `texture`; drop the cache so the
      // next setSkinCanvas builds a live one. Reusing the disposed object meant
      // the 3D preview silently rendered nothing after the first server render.
      canvasTexture = null;
      texture = t;
      material.map = t;
      material.needsUpdate = true;
    });
  }

  function resize() {
    const w = container.clientWidth || 520;
    const h = container.clientHeight || 620;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  window.addEventListener('resize', resize);
  const resizeObserver = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
  if (resizeObserver) resizeObserver.observe(container);
  resize();

  let frameId = 0;
  function animate() {
    frameId = requestAnimationFrame(animate);
    controls.update();
    renderer.render(scene, camera);
  }
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();

  const PART_MESH = {
    head: ['head', 'head2'], body: ['body', 'body2'],
    r_arm: ['arm', 'arm2'], l_arm: ['larm', 'larm2'],
    r_leg: ['leg', 'leg2'], l_leg: ['lleg', 'lleg2'],
  };
  let activeUV = PART_UV;
  let activeUV2 = PART_UV2;

  function setModel(model) {
    const slim = model === 'slim';
    meshes.arm.geometry = slim ? geos.slimArm : geos.arm;
    meshes.arm2.geometry = slim ? geos.slimArm2 : geos.arm2;
    meshes.larm.geometry = slim ? geos.slimLarm : geos.larm;
    meshes.larm2.geometry = slim ? geos.slimLarm2 : geos.larm2;
    // L1 and L2 arms share one x so the overlay stays concentric.
    const armX = slim ? 0.6875 : 0.75;
    meshes.arm.position.x = armX;
    meshes.arm2.position.x = armX;
    meshes.larm.position.x = -armX;
    meshes.larm2.position.x = -armX;
    activeUV = slim ? PART_UV_SLIM : PART_UV;
    activeUV2 = slim ? PART_UV2_SLIM : PART_UV2;
  }

  function pick(part, layer, clientX, clientY) {
    const rect = renderer.domElement.getBoundingClientRect();
    if (clientX < rect.left || clientX > rect.right || clientY < rect.top || clientY > rect.bottom) return null;
    pointer.set(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    raycaster.setFromCamera(pointer, camera);
    const names = PART_MESH[part];
    if (!names) return null;
    const meshName = layer === 'L1' ? names[0] : names[1];
    const mesh = meshes[meshName];
    if (!mesh) return null;
    const hits = raycaster.intersectObject(mesh, false);
    if (!hits.length) return null;
    const hit = hits[0];
    const n = hit.face.normal;
    const ax = Math.abs(n.x), ay = Math.abs(n.y), az = Math.abs(n.z);
    const key = ax >= ay && ax >= az ? (n.x > 0 ? 'px' : 'nx')
      : ay >= az ? (n.y > 0 ? 'py' : 'ny') : (n.z > 0 ? 'pz' : 'nz');
    const faceName = PART_FACE_NAME[part][key];
    const faceRect = (layer === 'L1' ? activeUV : activeUV2)[part][key];
    const px = Math.floor(hit.uv.x * S);
    const py = Math.floor((1 - hit.uv.y) * S);
    const u = px - faceRect[0], v = py - faceRect[1];
    if (u < 0 || u >= faceRect[2] || v < 0 || v >= faceRect[3]) return null;
    return { part, face: `${part}.${faceName}`, u, v, distance: hit.distance };
  }

  // Nearest hit across every part on the given layer, so one stroke can cross
  // body, arms and legs without choosing a tab first.
  function pickAny(layer, clientX, clientY) {
    let best = null;
    for (const part of Object.keys(PART_MESH)) {
      const hit = pick(part, layer, clientX, clientY);
      if (hit && (!best || hit.distance < best.distance)) best = hit;
    }
    return best;
  }

  function pickHead(clientX, clientY, layer) {
    return pick('head', layer, clientX, clientY);
  }

  function setEditableLayer(layers) {
    const selected = Array.isArray(layers) ? layers : [layers];
    const showL2 = selected.includes('L2');
    for (const name of ['head2', 'body2', 'arm2', 'larm2', 'leg2', 'lleg2']) {
      if (meshes[name]) meshes[name].visible = showL2;
    }
  }

  function projectPoint(x, y, z) {
    const v = new THREE.Vector3(x, y, z).project(camera);
    const r = renderer.domElement.getBoundingClientRect();
    return { x: r.left + ((v.x + 1) / 2) * r.width, y: r.top + ((1 - v.y) / 2) * r.height };
  }

  function projectHead() { return projectPoint(0, 1.5, 0); }

  animate();
  setModel('classic');
  // Stop the loop, drop listeners and GPU resources. Call before discarding a viewer.
  function dispose() {
    cancelAnimationFrame(frameId);
    window.removeEventListener('resize', resize);
    if (resizeObserver) resizeObserver.disconnect();
    controls.dispose();
    if (texture) texture.dispose();
    material.dispose();
    renderer.dispose();
    renderer.domElement.remove();
  }

  // PNG of exactly what the viewer shows right now (unsaved edits included: the
  // skin texture is the live preview canvas). Rendering and reading back in the
  // same task keeps the drawing buffer valid without preserveDrawingBuffer.
  // Rendered at 2x the CSS size so the export is not a thumbnail.
  function capture(scale = 2) {
    const canvas = renderer.domElement;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return null;
    const ratio = renderer.getPixelRatio();
    // A white background for the export (owner request); the viewer keeps its
    // dark slot colour on screen.
    const bg = scene.background;
    scene.background = new THREE.Color('#ffffff');
    renderer.setPixelRatio(Math.max(ratio, scale));
    renderer.setSize(w, h, false);
    renderer.render(scene, camera);
    const url = canvas.toDataURL('image/png');
    scene.background = bg;
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, h, false);
    renderer.render(scene, camera);
    return url;
  }

  // Hand tool: a left drag / one-finger drag orbits instead of painting.
  function setOrbitPrimary(on) {
    controls.mouseButtons = { LEFT: on ? THREE.MOUSE.ROTATE : null, MIDDLE: null, RIGHT: null };
    controls.touches = { ONE: on ? THREE.TOUCH.ROTATE : null, TWO: THREE.TOUCH.DOLLY_ROTATE };
    container.dataset.tool = on ? 'hand' : 'draw';
  }

  return { dispose, capture, setOrbitPrimary, setSkin, setSkinCanvas, setModel, controls, camera, resize, pick, pickAny, pickHead, setEditableLayer, projectHead, projectPoint, meshes };
}
