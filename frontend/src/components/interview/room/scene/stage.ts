import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { buildLounge } from './lounge';
import { buildOffice } from './office';
import { LOOKS, Person } from './person';
import { LIGHT, type Place, type TimeOfDay } from './props';
import { buildStudio } from './studio';

export type InterviewerId = keyof typeof LOOKS;

const ROOMS: Record<InterviewerId, (place: Place) => void> = {
  minh: buildOffice,
  linh: buildLounge,
  an: buildStudio,
};

/** A calm picture does not need more, and the fan of a laptop stays quiet next to the microphone. */
const FRAME_MS = 1000 / 30;
/** Sharpness of the picture, from the best to what a weak computer still manages. */
const RATIOS = [2, 1.25, 0.8];
const MEASURED_FRAMES = 45;
/** A very slow computer does not get this many frames done; it is judged by those it has. */
const MEASURED_MS = 2000;
const HEAD = new THREE.Vector3(0, 1.255, -0.68);

/** The room with the interviewer in it, drawn on a canvas. */
export class Stage {
  readonly person: Person;
  /** Called before every frame with the seconds since the last one. */
  onFrame: (seconds: number) => void = () => {};
  /** This computer cannot draw the room, or not fast enough. */
  onGiveUp: () => void = () => {};

  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(33, 1, 0.05, 40);
  private lookAt = new THREE.Vector3(0.1, 1.1, -0.6);
  private environment: THREE.WebGLRenderTarget;
  private pointer = { x: 0, y: 0 };
  private size = { width: 1, height: 1 };
  /** Where there is nothing in front of the room, in pixels from the top. */
  private free = { top: 0, height: 0 };
  private shift = { now: 0, to: 0 };
  private zoom = { now: 1, to: 1 };
  private time = 0;
  private last = 0;
  private quality = 0;
  private frames: number[] = [];
  private startedAt = 0;

  constructor(
    private canvas: HTMLCanvasElement,
    who: InterviewerId,
    when: TimeOfDay,
  ) {
    const light = LIGHT[when];
    const { scene } = this;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = light.exposure;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.environment = pmrem.fromScene(new RoomEnvironment(), 0.04);
    pmrem.dispose();
    scene.environment = this.environment.texture;
    scene.environmentIntensity = light.room;
    scene.background = new THREE.Color('#d9d2c7');
    const place: Place = {
      scene,
      light,
      add: (geometry, material, x, y, z, shadow = true) => {
        const mesh = new THREE.Mesh(geometry, material);
        mesh.position.set(x, y, z);
        mesh.castShadow = mesh.receiveShadow = shadow;
        scene.add(mesh);
        return mesh;
      },
    };
    ROOMS[who](place);
    this.person = new Person(LOOKS[who]);
    this.person.root.position.set(0, -0.055, -0.7);
    scene.add(this.person.root);
    this.camera.position.set(0, 1.24, 1.62);
    canvas.addEventListener('webglcontextlost', this.lose);
    addEventListener('pointermove', this.follow, { passive: true });
  }

  private lose = () => this.onGiveUp();

  private follow = (event: PointerEvent) => {
    this.pointer.x = event.clientX / innerWidth - 0.5;
    this.pointer.y = event.clientY / innerHeight - 0.5;
  };

  /** Makes everything ready off the main thread, so that the page does not freeze. */
  prepare = () => this.renderer.compileAsync(this.scene, this.camera);

  resize(width: number, height: number) {
    this.size = { width, height };
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, RATIOS[this.quality]));
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    const upright = width < height;
    this.camera.fov = upright ? 46 : 33;
    this.lookAt.x = upright ? 0 : 0.1;
    this.arrange();
  }

  /** Keeps the face in the middle of the part of the room that can be seen. */
  show(top: number, height: number) {
    this.free = { top, height };
    this.arrange();
  }

  private arrange() {
    const { width, height } = this.size;
    if (!this.free.height || height <= 1) return;
    const { camera } = this;
    this.zoom.to = Math.min(1, Math.max(0.72, this.free.height / (height * 0.44)));
    const plain = new THREE.PerspectiveCamera(camera.fov, camera.aspect, 0.05, 40);
    plain.zoom = this.zoom.to;
    plain.position.set(0, 1.24, 1.62);
    plain.lookAt(this.lookAt);
    plain.updateProjectionMatrix();
    plain.updateMatrixWorld();
    const head = (0.5 - HEAD.clone().project(plain).y / 2) * height;
    // A little above the middle, because the shoulders are part of the picture.
    this.shift.to = head - (this.free.top + this.free.height * 0.46);
    if (this.time === 0) {
      this.shift.now = this.shift.to;
      this.zoom.now = this.zoom.to;
    }
    camera.setViewOffset(width, height, 0, this.shift.now, width, height);
  }

  start() {
    this.last = 0;
    this.startedAt = performance.now();
    this.frames = [];
    this.renderer.setAnimationLoop(this.tick);
  }

  stop() {
    this.renderer.setAnimationLoop(null);
  }

  private tick = (now: number) => {
    const passed = now - this.last;
    if (this.last && passed < FRAME_MS - 4) return;
    if (this.last) this.measure(passed);
    this.last = now;
    this.draw(Math.min(0.1, passed / 1000 || 0));
  };

  /** One picture, this many seconds after the last one. */
  draw(seconds: number) {
    const { camera, pointer, size } = this;
    this.time += seconds;
    this.onFrame(seconds);
    this.person.update(seconds);
    const follow = Math.min(1, seconds * 2.4);
    camera.position.x += (pointer.x * 0.2 - camera.position.x) * follow;
    camera.position.y +=
      (1.24 - pointer.y * 0.07 + Math.sin(this.time * 1.1) * 0.004 - camera.position.y) * follow;
    this.shift.now += (this.shift.to - this.shift.now) * follow;
    this.zoom.now += (this.zoom.to - this.zoom.now) * follow;
    camera.lookAt(this.lookAt);
    camera.zoom = this.zoom.now;
    camera.setViewOffset(size.width, size.height, 0, this.shift.now, size.width, size.height);
    this.renderer.render(this.scene, camera);
    // Nothing that throws a visible shadow moves.
    this.renderer.shadowMap.autoUpdate = false;
  }

  /** Draws less sharply when the computer is too slow, and gives up when that is not enough. */
  private measure(passed: number) {
    // The first frames are always slow.
    if (document.hidden || performance.now() - this.startedAt < 1000) return;
    this.frames.push(passed);
    const total = this.frames.reduce((sum, frame) => sum + frame, 0);
    if (this.frames.length < 4 || (this.frames.length < MEASURED_FRAMES && total < MEASURED_MS))
      return;
    const usual = this.frames.sort((a, b) => a - b)[this.frames.length >> 1];
    this.frames = [];
    if (usual < 60) return;
    if (usual < 200 && this.quality < RATIOS.length - 1) {
      this.quality += 1;
      this.resize(this.size.width, this.size.height);
    } else if (usual > 120) this.onGiveUp();
  }

  dispose() {
    this.stop();
    this.canvas.removeEventListener('webglcontextlost', this.lose);
    removeEventListener('pointermove', this.follow);
    this.scene.traverse((item) => {
      if (item instanceof THREE.DirectionalLight) item.shadow.dispose();
      if (!(item instanceof THREE.Mesh)) return;
      item.geometry.dispose();
      const { map } = item.material as THREE.MeshStandardMaterial;
      map?.dispose();
      (item.material as THREE.Material).dispose();
    });
    this.environment.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }
}
