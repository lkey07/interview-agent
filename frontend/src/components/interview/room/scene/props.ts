import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

export type TimeOfDay = 'day' | 'dusk' | 'night';

export interface Light {
  sky: [string, string, string];
  far: string;
  near: string;
  /** Share of the windows across the street with the light on. */
  lit: number;
  sun: string;
  sunPower: number;
  room: number;
  lamp: number;
  exposure: number;
}

export const LIGHT: Record<TimeOfDay, Light> = {
  day: {
    sky: ['#8fbfe8', '#cfe3f2', '#f3ead9'],
    far: '#a9bccb',
    near: '#7f95a6',
    lit: 0.05,
    sun: '#fff1dc',
    sunPower: 1.9,
    room: 0.5,
    lamp: 0.6,
    exposure: 0.92,
  },
  dusk: {
    sky: ['#33426f', '#b9718a', '#f6b27a'],
    far: '#6d5f7f',
    near: '#3a3a55',
    lit: 0.45,
    sun: '#ffb37a',
    sunPower: 2.1,
    room: 0.4,
    lamp: 5,
    exposure: 1.02,
  },
  night: {
    sky: ['#0a1226', '#16233f', '#31405f'],
    far: '#1b2740',
    near: '#0f1729',
    lit: 0.6,
    sun: '#a9bcff',
    sunPower: 0.45,
    room: 0.3,
    lamp: 9,
    exposure: 1.12,
  },
};

/** The same numbers every time, so that a room looks the same on every visit. */
export function randomFrom(seed: number) {
  let value = seed;
  return () => (value = (value * 16807) % 2147483647) / 2147483647;
}

export function drawn(
  width: number,
  height: number,
  draw: (g: CanvasRenderingContext2D, width: number, height: number) => void,
): THREE.CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  draw(canvas.getContext('2d')!, width, height);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

export const material = (
  color: string,
  roughness = 0.8,
  more: THREE.MeshStandardMaterialParameters = {},
) => new THREE.MeshStandardMaterial({ color, roughness, ...more });

export const box = (width: number, height: number, depth: number, radius = 0.01) =>
  new RoundedBoxGeometry(width, height, depth, 3, radius);

export const cylinder = (top: number, bottom: number, height: number, open = false) =>
  new THREE.CylinderGeometry(top, bottom, height, 40, 1, open);

export const wood = (base: string, grain: string, planks: number) =>
  drawn(1024, 1024, (g, w, h) => {
    const random = randomFrom(11);
    g.fillStyle = base;
    g.fillRect(0, 0, w, h);
    g.strokeStyle = grain;
    for (let i = 0; i < 1500; i += 1) {
      const y = random() * h;
      const bend = () => y + random() * 14 - 7;
      g.globalAlpha = 0.03 + random() * 0.09;
      g.beginPath();
      g.moveTo(0, y);
      g.bezierCurveTo(w / 3, bend(), w / 1.5, bend(), w, bend());
      g.stroke();
    }
    g.globalAlpha = 0.45;
    g.fillStyle = '#1a100a';
    for (let i = 0; i < planks; i += 1) {
      g.fillRect(0, (i * h) / planks, w, 2);
      g.fillRect((i % 2 ? 0.3 : 0.75) * w, (i * h) / planks, 2, h / planks);
    }
  });

export interface Place {
  scene: THREE.Scene;
  light: Light;
  add: <G extends THREE.BufferGeometry>(
    geometry: G,
    material: THREE.Material,
    x: number,
    y: number,
    z: number,
    shadow?: boolean,
  ) => THREE.Mesh<G>;
}

export function sky(g: CanvasRenderingContext2D, light: Light, width: number, height: number) {
  const gradient = g.createLinearGradient(0, 0, 0, height * 0.8);
  light.sky.forEach((color, index) => gradient.addColorStop(index / 2, color));
  g.fillStyle = gradient;
  g.fillRect(0, 0, width, height);
}

/** What is outside: a picture far behind the window, which moves a little when the camera does. */
export function view(place: Place, picture: THREE.Texture, x: number) {
  const outside = place.add(
    new THREE.PlaneGeometry(9, 4.5),
    new THREE.MeshBasicMaterial({ map: picture, toneMapped: false }),
    x,
    1.9,
    -6,
    false,
  );
  return outside;
}

export function floor(place: Place, base: string, grain: string) {
  const map = wood(base, grain, 9);
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(2, 2);
  const ground = place.add(
    new THREE.PlaneGeometry(9, 9),
    material('#ffffff', 0.55, { map }),
    0,
    0,
    0,
  );
  ground.rotation.x = -Math.PI / 2;
}

