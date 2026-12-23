import * as THREE from 'three';
import { drawn } from './props';

export type Mood = 'speaking' | 'listening' | 'thinking';

interface Look {
  skin: string;
  hair: string;
  style: 'bob' | 'short' | 'bun';
  jacket: string;
  shirt: string;
  lips: string;
  iris: string;
  glasses: boolean;
}

export const LOOKS: Record<'linh' | 'minh' | 'an', Look> = {
  linh: {
    skin: '#ecba97',
    hair: '#2b1d18',
    style: 'bob',
    jacket: '#2f4858',
    shirt: '#fbf7f0',
    lips: '#c4625a',
    iris: '#4a2f20',
    glasses: false,
  },
  minh: {
    skin: '#e8b48f',
    hair: '#1d1a1a',
    style: 'short',
    jacket: '#4b5a46',
    shirt: '#eef2f5',
    lips: '#b9705f',
    iris: '#33231a',
    glasses: true,
  },
  an: {
    skin: '#d99f78',
    hair: '#3a2219',
    style: 'bun',
    jacket: '#dd9f2c',
    shirt: '#fbf7f0',
    lips: '#b0574f',
    iris: '#3b2417',
    glasses: false,
  },
};

/** Radius of the head, in metres. */
const R = 0.128;
const FACE_SCALE = { width: 0.95, height: 1.1, depth: 0.95 };

const smooth = (from: number, to: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - from) / (to - from)));
  return t * t * (3 - 2 * t);
};

function sculpt(geometry: THREE.BufferGeometry, change: (point: THREE.Vector3) => void) {
  const points = geometry.attributes.position;
  const point = new THREE.Vector3();
  for (let i = 0; i < points.count; i += 1) {
    point.fromBufferAttribute(points, i);
    change(point);
    points.setXYZ(i, point.x, point.y, point.z);
  }
  geometry.computeVertexNormals();
  return geometry;
}

const cloth = (color: string, more: THREE.MeshPhysicalMaterialParameters = {}) =>
  new THREE.MeshPhysicalMaterial({
    color,
    roughness: 0.85,
    sheen: 0.4,
    sheenColor: new THREE.Color('#ffffff'),
    sheenRoughness: 0.8,
    ...more,
  });

const darker = (color: string, factor: number) =>
  new THREE.Color(color).multiplyScalar(factor).getStyle();

/** Round above, a soft jaw below. */
function shapeOfHead(point: THREE.Vector3) {
  const jaw = smooth(0.15, -1, point.y);
  point.x *= FACE_SCALE.width - 0.15 * jaw;
  point.z *= FACE_SCALE.depth - 0.06 * jaw;
  point.y *= FACE_SCALE.height;
  if (point.z > 0) point.z *= 0.97;
}

/** How far the front of the face is from the middle of the head, at this height and side. */
function depthOfFace(x: number, y: number) {
  const height = y / (FACE_SCALE.height * R);
  const jaw = smooth(0.15, -1, height);
  const width = FACE_SCALE.width - 0.15 * jaw;
  const rest = 1 - height * height - (x / (width * R)) ** 2;
  return Math.sqrt(Math.max(0, rest)) * R * (FACE_SCALE.depth - 0.06 * jaw) * 0.97;
}

/** The front of the jacket is drawn, so that the collar has clean edges. */
const jacketFront = (look: Look) =>
  drawn(1024, 1024, (g) => {
    g.fillStyle = look.jacket;
    g.fillRect(0, 0, 1024, 1024);
    g.fillStyle = look.shirt;
    g.beginPath();
    g.moveTo(400, 0);
    g.lineTo(624, 0);
    g.lineTo(520, 640);
    g.lineTo(504, 640);
    g.fill();
    g.strokeStyle = '#0000001c';
    g.lineWidth = 4;
    g.beginPath();
    g.moveTo(512, 100);
    g.lineTo(512, 640);
    g.stroke();
    for (const side of [-1, 1]) {
      const lapel = [
        [100, 0],
        [190, 0],
        [215, 250],
        [160, 270],
        [185, 320],
        [2, 660],
      ];
      g.fillStyle = darker(look.jacket, 0.78);
      g.beginPath();
      lapel.forEach(([x, y]) => g.lineTo(512 + side * x, y));
      g.fill();
      g.strokeStyle = '#00000030';
      g.lineWidth = 3;
      g.stroke();
    }
    g.strokeStyle = '#00000040';
    g.lineWidth = 4;
    g.beginPath();
    g.moveTo(512, 660);
    g.lineTo(520, 1024);
    g.stroke();
    g.fillStyle = '#00000088';
    g.beginPath();
    g.arc(538, 720, 13, 0, 7);
    g.fill();
  });

