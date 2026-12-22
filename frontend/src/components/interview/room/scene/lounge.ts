import * as THREE from 'three';
import {
  box,
  cup,
  curtain,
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

const garden = (light: Light) =>
  drawn(2048, 1024, (g, w, h) => {
    const random = randomFrom(5);
    const dim = 1 - light.lit;
    sky(g, light, w, h);
    for (let x = -20; x < w;) {
      const width = 90 + random() * 120;
      const y = h * 0.56 - random() * 130;
      g.fillStyle = light.far;
      g.fillRect(x, y, width, h);
      for (let wy = y + 14; wy < h * 0.7; wy += 26)
        for (let wx = x + 10; wx < x + width - 12; wx += 22) {
          if (random() >= light.lit) continue;
          g.fillStyle = 'rgba(255,214,150,.7)';
          g.fillRect(wx, wy, 10, 13);
        }
      x += width + 10 + random() * 60;
    }
    // Tree tops, darker and larger the nearer they are.
    for (const [base, size, color] of [
      [0.66, 60, [122, 156, 112]],
      [0.76, 85, [92, 130, 88]],
      [0.9, 110, [66, 102, 68]],
    ] as const)
      for (let i = 0; i < 90; i += 1) {
        const glow = (0.3 + 0.7 * dim) * (0.85 + random() * 0.3);
        g.fillStyle = `rgb(${color.map((part) => Math.round(part * glow)).join(',')})`;
        g.beginPath();
        g.arc(random() * w, h * base + random() * 70, size * (0.6 + random() * 0.7), 0, 7);
        g.fill();
      }
  });

const print = (paper: string, shapes: [string, number, number, number][]) =>
  drawn(256, 340, (g, w, h) => {
    g.fillStyle = paper;
    g.fillRect(0, 0, w, h);
    for (const [color, x, y, radius] of shapes) {
      g.fillStyle = color;
      g.beginPath();
      g.arc(x * w, y * h, radius * w, 0, 7);
      g.fill();
    }
  });

/** An interview about the person: a round table in a warm corner with a view of trees. */
export function buildLounge(place: Place) {
  const { add, light } = place;
  const wall = material('#ead6c0', 0.95);
  floor(place, '#c39a6b', '#6b4526');
  shell(place, wall);
  const rug = add(new THREE.CircleGeometry(1.7, 64), material('#d9c7ac', 1), 0, 0.006, -0.5);
  rug.rotation.x = -Math.PI / 2;

  // Behind the interviewer: a window on the left and a painted arch.
  add(new THREE.PlaneGeometry(3.7, 3.1), wall, 1.15, 1.55, -2.3);
  const arch = new THREE.Shape();
  arch.moveTo(-0.72, 0);
  arch.lineTo(-0.72, 1.62);
  arch.absarc(0, 1.62, 0.72, Math.PI, 0, true);
  arch.lineTo(0.72, 0);
  add(new THREE.ShapeGeometry(arch, 48), material('#c67f5f', 0.95), 0.22, 0, -2.295);
  view(place, garden(light), -2.4);
  const frame = material('#8a5f3c', 0.6);
  for (const x of [-2.75, -1.75, -0.72]) add(box(0.05, 2.6, 0.08), frame, x, 1.72, -2.28);
  for (const y of [0.44, 2.98]) add(box(2.1, 0.06, 0.08), frame, -1.74, y, -2.28);
  add(box(2.4, 0.42, 0.1), wall, -1.9, 0.2, -2.3);
  add(box(2.3, 0.05, 0.24), frame, -1.75, 0.44, -2.2);
  curtain(place, '#f3e7d6', -0.78, 0.34);
  curtain(place, '#f3e7d6', -2.72, 0.34);

  // A sideboard with a lamp and two prints above it.
  const oak = material('#ffffff', 0.6, { map: wood('#b98654', '#6b4526', 1) });
  add(box(1.5, 0.62, 0.4, 0.02), oak, 1.95, 0.41, -2.05);
  for (const x of [1.58, 2.32])
    add(box(0.7, 0.5, 0.012, 0.004), material('#c89766', 0.7), x, 0.42, -1.845);
  const thin = material('#3b2a20', 0.6);
  for (const [x, y, picture] of [
    [
      1.5,
      1.72,
      print('#f6ecdc', [
        ['#d98a5b', 0.5, 0.42, 0.3],
        ['#33505a', 0.62, 0.72, 0.18],
      ]),
    ],
    [
      2.05,
      1.72,
      print('#efe3cf', [
        ['#7f9a78', 0.4, 0.6, 0.28],
        ['#e3b04b', 0.66, 0.3, 0.13],
      ]),
    ],
  ] as const) {
    add(box(0.44, 0.58, 0.025, 0.004), thin, x, y, -2.28);
    add(
      new THREE.PlaneGeometry(0.4, 0.54),
      material('#ffffff', 0.9, { map: picture }),
      x,
      y,
      -2.26,
    );
  }
  add(cylinder(0.05, 0.075, 0.17), material('#6f8f86', 0.5), 1.5, 0.805, -2.05);
  add(cylinder(0.1, 0.155, 0.2, true), shade(light), 1.5, 0.99, -2.05, false);
  lampLight(place, 1.4, 1.15, -1.7);
  plant(place, [2.2, 0.72, -2.02], 0.3, 14, '#c9b79d');
  plant(place, [-2.15, 0, -1.55], 0.95, 20, '#c98d6b');
  const cord = material('#4a3a2e', 0.8);
  add(cylinder(0.004, 0.004, 0.75), cord, 1.0, 2.75, -1.5);
  add(new THREE.SphereGeometry(0.2, 40, 28), shade(light), 1.0, 2.2, -1.5, false).scale.y = 0.8;

  // An armchair, and the round table between the two.
  const cushion = material('#d9a24b', 0.95);
  const back = add(box(0.72, 0.8, 0.17, 0.08), cushion, 0, 0.82, -1.0);
  back.rotation.x = -0.06;
  for (const side of [-1, 1]) {
    const wing = add(box(0.13, 0.5, 0.52, 0.06), cushion, side * 0.38, 0.55, -0.8);
    wing.rotation.y = side * -0.12;
  }
  const top = material('#ffffff', 0.4, { map: wood('#d3a877', '#8a5f3c', 1) });
  add(new THREE.CylinderGeometry(0.72, 0.7, 0.036, 96), top, 0, 0.745, 0.08);
  add(cylinder(0.05, 0.05, 0.7), material('#6b4a32', 0.6), 0, 0.37, 0.08);
  add(cylinder(0.3, 0.32, 0.03), material('#6b4a32', 0.6), 0, 0.015, 0.08);
  notebook(place, -0.27, -0.08, '#a8553c');
  cup(place, 0.42, -0.02, '#7f9a8f');
  cup(place, -0.42, 0.24, '#f0e6d6');
  daylight(place, new THREE.Vector3(-3, 2.8, 2.6));
}
