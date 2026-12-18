import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { Box, Layers, RefreshCw, RotateCw, Sun } from "lucide-react";

type ShadingMode = "pbr" | "wireframe" | "clay" | "normal" | "uv";
type LightingPreset = "film_studio" | "gothic_catacomb" | "exterior";
type LodLevel = "game_glb" | "game_glb_lod1" | "game_glb_lod2";

interface Viewport3DProps {
  glbUrls: Partial<Record<LodLevel, string>>;
  assetHeightM: number;
  facing: string;
  pivot: string;
}

function makeUvCheckerTexture(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext("2d")!;
  const cells = 8;
  const step = canvas.width / cells;
  for (let y = 0; y < cells; y++) {
    for (let x = 0; x < cells; x++) {
      ctx.fillStyle = (x + y) % 2 === 0 ? "#1e293b" : "#38bdf8";
      ctx.fillRect(x * step, y * step, step, step);
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(3, 3);
  return tex;
}

export const Viewport3D: React.FC<Viewport3DProps> = ({ glbUrls, assetHeightM, facing, pivot }) => {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [shading, setShading] = useState<ShadingMode>("pbr");
  const [lighting, setLighting] = useState<LightingPreset>("gothic_catacomb");
  const [lod, setLod] = useState<LodLevel>("game_glb");
  const [autoRotate, setAutoRotate] = useState(true);
  const [showBounds, setShowBounds] = useState(false);
  const [meshStats, setMeshStats] = useState<{ tris: number; verts: number; parts: number }>({
    tris: 0,
    verts: 0,
    parts: 0,
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sceneRef = useRef<THREE.Scene | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const modelRootRef = useRef<THREE.Group | null>(null);
  const bboxHelperRef = useRef<THREE.BoxHelper | null>(null);
  const lightsRef = useRef<{
    ambient: THREE.AmbientLight;
    key: THREE.DirectionalLight;
    fill: THREE.DirectionalLight;
    rim: THREE.DirectionalLight;
  } | null>(null);
  const origMaterialsRef = useRef<Map<THREE.Mesh, THREE.Material | THREE.Material[]>>(new Map());
  const uvTexRef = useRef<THREE.CanvasTexture | null>(null);

  const activeUrl = glbUrls[lod] || glbUrls.game_glb;

  // Initialize Three.js renderer & scene once
  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#0b0e15");
    sceneRef.current = scene;

    const camera = new THREE.PerspectiveCamera(42, container.clientWidth / Math.max(container.clientHeight, 1), 0.02, 200);
    camera.position.set(2.4, 1.8, 3.0);
    cameraRef.current = camera;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    container.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.06;
    controls.autoRotate = true;
    controls.autoRotateSpeed = 1.25;
    controlsRef.current = controls;

    // Ground grid & -Z Forward indicator arrow
    const grid = new THREE.GridHelper(10, 20, 0x334155, 0x1a2232);
    scene.add(grid);

    const forwardArrow = new THREE.ArrowHelper(
      new THREE.Vector3(0, 0, -1),
      new THREE.Vector3(0, 0.01, 0),
      1.1,
      0x38bdf8,
      0.18,
      0.1
    );
    scene.add(forwardArrow);

    const ambient = new THREE.AmbientLight(0x94a3b8, 0.65);
    const key = new THREE.DirectionalLight(0xffeedd, 2.2);
    key.position.set(4, 6, 4);
    const fill = new THREE.DirectionalLight(0x60a5fa, 0.9);
    fill.position.set(-4, 3, 2);
    const rim = new THREE.DirectionalLight(0x38bdf8, 1.6);
    rim.position.set(0, 4, -5);
    scene.add(ambient, key, fill, rim);
    lightsRef.current = { ambient, key, fill, rim };

    const modelRoot = new THREE.Group();
    scene.add(modelRoot);
    modelRootRef.current = modelRoot;

    uvTexRef.current = makeUvCheckerTexture();

    let animId = 0;
    const animate = () => {
      animId = requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    const ro = new ResizeObserver(() => {
      if (!container) return;
      const w = container.clientWidth;
      const h = Math.max(container.clientHeight, 1);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    ro.observe(container);

    return () => {
      cancelAnimationFrame(animId);
      ro.disconnect();
      controls.dispose();
      renderer.dispose();
      uvTexRef.current?.dispose();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, []);

  // Update autoRotate toggle
  useEffect(() => {
    if (controlsRef.current) {
      controlsRef.current.autoRotate = autoRotate;
    }
  }, [autoRotate]);

  // Update Lighting preset
  useEffect(() => {
    const lights = lightsRef.current;
    const scene = sceneRef.current;
    if (!lights || !scene) return;
    if (lighting === "film_studio") {
      scene.background = new THREE.Color("#14171f");
      lights.ambient.color.setHex(0xe2e8f0);
      lights.ambient.intensity = 0.85;
      lights.key.color.setHex(0xffffff);
      lights.key.intensity = 2.0;
      lights.fill.color.setHex(0xdbeafe);
      lights.fill.intensity = 1.0;
      lights.rim.color.setHex(0xf8fafc);
      lights.rim.intensity = 1.1;
    } else if (lighting === "exterior") {
      scene.background = new THREE.Color("#131b2b");
      lights.ambient.color.setHex(0xbae6fd);
      lights.ambient.intensity = 0.75;
      lights.key.color.setHex(0xfde68a);
      lights.key.intensity = 2.6;
      lights.fill.color.setHex(0x93c5fd);
      lights.fill.intensity = 0.85;
      lights.rim.color.setHex(0xfdba74);
      lights.rim.intensity = 1.1;
    } else {
      // Gothic Catacomb (Iron Breach Forward+ style)
      scene.background = new THREE.Color("#090b12");
      lights.ambient.color.setHex(0x64748b);
      lights.ambient.intensity = 0.55;
      lights.key.color.setHex(0xffb77a);
      lights.key.intensity = 2.3;
      lights.fill.color.setHex(0x3b82f6);
      lights.fill.intensity = 0.85;
      lights.rim.color.setHex(0x38bdf8);
      lights.rim.intensity = 2.1;
    }
  }, [lighting]);

  // Load GLB when URL changes
  useEffect(() => {
    const root = modelRootRef.current;
    const scene = sceneRef.current;
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    if (!root || !scene || !camera || !controls) return;

    // Clear previous model & bbox
    while (root.children.length) {
      root.remove(root.children[0]);
    }
    origMaterialsRef.current.clear();
    if (bboxHelperRef.current) {
      scene.remove(bboxHelperRef.current);
      bboxHelperRef.current = null;
    }

    if (!activeUrl) {
      setMeshStats({ tris: 0, verts: 0, parts: 0 });
      return;
    }

    setMeshStats({ tris: 0, verts: 0, parts: 0 });
    setLoading(true);
    setError(null);
    const loader = new GLTFLoader();
    loader.load(
      activeUrl,
      (gltf) => {
        const obj = gltf.scene;
        let tris = 0;
        let verts = 0;
        let parts = 0;
        obj.traverse((child) => {
          if ((child as THREE.Mesh).isMesh) {
            const m = child as THREE.Mesh;
            parts += 1;
            origMaterialsRef.current.set(m, m.material);
            const g = m.geometry;
            if (g.attributes.position) verts += g.attributes.position.count;
            if (g.index) tris += Math.floor(g.index.count / 3);
            else if (g.attributes.position) tris += Math.floor(g.attributes.position.count / 3);
          }
        });
        root.add(obj);
        setMeshStats({ tris, verts, parts });

        // Frame camera cleanly around bounding box
        const box = new THREE.Box3().setFromObject(obj);
        const size = box.getSize(new THREE.Vector3());
        const center = box.getCenter(new THREE.Vector3());
        const maxDim = Math.max(size.x, size.y, size.z, 0.4);
        const dist = maxDim * 1.85;
        camera.position.set(center.x + dist * 0.65, center.y + dist * 0.35, center.z - dist * 0.85);
        controls.target.copy(center);
        controls.update();

        const helper = new THREE.BoxHelper(obj, 0x38bdf8);
        helper.visible = showBounds;
        scene.add(helper);
        bboxHelperRef.current = helper;

        setLoading(false);
      },
      undefined,
      (err) => {
        setError(`Failed to load GLB: ${String(err)}`);
        setLoading(false);
      }
    );
  }, [activeUrl]);

  // Apply shading mode changes
  useEffect(() => {
    const root = modelRootRef.current;
    if (!root) return;
    const clayMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.62, metalness: 0.05 });
    const normMat = new THREE.MeshNormalMaterial();
    const uvMat = new THREE.MeshStandardMaterial({ map: uvTexRef.current || undefined, roughness: 0.5 });

    root.traverse((child) => {
      if (!(child as THREE.Mesh).isMesh) return;
      const m = child as THREE.Mesh;
      const orig = origMaterialsRef.current.get(m);
      if (!orig) return;

      if (shading === "pbr") {
        m.material = orig;
        if (Array.isArray(orig)) orig.forEach((mat) => ((mat as THREE.MeshStandardMaterial).wireframe = false));
        else (orig as THREE.MeshStandardMaterial).wireframe = false;
      } else if (shading === "wireframe") {
        m.material = orig;
        if (Array.isArray(orig)) orig.forEach((mat) => ((mat as THREE.MeshStandardMaterial).wireframe = true));
        else (orig as THREE.MeshStandardMaterial).wireframe = true;
      } else if (shading === "clay") {
        m.material = clayMat;
      } else if (shading === "normal") {
        m.material = normMat;
      } else if (shading === "uv") {
        m.material = uvMat;
      }
    });
  }, [shading, activeUrl, loading]);

  useEffect(() => {
    if (bboxHelperRef.current) {
      bboxHelperRef.current.visible = showBounds;
    }
  }, [showBounds]);

  return (
    <div className="viewport-container">
      <div ref={mountRef} style={{ width: "100%", height: "100%" }} />

      <div className="viewport-overlay-top">
        <div className="viewport-toolbar">
          {(["pbr", "wireframe", "clay", "normal", "uv"] as ShadingMode[]).map((m) => (
            <button
              key={m}
              className={`btn sm ${shading === m ? "active-toggle" : ""}`}
              onClick={() => setShading(m)}
            >
              {m.toUpperCase()}
            </button>
          ))}
        </div>

        <div className="viewport-toolbar">
          <Layers size={13} style={{ margin: "4px 4px", color: "#94a3b8" }} />
          {(
            [
              ["game_glb", "LOD0"],
              ["game_glb_lod1", "LOD1"],
              ["game_glb_lod2", "LOD2"],
            ] as Array<[LodLevel, string]>
          ).map(([key, label]) => (
            <button
              key={key}
              className={`btn sm ${lod === key ? "active-toggle" : ""}`}
              disabled={!glbUrls[key]}
              onClick={() => setLod(key)}
            >
              {label}
            </button>
          ))}

          <span style={{ width: 1, background: "#262f42", margin: "2px 4px" }} />
          <Sun size={13} style={{ margin: "4px 2px", color: "#94a3b8" }} />
          <select
            value={lighting}
            onChange={(e) => setLighting(e.target.value as LightingPreset)}
            style={{ width: "auto", padding: "3px 6px", fontSize: 11 }}
          >
            <option value="gothic_catacomb">Gothic Game</option>
            <option value="film_studio">Film Neutral</option>
            <option value="exterior">Exterior</option>
          </select>

          <button
            className={`btn sm ${autoRotate ? "active-toggle" : ""}`}
            onClick={() => setAutoRotate((v) => !v)}
            title="Toggle turntable"
          >
            <RotateCw size={12} />
          </button>
          <button
            className={`btn sm ${showBounds ? "active-toggle" : ""}`}
            onClick={() => setShowBounds((v) => !v)}
            title="Toggle bounding box"
          >
            <Box size={12} />
          </button>
        </div>
      </div>

      {loading && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            display: "grid",
            placeItems: "center",
            background: "rgba(9,11,18,0.55)",
            pointerEvents: "none",
          }}
        >
          <div className="pill info">
            <RefreshCw size={13} className="spin" /> Loading 3D Mesh...
          </div>
        </div>
      )}

      {error && (
        <div style={{ position: "absolute", bottom: 54, left: 12 }} className="pill err">
          {error}
        </div>
      )}

      <div className="viewport-hud">
        <span>TRIS: {meshStats.tris.toLocaleString()}</span>
        <span>VERTS: {meshStats.verts.toLocaleString()}</span>
        <span>PARTS: {meshStats.parts}</span>
        <span>HEIGHT: {assetHeightM.toFixed(2)}m</span>
        <span>FORWARD: {facing}</span>
        <span>PIVOT: {pivot}</span>
      </div>
    </div>
  );
};
