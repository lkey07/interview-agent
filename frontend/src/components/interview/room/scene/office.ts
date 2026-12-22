import * as THREE from 'three';
import {
  box,
  cup,
  cylinder,
  daylight,
  drawn,
  floor,
  lampLight,
  material,
  notebook,
  plant,
  randomFrom,
  shade,
  shell,
  sky,
  view,
  wood,
  type Light,
  type Place,
} from './props';

const city = (light: Light) =>
  drawn(2048, 1024, (g, w, h) => {
    const random = randomFrom(7);
    sky(g, light, w, h);
    for (const [color, base, low, high, size] of [
      [light.far, 0.62, 60, 260, 70],
      [light.near, 0.8, 90, 420, 110],
    ] as const) {
      for (let x = -20; x < w;) {
        const width = size * (0.6 + random());
        const y = h * base - low - random() * (high - low);
        g.fillStyle = color;
        g.fillRect(x, y, width, h);
        for (let wy = y + 12; wy < h; wy += 18)
          for (let wx = x + 8; wx < x + width - 10; wx += 14) {
            if (random() >= light.lit) continue;
            g.fillStyle = `rgba(255,${200 + random() * 40},${130 + random() * 60},${0.35 + random() * 0.6})`;
            g.fillRect(wx, wy, 7, 9);
          }
        x += width + random() * 24;
      }
    }
  });

/** A technical interview: a desk by the window of an office, high above the city. */
export function buildOffice(place: Place) {
  const { add, light, scene } = place;
  const wall = material('#e7e0d5', 0.95);
  floor(place, '#a77b52', '#4a2f1b');
  shell(place, wall);

  // Behind the interviewer: slats on the left, a tall window on the right.
  add(new THREE.PlaneGeometry(5, 3.1), material('#33505a', 0.9), -2.1, 1.55, -2.3);
  const slats = new THREE.InstancedMesh(
    box(0.05, 3.1, 0.035, 0.008),
    material('#2c4650', 0.75),
    35,
  );
  for (let i = 0; i < slats.count; i += 1)
    slats.setMatrixAt(i, new THREE.Matrix4().makeTranslation(-4.15 + i * 0.13, 1.55, -2.28));
  slats.castShadow = slats.receiveShadow = true;
  scene.add(slats);
  view(place, city(light), 2.4);
  const frame = material('#22292c', 0.4, { metalness: 0.5 });
  for (const x of [0.42, 1.5, 2.58]) add(box(0.055, 3.1, 0.09), frame, x, 1.55, -2.28);
  for (const y of [0.42, 2.9]) add(box(2.7, 0.06, 0.09), frame, 1.7, y, -2.28);
  add(box(2.8, 0.42, 0.1), wall, 1.75, 0.2, -2.3);
  add(box(2.8, 0.06, 0.26), material('#f4f0e9', 0.7), 1.75, 0.43, -2.2);

  const oak = material('#b88a5b', 0.6, { map: wood('#c79a69', '#6b4526', 1) });
  const covers = ['#c8553d', '#e0c48c', '#2f6f73', '#f1ece2', '#5b6c8f', '#8aa17c', '#d98e4a'].map(
    (color) => material(color),
  );
  const random = randomFrom(21);
  const middle = -1.5;
  const half = 0.6;
  for (const y of [1.3, 1.73, 2.16]) {
    add(box(half * 2, 0.035, 0.26), oak, middle, y, -2.14);
    for (let x = middle - half + 0.06; x < middle + half - 0.32;) {
      const thick = 0.018 + random() * 0.03;
      const high = 0.19 + random() * 0.09;
      const cover = covers[Math.floor(random() * covers.length)];
      if (random() > 0.16)
        add(box(thick, high, 0.17, 0.003), cover, x, y + 0.018 + high / 2, -2.13);
      x += thick + 0.003;
    }
  }
  plant(place, [-1.06, 1.75, -2.1], 0.19, 12);
  plant(place, [1.95, 0, -1.6], 0.95, 22);
  plant(place, [0.85, 0.46, -2.18], 0.3, 14);

  add(cylinder(0.012, 0.012, 1.5), frame, -2.35, 0.78, -1.75);
  add(cylinder(0.15, 0.16, 0.025), frame, -2.35, 0.012, -1.75);
  add(cylinder(0.13, 0.2, 0.28, true), shade(light), -2.35, 1.6, -1.75, false);
  lampLight(place, -2.2, 1.6, -1.5);

  // The desk, with the things of the interviewer on it.
  const dark = material('#2a3236', 0.6, { metalness: 0.2 });
  const top = material('#ffffff', 0.42, { map: wood('#8d6039', '#3b2312', 1) });
  add(box(2.1, 0.045, 0.86, 0.015), top, 0, 0.74, 0.02);
  add(box(1.9, 0.6, 0.03), dark, 0, 0.42, -0.28);
  for (const x of [-0.95, 0.95]) add(box(0.05, 0.72, 0.7), dark, x, 0.36, 0);
  notebook(place, -0.3, -0.08, '#20343c');
  cup(place, -0.62, 0.02);
  const silver = material('#b9bec2', 0.35, { metalness: 0.75 });
  const base = add(box(0.31, 0.012, 0.21, 0.005), silver, 0.78, 0.77, -0.17);
  base.rotation.y = -0.45;
  const lid = new THREE.Mesh(box(0.31, 0.2, 0.008, 0.004), silver);
  lid.position.set(0, 0.1, 0.13);
  lid.rotation.x = 0.3;
  lid.castShadow = true;
  base.add(lid);

  add(box(0.5, 0.62, 0.07, 0.03), material('#2b2f33', 0.85), 0, 0.98, -0.98); // Chair.
  daylight(place, new THREE.Vector3(3.4, 2.7, 2.4));
}