const iris = (look: Look) =>
  drawn(512, 512, (g) => {
    g.fillStyle = '#fffdfa';
    g.fillRect(0, 0, 512, 512);
    const circle = (color: string, radius: number, x = 256, y = 256) => {
      g.fillStyle = color;
      g.beginPath();
      g.arc(x, y, radius, 0, 7);
      g.fill();
    };
    circle('#1b110c', 136);
    circle(look.iris, 124);
    circle(darker(look.iris, 2.1), 80, 256, 294);
    circle('#0c0706', 68);
    circle('#ffffff', 29, 214, 210);
    circle('#ffffffaa', 13, 304, 306);
  });

const blush = () =>
  drawn(128, 128, (g) => {
    const soft = g.createRadialGradient(64, 64, 4, 64, 64, 62);
    soft.addColorStop(0, 'rgba(240,110,90,.24)');
    soft.addColorStop(1, 'rgba(240,110,90,0)');
    g.fillStyle = soft;
    g.fillRect(0, 0, 128, 128);
  });

const VISEMES = 'aa E I O U PP SS TH DD FF kk nn RR CH'.split(' ');
type Shapes = Record<string, number>;

/** How open and how wide the mouth is while these sounds are spoken. */
function mouthFor(shapes: Shapes): [open: number, wide: number] {
  const v = (name: string) => shapes[name] ?? 0;
  const open =
    v('aa') +
    0.72 * v('E') +
    0.68 * v('O') +
    0.42 * v('I') +
    0.36 * v('U') +
    0.3 * (v('CH') + v('DD') + v('kk') + v('nn') + v('RR')) +
    0.2 * (v('SS') + v('TH') + v('FF'));
  const wide = 1 + 0.16 * v('E') + 0.2 * v('I') + 0.12 * v('SS') - 0.42 * v('U') - 0.32 * v('O');
  return [Math.min(1, open), wide];
}

/** An interviewer made of simple shapes, sitting with the hands on the table. */
export class Person {
  readonly root = new THREE.Group();
  mood: Mood = 'listening';
  /** Loudness of a voice whose sounds are not known; the mouth then only opens and closes. */
  loudness = 0;

  private head = new THREE.Group();
  private torso: THREE.Mesh;
  private hands: THREE.Group[] = [];
  private eyes: THREE.Group[] = [];
  private lids: THREE.Mesh[] = [];
  private brows: THREE.Mesh[] = [];
  private mouth: THREE.CanvasTexture;
  private shapes: Shapes = {};
  private open = 0;
  private wide = 1;
  private drawnMouth = '';
  private time = 0;
  private blinkIn = 2;
  private lookIn = 0;
  private gaze = { x: 0, y: 0 };
  private talk = 0;
  private nodding = 0;
  private writing = 0;
  private bent = 0;

  constructor(private look: Look) {
    this.torso = this.buildBody();
    this.head.position.set(0, 1.3, 0.014);
    this.root.add(this.head);
    this.buildFace();
    this.buildHair();
    this.mouth = drawn(512, 384, () => {});
    this.patch(0.104, 0.078, this.mouth, 0, -0.076);
    this.drawMouth(0, 1, 1);
  }

