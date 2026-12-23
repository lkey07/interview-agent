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

const roofs = (light: Light) =>
  drawn(2048, 1024, (g, w, h) => {
    const random = randomFrom(3);
    sky(g, light, w, h);
    for (const [color, base, size] of [
      [light.far, 0.6, 150],
      [light.near, 0.74, 230],
    ] as const)
      for (let x = -40; x < w;) {
        const width = size * (0.7 + random() * 0.7);
        const y = h * base - random() * 90;
        g.fillStyle = color;
        g.beginPath();
        g.moveTo(x, y);
        g.lineTo(x + width / 2, y - 60 - random() * 40);
        g.lineTo(x + width, y);
        g.lineTo(x + width, h);
        g.lineTo(x, h);
        g.fill();
        for (let wy = y + 24; wy < h; wy += 52)
          for (let wx = x + 22; wx < x + width - 40; wx += 48) {
            if (random() >= light.lit) continue;
            g.fillStyle = 'rgba(255,212,140,.85)';
            g.fillRect(wx, wy, 22, 28);
          }
        x += width + 6;
      }
  });

/** What someone left on the board: a tree, a path through a grid and a curve. */
const sketches = () =>
  drawn(1024, 640, (g, w, h) => {
    g.fillStyle = '#fbfcff';
    g.fillRect(0, 0, w, h);
    g.lineCap = g.lineJoin = 'round';
    g.lineWidth = 7;
    const line = (color: string, points: number[][]) => {
      g.strokeStyle = color;
      g.beginPath();
      points.forEach(([x, y]) => g.lineTo(x, y));
      g.stroke();
    };
    const nodes = [
      [235, 105],
      [140, 225],
      [330, 225],
      [85, 350],
      [195, 350],
      [390, 350],
    ];
    for (const [from, to] of [
      [0, 1],
      [0, 2],
      [1, 3],
      [1, 4],
      [2, 5],
    ])
      line('#3a3f6b', [nodes[from], nodes[to]]);
    nodes.forEach(([x, y], index) => {
      g.fillStyle = [0, 2, 5].includes(index) ? '#f7b733' : '#ffffff';
      g.beginPath();
      g.arc(x, y, 36, 0, 7);
      g.fill();
      g.stroke();
    });
    for (let row = 0; row < 4; row += 1)
      for (let column = 0; column < 5; column += 1) {
        const path = [0, 1, 6, 11, 12, 13, 18, 19].includes(row * 5 + column);
        g.fillStyle = path ? '#8fd0c4' : '#eef0fa';
        g.fillRect(560 + column * 78, 85 + row * 78, 68, 68);
      }
    line('#d2603a', [
      [90, 560],
      [200, 550],
      [310, 528],
      [420, 480],
      [500, 420],
    ]);
    line('#3a3f6b', [
      [80, 430],
      [80, 575],
      [520, 575],
    ]);
    line('#9aa0c4', [
      [560, 470],
      [900, 470],
    ]);
    line('#9aa0c4', [
      [560, 520],
      [820, 520],
    ]);
    line('#9aa0c4', [
      [600, 570],
      [870, 570],
    ]);
  });

/** Lines of code as coloured bars, too small to be read. */
const screen = () =>
  drawn(512, 320, (g, w, h) => {
    const random = randomFrom(9);
    g.fillStyle = '#191833';
    g.fillRect(0, 0, w, h);
    const colors = ['#f7b733', '#8fd0c4', '#f08a63', '#b9b4f0', '#e9ecff'];
    for (let y = 26; y < h - 20; y += 22) {
      let x = 26 + Math.floor(random() * 4) * 26;
      for (let i = 0; i < 2 + random() * 3; i += 1) {
        const width = 24 + random() * 74;
        g.fillStyle = colors[Math.floor(random() * colors.length)];
        g.fillRect(x, y, width, 9);
        x += width + 12;
      }
    }
  });

