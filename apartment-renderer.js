import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

const CAMERAS = {
  three: { eye: [14, 14, 16], target: [4.6, 0.3, 3.6], zoom: 1 },
  plan: { eye: [4.6, 19, 3.61], target: [4.6, 0, 3.6], zoom: 1 },
  entry: { eye: [16, 9.5, 2.4], target: [6.8, 0.55, 5.2], zoom: 1.65 }
};
const LABEL_OFFSETS = {
  streamer: [-12, -24],
  phone: [-12, -18],
  gateway: [28, 8],
  lock: [-24, -23],
  labService: [6, -23]
};
const COLORS = { allowed: 0x167155, blocked: 0xa82e26 };
const point = (x, y, z) => new THREE.Vector3(x, y, z);

export async function createApartmentRenderer(host, names, onSelect) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
  try {
    const { scene: model } = await new GLTFLoader().loadAsync("./assets/apartment.glb");
    return mountScene(host, names, onSelect, renderer, model);
  } catch (error) {
    renderer.dispose();
    throw error;
  }
}

function mountScene(host, names, onSelect, renderer, model) {
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.6));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.domElement.setAttribute("aria-label", "Interactive 3D apartment");
  host.prepend(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xe4ded3);
  scene.add(model, new THREE.HemisphereLight(0xfff7e9, 0x9a8b7b, 2.15));
  model.traverse((object) => {
    if (object.isMesh) object.castShadow = object.receiveShadow = true;
  });
  const sun = new THREE.DirectionalLight(0xffe6c6, 2.6);
  sun.position.set(-2, 10, 1);
  sun.target.position.set(4.6, 0, 3.6);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -8, right: 8, top: 8, bottom: -8, near: 0.1, far: 24 });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.normalBias = 0.025;
  sun.shadow.bias = -0.00015;
  scene.add(sun, sun.target);
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(200, 200),
    new THREE.MeshStandardMaterial({ color: 0xdcd5c9, roughness: 1 })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = -0.34;
  ground.receiveShadow = true;
  scene.add(ground);

  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 70);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enablePan = false;
  controls.minPolarAngle = 0.04;
  controls.maxPolarAngle = 1.35;
  controls.minZoom = 0.7;
  controls.maxZoom = 3.1;

  model.updateMatrixWorld(true);
  const anchors = new Map(Object.keys(names).map((id) => {
    const marker = model.getObjectByName("anchor_" + id);
    if (!marker) throw new Error("Missing apartment device anchor: " + id);
    return [id, marker.getWorldPosition(new THREE.Vector3())];
  }));
  const labelLayer = document.createElement("div");
  labelLayer.className = "model-labels";
  const labels = new Map(Object.entries(names).map(([id, name]) => {
    const label = document.createElement("button");
    label.className = "model-device";
    label.type = "button";
    label.dataset.device = id;
    label.textContent = name;
    label.addEventListener("click", () => onSelect(id));
    labelLayer.append(label);
    return [id, label];
  }));
  const badge = document.createElement("div");
  badge.className = "model-badge";
  host.append(labelLayer, badge);

  const overlay = new THREE.Group();
  scene.add(overlay);
  const lineMaterial = {};
  for (const [result, color] of Object.entries(COLORS)) {
    lineMaterial[result] = new THREE.MeshBasicMaterial({ color, depthTest: false, depthWrite: false });
  }
  const cylinder = new THREE.CylinderGeometry(0.026, 0.026, 1, 10);
  const packet = new THREE.Mesh(new THREE.SphereGeometry(0.067, 14, 10), lineMaterial.allowed);
  packet.renderOrder = 22;
  scene.add(packet);
  const blockedMark = document.createElement("span");
  blockedMark.className = "model-block";
  blockedMark.textContent = "×";
  blockedMark.setAttribute("aria-hidden", "true");
  labelLayer.append(blockedMark);

  let width = 0;
  let height = 0;
  let dirty = true;
  let current = null;
  let route = null;
  controls.addEventListener("change", () => { dirty = true; });

  function preset(name) {
    const spec = CAMERAS[name];
    camera.position.fromArray(spec.eye);
    controls.target.fromArray(spec.target);
    camera.zoom = spec.zoom;
    camera.updateProjectionMatrix();
    controls.update();
    dirty = true;
  }

  function size() {
    const w = host.clientWidth;
    const h = host.clientHeight;
    if (!w || !h || (w === width && h === height)) return;
    width = w;
    height = h;
    const aspect = width / height;
    const vertical = Math.max(10.3, 12.35 / aspect);
    camera.left = -vertical * aspect / 2;
    camera.right = -camera.left;
    camera.top = vertical / 2;
    camera.bottom = -camera.top;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    dirty = true;
  }

  function addSegment(a, b, material) {
    const mesh = new THREE.Mesh(cylinder, material);
    mesh.position.copy(a).lerp(b, 0.5);
    mesh.quaternion.setFromUnitVectors(point(0, 1, 0), b.clone().sub(a).normalize());
    mesh.scale.y = a.distanceTo(b);
    mesh.renderOrder = 20;
    overlay.add(mesh);
  }

  function setRoute(flow) {
    overlay.clear();
    route = null;
    if (!flow) return;
    const source = anchors.get(flow.from);
    const firewall = anchors.get("gateway");
    const floor = 0.11;
    const points = flow.from === "streamer"
      ? [source, point(source.x, floor, 0.90), point(6.11, floor, 0.90), point(6.11, floor, 4.80), point(8.55, floor, 4.80), firewall]
      : [source, point(source.x, floor, 2.90), point(6.52, floor, 2.90), point(6.52, floor, 5.45), firewall];
    if (!flow.blocked) {
      const target = anchors.get(flow.to);
      points.push(flow.to === "lock" ? point(8.54, floor, 6.66) : point(8.80, floor, 2.69), target);
    }
    route = new THREE.CurvePath();
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1], b = points[i];
      route.add(new THREE.LineCurve3(a, b));
      if (!flow.blocked) {
        addSegment(a, b, lineMaterial.allowed);
      } else {
        const length = a.distanceTo(b);
        for (let start = 0; start < length; start += 0.28) {
          const end = Math.min(start + 0.16, length);
          addSegment(a.clone().lerp(b, start / length), a.clone().lerp(b, end / length), lineMaterial.blocked);
        }
      }
    }
    packet.material = flow.blocked ? lineMaterial.blocked : lineMaterial.allowed;
  }

  function project(position, element, [dx, dy], margin) {
    const ndc = position.clone().project(camera);
    const x = (1 + ndc.x) * width / 2;
    const y = (1 - ndc.y) * height / 2;
    element.hidden = ndc.z < -1 || ndc.z > 1 || x < -8 || x > width + 8 || y < -8 || y > height + 8;
    element.style.left = Math.max(margin, Math.min(width - margin, x + dx)) + "px";
    element.style.top = Math.max(13, Math.min(height - 13, y + dy)) + "px";
  }

  function draw(state) {
    size();
    controls.update();
    if (state.flow !== current?.flow || state.showPaths !== current?.showPaths) {
      setRoute(state.showPaths ? state.flow : null);
      dirty = true;
    }
    const moving = route && state.progress !== null;
    const wasMoving = packet.visible;
    packet.visible = Boolean(moving);
    if (moving) packet.position.copy(route.getPoint(state.progress));
    const moved = dirty;
    if (dirty || moving || wasMoving) {
      renderer.render(scene, camera);
      dirty = false;
    }
    if (!current || state.source !== current.source) {
      badge.textContent = state.source === "live" ? "Pi lab · Live feed" : "Pi lab · Demo";
    }
    if (!current || state.selected !== current.selected || state.showLabels !== current.showLabels) {
      labelLayer.dataset.labels = state.showLabels ? "visible" : "hidden";
      for (const [id, label] of labels) label.setAttribute("aria-pressed", String(id === state.selected));
    }
    if (moved) {
      for (const [id, label] of labels) project(anchors.get(id), label, LABEL_OFFSETS[id], 73);
      if (route && state.flow.blocked) project(anchors.get("gateway"), blockedMark, [0, 0], 10);
      else blockedMark.hidden = true;
    }
    current = state;
  }

  const raycaster = new THREE.Raycaster();
  const hit = new THREE.Vector3();
  let pointerDown;
  renderer.domElement.addEventListener("pointerdown", (event) => {
    pointerDown = [event.clientX, event.clientY];
  });
  renderer.domElement.addEventListener("pointerup", (event) => {
    if (!pointerDown || Math.hypot(event.clientX - pointerDown[0], event.clientY - pointerDown[1]) > 5) return;
    const rect = renderer.domElement.getBoundingClientRect();
    raycaster.setFromCamera(new THREE.Vector2(
      2 * (event.clientX - rect.left) / width - 1,
      1 - 2 * (event.clientY - rect.top) / height
    ), camera);
    let closest = Infinity;
    let device;
    for (const [id, position] of anchors) {
      if (!raycaster.ray.intersectSphere(new THREE.Sphere(position, 0.23), hit)) continue;
      const distance = hit.distanceToSquared(camera.position);
      if (distance < closest) {
        closest = distance;
        device = id;
      }
    }
    if (device) onSelect(device);
  });
  preset("three");
  return { draw, preset };
}