  private add<M extends THREE.Object3D = THREE.Mesh>(
    parent: THREE.Object3D,
    geometry: THREE.BufferGeometry,
    material: THREE.Material,
    x = 0,
    y = 0,
    z = 0,
  ) {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x, y, z);
    mesh.castShadow = mesh.receiveShadow = true;
    parent.add(mesh);
    return mesh as unknown as M & THREE.Mesh;
  }

  private skin = new THREE.MeshPhysicalMaterial({
    roughness: 0.58,
    sheen: 0.5,
    sheenRoughness: 0.5,
    sheenColor: new THREE.Color('#ff9c80'),
  });

  private buildBody() {
    const { look, root } = this;
    this.skin.color.set(look.skin);
    const shape = sculpt(new THREE.SphereGeometry(1, 96, 72), (point) => {
      const { y } = point;
      const width =
        y > 0
          ? Math.max(0, 1 - y ** 3.2) ** 0.62 * (1 - 0.16 * smooth(0.35, 0.95, y))
          : 1 - 0.14 * smooth(0, -1, y);
      const radius = Math.hypot(point.x, point.z) || 1;
      point.x = (point.x / radius) * width * 0.215;
      point.z = (point.z / radius) * width * 0.125;
      point.y = y * 0.3;
    });
    const { uv, position } = shape.attributes;
    for (let i = 0; i < uv.count; i += 1)
      uv.setXY(
        i,
        position.getZ(i) > -0.02 ? position.getX(i) / 0.46 + 0.5 : 0.05,
        (position.getY(i) + 0.32) / 0.62,
      );
    const torso = this.add(root, shape, cloth('#ffffff', { map: jacketFront(look) }), 0, 0.84, 0);
    this.add(root, new THREE.CylinderGeometry(0.046, 0.056, 0.15, 40), this.skin, 0, 1.145, 0);
    const collar = cloth(look.shirt);
    for (const side of [-1, 1]) {
      const flap = this.add(
        root,
        new THREE.BoxGeometry(0.05, 0.035, 0.006),
        collar,
        side * 0.036,
        1.118,
        0.062,
      );
      flap.rotation.set(-0.5, side * 0.55, side * -0.62);
    }

    const sleeve = cloth(look.jacket);
    for (const side of [-1, 1]) {
      // From inside the shoulder over the elbow to the table.
      const line = new THREE.CatmullRomCurve3(
        [
          [0.09, 1.052, 0],
          [0.155, 1.012, 0],
          [0.2, 0.93, 0.02],
          [0.212, 0.858, 0.11],
          [0.16, 0.846, 0.25],
          [0.085, 0.844, 0.335],
        ].map(([x, y, z]) => new THREE.Vector3(side * x, y, z)),
      );
      const steps = 64;
      const around = 28;
      const tube = new THREE.TubeGeometry(line, steps, 1, around);
      const points = tube.attributes.position;
      const center = new THREE.Vector3();
      const point = new THREE.Vector3();
      for (let i = 0; i <= steps; i += 1) {
        const along = i / steps;
        line.getPointAt(along, center);
        const radius = 0.036 + 0.014 * smooth(0, 0.2, along) - 0.02 * smooth(0.25, 1, along);
        for (let j = 0; j <= around; j += 1) {
          const index = i * (around + 1) + j;
          point.fromBufferAttribute(points, index).sub(center).multiplyScalar(radius).add(center);
          points.setXYZ(index, point.x, point.y, point.z);
        }
      }
      tube.computeVertexNormals();
      this.add(root, tube, sleeve);
      const cuff = this.add(
        root,
        new THREE.CylinderGeometry(0.0285, 0.0285, 0.04, 28),
        collar,
        side * 0.086,
        0.843,
        0.333,
      );
      cuff.rotation.set(Math.PI / 2, 0, side * 0.72);
      this.hands.push(this.buildHand(side));
    }
    return torso;
  }

  private buildHand(side: number) {
    const hand = new THREE.Group();
    hand.position.set(side * 0.052, 0.842, 0.37);
    hand.rotation.set(0.1, side * -0.85, side * 0.15);
    this.root.add(hand);
    this.add(hand, new THREE.SphereGeometry(0.034, 32, 24), this.skin).scale.set(0.95, 0.62, 1.2);
    for (let i = 0; i < 4; i += 1) {
      const from = i - 1.5;
      const finger = this.add(
        hand,
        new THREE.CapsuleGeometry(0.0095, 0.04, 8, 16),
        this.skin,
        from * 0.0165,
        0.002 - Math.abs(from) * 0.002,
        0.05,
      );
      finger.rotation.x = Math.PI / 2 + 0.35;
    }
    const thumb = this.add(
      hand,
      new THREE.CapsuleGeometry(0.0105, 0.03, 8, 16),
      this.skin,
      side * -0.03,
      0.01,
      0.022,
    );
    thumb.rotation.set(Math.PI / 2, 0, side * -0.7);
    return hand;
  }

  /** A picture that lies on the front of the face. */
  private patch(width: number, height: number, map: THREE.Texture, x: number, y: number) {
    const plane = new THREE.PlaneGeometry(width, height, 24, 24);
    sculpt(plane, (point) => {
      point.x += x;
      point.y += y;
      point.z = depthOfFace(point.x, point.y) + 0.0012;
    });
    const mesh = new THREE.Mesh(
      plane,
      new THREE.MeshStandardMaterial({ map, transparent: true, roughness: 0.6, depthWrite: false }),
    );
    this.head.add(mesh);
  }

  private buildFace() {
    const { look, head, skin } = this;
    const hair = this.hairMaterial;
    const skull = sculpt(new THREE.SphereGeometry(1, 96, 72), (point) => {
      shapeOfHead(point);
      point.multiplyScalar(R);
    });
    this.add(head, skull, skin);
    for (const side of [-1, 1])
      this.add(
        head,
        new THREE.SphereGeometry(0.026, 32, 24),
        skin,
        side * R * 0.92,
        -0.012,
        -0.004,
      ).scale.set(0.45, 1, 0.75);
    // A nose that is flat between the eyes and grows towards its tip.
    const nose = sculpt(new THREE.SphereGeometry(1, 40, 32), (point) => {
      const up = smooth(-0.35, 1, point.y);
      point.x *= 0.0145 * (1 - 0.55 * up);
      point.z *= 0.0155 * (1 - 0.72 * up);
      point.y *= point.y > 0 ? 0.034 : 0.0115;
    });
    this.add(head, nose, skin, 0, -0.034, depthOfFace(0, -0.034) - 0.0015).rotation.x = -0.1;
    const cheeks = blush();
    for (const side of [-1, 1]) this.patch(0.06, 0.045, cheeks, side * 0.062, -0.04);

    const iridescent = new THREE.MeshPhysicalMaterial({
      map: iris(look),
      roughness: 0.12,
      clearcoat: 1,
    });
    const lash = new THREE.MeshStandardMaterial({ color: '#1c1210', roughness: 0.6 });
    for (const side of [-1, 1]) {
      const socket = new THREE.Group();
      socket.position.set(side * 0.045, 0.008, R * 0.795);
      socket.scale.set(1, 1.12, 0.62);
      head.add(socket);
      const eye = new THREE.Group();
      socket.add(eye);
      const ball = new THREE.SphereGeometry(0.0232, 48, 36);
      const { position, uv } = ball.attributes;
      for (let i = 0; i < uv.count; i += 1)
        if (position.getZ(i) > 0)
          uv.setXY(i, position.getX(i) / 0.0464 + 0.5, position.getY(i) / 0.0464 + 0.5);
        else uv.setXY(i, 0.02, 0.02);
      this.add(eye, ball, iridescent);
      this.eyes.push(eye);
      const half = (top: boolean, radius: number) =>
        new THREE.SphereGeometry(
          radius,
          40,
          24,
          0,
          Math.PI * 2,
          top ? 0 : Math.PI / 2,
          Math.PI / 2,
        );
      const lid = this.add(socket, half(true, 0.0246), skin);
      const edge = new THREE.Mesh(new THREE.TorusGeometry(0.0247, 0.0014, 8, 40, Math.PI), lash);
      edge.rotation.x = Math.PI / 2;
      lid.add(edge);
      this.lids.push(lid);
      this.add(socket, half(false, 0.0241), skin).rotation.x = 0.95;
      const line = new THREE.QuadraticBezierCurve3(
        new THREE.Vector3(-0.022, 0, 0),
        new THREE.Vector3(0, 0.009, 0.004),
        new THREE.Vector3(0.022, -0.001, -0.004),
      );
      const brow = this.add(
        head,
        new THREE.TubeGeometry(line, 20, look.style === 'short' ? 0.0035 : 0.0026, 10),
        hair,
        side * 0.047,
        0.054,
        R * 0.855,
      );
      brow.scale.x = side;
      brow.rotation.y = side * 0.36;
      this.brows.push(brow);
    }
    if (look.glasses) this.buildGlasses();
  }

  private buildGlasses() {
    const { head } = this;
    const rim = new THREE.MeshStandardMaterial({
      color: '#26282b',
      roughness: 0.3,
      metalness: 0.5,
    });
    for (const side of [-1, 1]) {
      const glass = this.add(
        head,
        new THREE.TorusGeometry(0.034, 0.0024, 12, 48),
        rim,
        side * 0.045,
        0.006,
        R * 0.985,
      );
      glass.rotation.y = side * 0.2;
      glass.castShadow = false;
      const arm = this.add(
        head,
        new THREE.CylinderGeometry(0.0018, 0.0018, 0.115, 8),
        rim,
        side * 0.1,
        0.01,
        R * 0.5,
      );
      arm.rotation.set(Math.PI / 2, 0, side * 0.27);
    }
    const bridge = this.add(
      head,
      new THREE.CylinderGeometry(0.0022, 0.0022, 0.024, 8),
      rim,
      0,
      0.01,
      R * 1.03,
    );
    bridge.rotation.z = Math.PI / 2;
  }

  private hairMaterial = new THREE.MeshPhysicalMaterial({
    roughness: 0.5,
    sheen: 1,
    sheenRoughness: 0.35,
    sheenColor: new THREE.Color('#8a6a58'),
  });

  /** A shell around the head that dips inside where the face is. */
  private buildHair() {
    const bob = this.look.style === 'bob';
    this.hairMaterial.color.set(this.look.hair);
    const shell = sculpt(new THREE.SphereGeometry(1, 320, 240), (point) => {
      const { x, y, z } = point;
      const side = Math.abs(x);
      const around = side / (Math.hypot(x, z) || 1);
      // The height of the hairline above the face.
      const line = bob
        ? 0.5 +
          0.32 * smooth(-0.55, 0.35, x) * smooth(0.95, 0.2, x) -
          1.7 * smooth(0.6, 0.88, around)
        : 0.6 - 0.2 * Math.abs(x + 0.15) - 0.25 * smooth(0.6, 0.9, side);
      const front = smooth(bob ? -0.05 : -0.12, bob ? 0.22 : 0.1, z);
      const face = front * smooth(line + 0.05, line - 0.05, y);
      const neck = bob ? 0 : smooth(-0.1, -0.5, y);
      shapeOfHead(point);
      const strands =
        (0.0035 * Math.sin(x * 46 + y * 6) + 0.0025 * Math.sin(x * 23 - y * 9 + z * 5)) *
        (1 - face) *
        (1 - smooth(0, 0.4, z) * smooth(0.5, 0.1, y)) *
        smooth(-0.3, 0.3, y);
      const size =
        (bob ? 1.13 : 1.09 + 0.05 * smooth(0.3, 1, y)) + strands - 0.3 * Math.max(face, neck);
      point.multiplyScalar(R * size);
      if (bob) {
        const fall = smooth(0.25, -0.7, y) * (1 - smooth(0, 0.6, face));
        point.x *= 1 + 0.26 * fall;
        point.z = point.z * (1 + 0.1 * fall) - 0.012 * fall;
        point.y -= 0.028 * fall;
      }
    });
    this.add(this.head, shell, this.hairMaterial);
    if (this.look.style !== 'bun') return;
    const bun = sculpt(new THREE.SphereGeometry(0.062, 64, 48), (point) => {
      point.multiplyScalar(1 + 0.03 * Math.sin(point.x * 160 + point.y * 70));
    });
    this.add(this.head, bun, this.hairMaterial, 0.012, 0.168, -0.035).scale.y = 0.86;
    const band = new THREE.TorusGeometry(0.036, 0.009, 12, 40);
    this.add(this.head, band, cloth('#2f8f83'), 0.01, 0.13, -0.03).rotation.x = Math.PI / 2;
  }

  private drawMouth(open: number, wide: number, smile: number) {
    const key = `${open.toFixed(2)} ${wide.toFixed(2)} ${smile}`;
    if (key === this.drawnMouth) return;
    this.drawnMouth = key;
    const g = (this.mouth.image as HTMLCanvasElement).getContext('2d')!;
    g.clearRect(0, 0, 512, 384);
    const half = 96 * wide;
    const height = 120 * open;
    const corner = 24 * smile;
    const y = 150;
    const lips = () => {
      g.beginPath();
      g.moveTo(256 - half, y - corner);
      g.quadraticCurveTo(256, y + 10 - height * 0.12, 256 + half, y - corner);
      const low = y + height * 1.15 + 16;
      g.bezierCurveTo(256 + half * 0.72, low, 256 - half * 0.72, low, 256 - half, y - corner);
    };
    g.strokeStyle = this.look.lips;
    if (open > 0.07) {
      lips();
      g.fillStyle = '#54191c';
      g.fill();
      g.save();
      lips();
      g.clip();
      g.fillStyle = '#fffaf3';
      g.fillRect(256 - half * 0.8, y - 34, half * 1.6, 34 + Math.min(26, height * 0.4));
      g.fillStyle = '#d4686a';
      g.beginPath();
      g.ellipse(256, y + height * 1.02 + 22, half * 0.62, height * 0.42 + 6, 0, 0, 7);
      g.fill();
      g.restore();
      lips();
      g.lineWidth = 11;
      g.lineJoin = 'round';
    } else {
      g.beginPath();
      g.moveTo(256 - half, y - corner);
      g.quadraticCurveTo(256, y + 20 + corner * 0.5, 256 + half, y - corner);
      g.lineWidth = 13;
      g.lineCap = 'round';
    }
    g.stroke();
    this.mouth.needsUpdate = true;
  }

  /** One sound of the voice, by the names that HeadAudio gives them ("viseme_aa"). */
  sound(name: string, amount: number) {
    this.shapes[name.replace('viseme_', '')] = amount;
  }

  nod() {
    this.nodding = 1;
  }

  /** Looks down and writes something. */
  write(seconds = 2.6) {
    this.writing = seconds;
  }

  update(seconds: number) {
    this.time += seconds;
    const { time, mood } = this;
    const follow = (speed: number) => Math.min(1, seconds * speed);

    let [open, wide] = [0, 1];
    if (mood === 'speaking') {
      if (VISEMES.some((name) => (this.shapes[name] ?? 0) > 0.02))
        [open, wide] = mouthFor(this.shapes);
      else open = this.loudness * 0.7;
    }
    this.open += (open - this.open) * follow(22);
    this.wide += (wide - this.wide) * follow(16);
    this.talk += (open - this.talk) * follow(4);
    this.drawMouth(this.open, this.wide, mood === 'listening' ? 1 : 0.62);

    this.writing = Math.max(0, this.writing - seconds);
    const writing = this.writing > 0;
    this.bent += ((writing ? 1 : 0) - this.bent) * follow(5);

    this.blinkIn -= seconds;
    const shut =
      this.blinkIn < 0.16 && this.blinkIn > 0 ? Math.sin((this.blinkIn / 0.16) * Math.PI) : 0;
    if (this.blinkIn < 0) this.blinkIn = 2 + Math.random() * 3.5;
    this.lookIn -= seconds;
    if (this.lookIn < 0) {
      // People look away while they think, and now and then while they talk.
      const away = mood === 'thinking' ? 1 : mood === 'speaking' && Math.random() < 0.22 ? 0.5 : 0;
      this.gaze.x = away * (Math.random() < 0.5 ? -0.42 : 0.42);
      this.gaze.y = away * -0.22 + (Math.random() - 0.5) * 0.04;
      this.lookIn = away ? 0.9 : 1.6 + Math.random() * 2;
    }
    const lookX = this.gaze.x * (1 - this.bent) - 0.25 * this.bent;
    const lookY = this.gaze.y * (1 - this.bent) + 0.42 * this.bent;
    for (const eye of this.eyes) {
      eye.rotation.y += (lookX - eye.rotation.y) * follow(18);
      eye.rotation.x += (lookY - eye.rotation.x) * follow(18);
    }
    for (const lid of this.lids) lid.rotation.x = -0.6 + shut * 1.45 + lookY * 0.75;
    this.brows.forEach((brow, index) => {
      brow.position.y = 0.054 + this.talk * 0.007 + (mood === 'listening' ? 0.003 : 0);
      brow.rotation.z = (index ? -1 : 1) * (mood === 'thinking' ? 0.14 : -0.03);
    });

    this.nodding = Math.max(0, this.nodding - seconds * 1.1);
    const nod = Math.sin(this.nodding * Math.PI * 3) * 0.085 * this.nodding;
    const tilt = mood === 'listening' ? 0.055 : 0;
    this.head.rotation.set(
      0.02 +
        Math.sin(time * 0.7) * 0.012 +
        this.talk * 0.05 * Math.sin(time * 5.1) +
        nod +
        this.bent * 0.26,
      Math.sin(time * 0.43) * 0.045 + this.gaze.x * 0.25 * (1 - this.bent) - this.bent * 0.12,
      this.head.rotation.z +
        (Math.sin(time * 0.31) * 0.02 + tilt - this.head.rotation.z) * follow(3),
    );
    const breath = Math.sin(time * 1.4);
    this.torso.scale.set(1, 1 + breath * 0.006, 1 + breath * 0.014);
    this.hands.forEach((hand, index) => {
      const gesture = this.talk * 0.28 * Math.max(0, Math.sin(time * 2.6 + index * 1.3));
      hand.rotation.x = 0.1 - gesture;
      hand.position.x =
        (index ? 1 : -1) * 0.052 + (index ? 0 : this.bent * Math.sin(time * 9) * 0.008);
    });
  }
}