/** Walls beside and behind the camera, and the ceiling. They mostly matter for the light. */
export function shell(place: Place, wall: THREE.Material) {
  const ceiling = place.add(
    new THREE.PlaneGeometry(9, 9),
    material('#f4f0e9', 1),
    0,
    3.1,
    0,
    false,
  );
  ceiling.rotation.x = Math.PI / 2;
  const left = place.add(new THREE.PlaneGeometry(9, 3.1), wall, -3.1, 1.55, 0, false);
  left.rotation.y = Math.PI / 2;
  const right = place.add(new THREE.PlaneGeometry(9, 3.1), wall, 2.75, 1.55, 2.2, false);
  right.rotation.y = -Math.PI / 2;
}

export function curtain(place: Place, color: string, x: number, width: number) {
  const folds = 9;
  const cloth = new THREE.PlaneGeometry(width, 2.75, 72, 1);
  const points = cloth.attributes.position;
  for (let i = 0; i < points.count; i += 1) {
    const across = points.getX(i) / width + 0.5;
    points.setZ(i, Math.sin(across * folds * Math.PI * 2) * 0.028);
  }
  cloth.computeVertexNormals();
  place.add(cloth, material(color, 1, { side: THREE.DoubleSide }), x, 1.62, -2.13);
}

export function plant(
  place: Place,
  [x, y, z]: [number, number, number],
  size: number,
  leaves: number,
  pot = '#ece6db',
) {
  const random = randomFrom(Math.round(size * 1000) + leaves);
  place.add(
    cylinder(size * 0.3, size * 0.22, size * 0.45),
    material(pot, 0.9),
    x,
    y + size * 0.225,
    z,
  );
  const green = material('#4d7a4b', 0.7, { side: THREE.DoubleSide });
  for (let i = 0; i < leaves; i += 1) {
    const leaf = new THREE.Shape();
    leaf.moveTo(0, 0);
    leaf.quadraticCurveTo(size * 0.17, size * 0.4, 0, size * (0.75 + random() * 0.4));
    leaf.quadraticCurveTo(-size * 0.17, size * 0.4, 0, 0);
    const mesh = place.add(new THREE.ShapeGeometry(leaf, 10), green, x, y + size * 0.42, z);
    mesh.rotation.set(0.25 + random() * 0.65, (i / leaves) * Math.PI * 2, 0, 'YXZ');
  }
}

export function cup(place: Place, x: number, z: number, color = '#f4efe6', surface = 0.763) {
  const glaze = material(color, 0.35);
  place.add(cylinder(0.038, 0.032, 0.085), glaze, x, surface + 0.043, z);
  place.add(new THREE.TorusGeometry(0.024, 0.006, 12, 24), glaze, x + 0.045, surface + 0.043, z);
}

export function notebook(place: Place, x: number, z: number, cover: string, surface = 0.763) {
  const turn = 0.2;
  place.add(box(0.23, 0.012, 0.31, 0.004), material(cover, 0.7), x, surface + 0.006, z).rotation.y =
    turn;
  place.add(
    box(0.21, 0.004, 0.29, 0.002),
    material('#fbfaf6', 0.95),
    x,
    surface + 0.014,
    z,
  ).rotation.y = turn;
  const pen = place.add(
    cylinder(0.004, 0.004, 0.14),
    material('#111111', 0.3, { metalness: 0.6 }),
    x + 0.17,
    surface + 0.005,
    z + 0.03,
  );
  pen.rotation.set(Math.PI / 2, 0, 0.5);
}

/** The light that comes in through the window, and a soft one so that the face is never dark. */
export function daylight(place: Place, from: THREE.Vector3) {
  const { light, scene } = place;
  const sun = new THREE.DirectionalLight(light.sun, light.sunPower);
  sun.position.copy(from);
  sun.target.position.set(-0.3, 0.9, -0.8);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.02;
  Object.assign(sun.shadow.camera, {
    left: -3.5,
    right: 3.5,
    top: 3,
    bottom: -3,
    near: 0.5,
    far: 12,
  });
  scene.add(sun, sun.target);
  const fill = new THREE.PointLight('#fff4e6', 1.9, 6, 1.8);
  fill.position.set(-0.5, 1.9, 1.3);
  scene.add(fill);
}

export function lampLight(place: Place, x: number, y: number, z: number) {
  const lamp = new THREE.PointLight('#ffc27d', place.light.lamp, 7, 1.7);
  lamp.position.set(x, y, z);
  place.scene.add(lamp);
}

/** Paper or cloth that glows when the lamp in it is on. */
export const shade = (light: Light) =>
  new THREE.MeshStandardMaterial({
    color: '#fff3dc',
    emissive: '#ffcf8f',
    emissiveIntensity: Math.min(1.1, light.lamp / 6),
    side: THREE.DoubleSide,
    roughness: 1,
  });
