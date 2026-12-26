"use client";
import { Canvas, useFrame, useLoader, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef } from "react";
import { Mesh, type Object3D } from "three";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

// Rovnaký pohľad ako na statickom obrázku (design/blender/scene.py), aby prechod medzi nimi nebolo vidno.
const VIEW: [number, number, number] = [21.5, 19.4 + 3.7, 27.6];

/** Kreslí najviac 30 snímok za sekundu a iba keď je scéna viditeľná. Ak zariadenie nestíha, vráti sa obrázok. */
function Clock({ playing, onSlow }: { playing: boolean; onSlow: () => void }) {
  const invalidate = useThree((s) => s.invalidate);
  const seen = useRef({ frames: 0, time: 0 });
  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => invalidate(), 1000 / 30);
    return () => clearInterval(id);
  }, [playing, invalidate]);
  useFrame((_, dt) => {
    const s = seen.current;
    s.frames += 1;
    if (s.frames <= 3 || s.time > 2.5) return;          // prvé snímky ešte pripravujú model, potom sa už nemeria
    s.time += Math.min(dt, 0.5);                        // dlhšia prestávka je skrytá karta, nie pomalé zariadenie
    if (s.time > 2.5 && s.frames < 30) onSlow();
  });
  return null;
}

function Site({ onReady }: { onReady: () => void }) {
  const { scene } = useLoader(GLTFLoader, "/media/stavba.glb", (l) => { l.setMeshoptDecoder(MeshoptDecoder); });
  const root = useMemo(() => scene.clone(true), [scene]);
  const arm = useRef<Object3D | null>(null);
  const hook = useRef<Object3D | null>(null);
  const rest = useRef({ angle: 0, x: 0 });
  const time = useRef(0);
  useEffect(() => {
    root.traverse((o) => { if (o instanceof Mesh) { o.castShadow = true; o.receiveShadow = true; } });
    arm.current = root.getObjectByName("zeriav_otoc") ?? null;
    hook.current = root.getObjectByName("macka") ?? null;
    rest.current = { angle: arm.current?.rotation.y ?? 0, x: hook.current?.position.x ?? 0 };
    const id = requestAnimationFrame(() => requestAnimationFrame(onReady));
    return () => cancelAnimationFrame(id);
  }, [root, onReady]);
  useFrame((_, dt) => {
    time.current += Math.min(dt, 0.1);
    const k = Math.sin((time.current * 2 * Math.PI) / 14);
    if (arm.current) arm.current.rotation.y = rest.current.angle + k * 0.35;
    if (hook.current) hook.current.position.x = rest.current.x + k * 0.6;
  });
  return <primitive object={root} />;
}

function Fit() {
  const { camera, size, invalidate } = useThree();
  useEffect(() => {
    camera.lookAt(0, 3.7, 0);
    // three: šírka záberu 18,2 jednotky ako v Blenderi, orezaná na okraj scény
    camera.zoom = Math.min(size.width / 17.3, size.height / 15.6); // eslint-disable-line react-hooks/immutability -- kamera three.js sa mení priamo
    camera.updateProjectionMatrix();
    invalidate();
  }, [camera, size, invalidate]);
  return null;
}

export default function SiteSceneCanvas({ playing, onReady, onSlow }: { playing: boolean; onReady: () => void; onSlow: () => void }) {
  return (
    <Canvas orthographic shadows="percentage" flat dpr={[1, 1.75]} frameloop="demand" camera={{ position: VIEW, near: 1, far: 90 }} gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}>
      <Fit />
      <Clock playing={playing} onSlow={onSlow} />
      <hemisphereLight args={["#fff6ea", "#b9a88f", 1.7]} />
      <directionalLight position={[10, 18, 13]} intensity={2.5} color="#ffe9cf" castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-0.0006} shadow-normalBias={0.03}>
        <orthographicCamera attach="shadow-camera" args={[-11, 11, 12, -9, 1, 60]} />
      </directionalLight>
      <directionalLight position={[-14, 9, 6]} intensity={0.55} color="#cfe0ff" />
      <Suspense fallback={null}><Site onReady={onReady} /></Suspense>
    </Canvas>
  );
}
