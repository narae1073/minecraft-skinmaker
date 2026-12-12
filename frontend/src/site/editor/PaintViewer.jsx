import { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useThree } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import * as THREE from 'three';
import { TEXTURE } from '../../community/compose';
import { highlight, texelFromUV } from './pixels';
import { characterGeometries } from '../../skinModel';

// Mesh -> [part, layer] and its place on the body (same as Skin3DViewer).
const MESHES = [
  ['head', 'head', 0, [0, 3.5, 0]], ['head2', 'head', 1, [0, 3.5, 0]],
  ['body', 'body', 0, [0, 2.25, 0]], ['body2', 'body', 1, [0, 2.25, 0]],
  ['larm', 'l_arm', 0, 'left'], ['larm2', 'l_arm', 1, 'left'],
  ['arm', 'r_arm', 0, 'right'], ['arm2', 'r_arm', 1, 'right'],
  ['lleg', 'l_leg', 0, [-0.25, 0.75, 0]], ['lleg2', 'l_leg', 1, [-0.25, 0.75, 0]],
  ['leg', 'r_leg', 0, [0.25, 0.75, 0]], ['leg2', 'r_leg', 1, [0.25, 0.75, 0]],
];
// The body-part toggles (보기 > 부위) hide whole groups, to reach an inner arm.
const GROUP = { head: 'head', body: 'body', r_arm: 'arms', l_arm: 'arms', r_leg: 'legs', l_leg: 'legs' };
const NONE = new Set();
const NO_RAYCAST = () => null;

function Character({ image, model, layer, hidden = NONE, painting, paintable, onStrokeStart, onStroke, onHover }) {
  const { armX, geos } = useMemo(() => characterGeometries(model), [model]);
  const canvas = useMemo(() => {
    const c = document.createElement('canvas');
    c.width = TEXTURE;
    c.height = TEXTURE;
    return c;
  }, []);
  const texture = useMemo(() => {
    const t = new THREE.CanvasTexture(canvas);
    t.magFilter = THREE.NearestFilter;
    t.minFilter = THREE.NearestFilter;
    t.generateMipmaps = false;
    t.colorSpace = THREE.SRGBColorSpace;
    return t;
  }, [canvas]);
  const material = useMemo(() => new THREE.MeshStandardMaterial({ map: texture, transparent: true, alphaTest: 0.5 }), [texture]);
  // While painting the inner layer the outer one stays visible but faint, so a
  // hat or a jacket on L2 never disappears and the skin under it can be reached.
  const faint = useMemo(() => new THREE.MeshStandardMaterial({
    map: texture, transparent: true, opacity: 0.3, alphaTest: 0.1, depthWrite: false,
  }), [texture]);
  useEffect(() => () => { texture.dispose(); material.dispose(); faint.dispose(); }, [texture, material, faint]);

  useEffect(() => {
    canvas.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(image), TEXTURE, TEXTURE), 0, 0);
    // eslint-disable-next-line react-hooks/immutability -- a three.js texture is mutable by design
    texture.needsUpdate = true;
  }, [image, canvas, texture]);

  const hit = (e) => texelFromUV(model, e.object.userData.part, e.object.userData.layer, e.uv);
  const handlers = (active) => (active ? {
    onPointerDown: (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.stopPropagation();
      painting.current = true;
      onStrokeStart(hit(e));
    },
    onPointerMove: (e) => {
      // A mouse or pen shows where the brush will land; a finger has no hover.
      if (e.pointerType !== 'touch') onHover?.(hit(e));
      if (!painting.current) return;
      e.stopPropagation();
      onStroke([hit(e)]);
    },
    onPointerOut: () => onHover?.(null),
  } : {});

  return (
    <group position={[0, -2, 0]}>
      {MESHES.filter(([, part]) => !hidden.has(GROUP[part])).map(([key, part, l, pos]) => {
        const position = pos === 'left' ? [-armX, 2.25, 0] : pos === 'right' ? [armX, 2.25, 0] : pos;
        const active = paintable && l === (layer === 'L2' ? 1 : 0);
        return (
          <mesh
            key={key}
            position={position}
            geometry={geos[key]}
            material={paintable && l === 1 && layer === 'L1' ? faint : material}
            userData={{ part, layer: l }}
            raycast={active ? THREE.Mesh.prototype.raycast : NO_RAYCAST}
            {...handlers(active)}
          />
        );
      })}
    </group>
  );
}

const VIEWS = { front: [0, 2, 5], back: [0, 2, -5], left: [5, 2, 0], right: [-5, 2, 0] };

function CameraRig({ view, controls }) {
  const { camera } = useThree();
  useEffect(() => {
    if (!view) return;
    camera.position.set(...VIEWS[view.name]);
    controls.current?.target.set(0, 0, 0);
    controls.current?.update();
  }, [view, camera, controls]);
  return null;
}

// Left button / one finger paints; right button / two fingers turn and zoom.
// With paintable={false} it is a plain viewer: any button or finger turns it.
// cursor(i) -> the texels a click at i would change; they are marked while the
// mouse is over the character.
export default function PaintViewer({ image, model, layer = 'L2', hidden, view, paintable = true, cursor, onStrokeStart, onStroke, onStrokeEnd, label, children }) {
  const painting = useRef(false);
  const controls = useRef(null);
  const [hover, setHover] = useState(null);
  const shown = useMemo(
    () => (hover === null || !cursor || !paintable ? image : highlight(image, cursor(hover))),
    [image, hover, cursor, paintable],
  );
  useEffect(() => {
    const end = () => {
      if (!painting.current) return;
      painting.current = false;
      onStrokeEnd?.();
    };
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    return () => {
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
    };
  }, [onStrokeEnd]);

  return (
    <div className="paint-viewer" role="img" aria-label={label} onContextMenu={(e) => e.preventDefault()}>
      <Canvas camera={{ position: [0, 2, 5], fov: 50 }} gl={{ alpha: true, antialias: true }}>
        <ambientLight intensity={1.1} />
        <directionalLight position={[4, 8, 6]} intensity={1.8} />
        <directionalLight position={[-4, 4, -6]} intensity={0.7} />
        <Character image={shown} model={model} layer={layer} hidden={hidden} painting={painting} paintable={paintable}
          onStrokeStart={onStrokeStart} onStroke={onStroke} onHover={paintable ? setHover : undefined} />
        <OrbitControls
          ref={controls}
          enablePan={false}
          minDistance={2.5}
          maxDistance={9}
          mouseButtons={paintable
            ? { LEFT: null, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE }
            : { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE }}
          touches={paintable
            ? { ONE: null, TWO: THREE.TOUCH.DOLLY_ROTATE }
            : { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_ROTATE }}
        />
        <CameraRig view={view} controls={controls} />
      </Canvas>
      {children}
    </div>
  );
}