/** Live coding: a workshop under the roof, with a full whiteboard and a desk for two. */
export function buildStudio(place: Place) {
  const { add, light } = place;
  const wall = material('#5a5596', 0.95);
  floor(place, '#b98d64', '#5b3a22');
  shell(place, wall);
  const pale = material('#f4f1ea', 0.7);
  const black = material('#24233a', 0.45, { metalness: 0.4 });

  // Behind the interviewer: a whiteboard on the left, a window with roofs on the right.
  add(new THREE.PlaneGeometry(4.2, 3.1), wall, -1.55, 1.55, -2.3);
  add(box(1.72, 1.12, 0.03, 0.02), black, -1.2, 1.78, -2.27);
  add(
    new THREE.PlaneGeometry(1.64, 1.04),
    material('#ffffff', 0.35, { map: sketches() }),
    -1.2,
    1.78,
    -2.25,
  );
  add(box(0.7, 0.025, 0.08), black, -1.2, 1.2, -2.22);
  for (const [x, color] of [
    [-1.42, '#d2603a'],
    [-1.28, '#2f8f83'],
    [-1.13, '#3a3f6b'],
  ] as const)
    add(cylinder(0.009, 0.009, 0.1), material(color, 0.4), x, 1.222, -2.2).rotation.z = Math.PI / 2;
  view(place, roofs(light), 2.6);
  for (const x of [0.62, 1.62, 2.62]) add(box(0.06, 2.6, 0.09), pale, x, 1.72, -2.28);
  for (const y of [0.44, 1.75, 2.98]) add(box(2.1, 0.06, 0.09), pale, 1.62, y, -2.28);
  add(box(2.6, 0.42, 0.1), wall, 1.75, 0.2, -2.3);
  add(box(2.3, 0.05, 0.26), pale, 1.7, 0.44, -2.2);
  curtain(place, '#f2c14e', 0.66, 0.3);

  // On the sill and in the corner.
  plant(place, [1.15, 0.47, -2.18], 0.3, 14, '#d2603a');
  plant(place, [2.05, 0, -1.6], 0.95, 22, '#f4f1ea');
  const colors = ['#f2c14e', '#d2603a', '#8fd0c4', '#f4f1ea', '#2f8f83'];
  for (let i = 0; i < 5; i += 1)
    add(
      box(0.2 - i * 0.012, 0.032, 0.15, 0.004),
      material(colors[i], 0.8),
      1.62,
      0.483 + i * 0.033,
      -2.18,
    ).rotation.y = (i % 2 ? 1 : -1) * 0.12;
  add(cylinder(0.004, 0.004, 0.6), black, -0.15, 2.85, -1.7);
  add(cylinder(0.05, 0.2, 0.17, true), shade(light), -0.15, 2.5, -1.7, false);
  lampLight(place, -0.3, 2.1, -1.4);
  lampLight(place, 1.4, 1.3, -1.6);

  // The desk: a screen turned half to the candidate, a keyboard, a cup and sticky notes.
  const top = material('#ffffff', 0.45, { map: wood('#dcb183', '#8a5f3c', 1) });
  add(box(2.1, 0.045, 0.86, 0.015), top, 0, 0.74, 0.02);
  for (const x of [-0.95, 0.95]) add(box(0.05, 0.72, 0.7), pale, x, 0.36, 0);
  const monitor = new THREE.Group();
  monitor.position.set(0.72, 0.765, -0.2);
  monitor.rotation.y = -0.62;
  const panel = new THREE.Mesh(box(0.52, 0.33, 0.02, 0.01), black);
  panel.position.y = 0.27;
  const picture = new THREE.Mesh(
    new THREE.PlaneGeometry(0.49, 0.3),
    new THREE.MeshBasicMaterial({ map: screen() }),
  );
  picture.position.set(0, 0.27, 0.0115);
  const stand = new THREE.Mesh(cylinder(0.014, 0.014, 0.14), black);
  stand.position.y = 0.07;
  const foot = new THREE.Mesh(cylinder(0.09, 0.09, 0.01), black);
  for (const part of [panel, stand, foot]) part.castShadow = true;
  monitor.add(panel, picture, stand, foot);
  place.scene.add(monitor);
  add(box(0.3, 0.014, 0.11, 0.006), pale, 0.42, 0.772, 0.1).rotation.y = -0.2;
  cup(place, -0.5, -0.02, '#d2603a');
  for (const [x, z, color, turn] of [
    [-0.3, 0.08, '#f2c14e', 0.2],
    [-0.21, -0.02, '#8fd0c4', -0.15],
  ] as const)
    add(box(0.076, 0.006, 0.076, 0.001), material(color, 0.9), x, 0.767, z).rotation.y = turn;

  add(box(0.5, 0.6, 0.07, 0.035), material('#2f8f83', 0.9), 0, 0.97, -0.98); // Chair.
  daylight(place, new THREE.Vector3(3.2, 2.8, 2.5));
}
