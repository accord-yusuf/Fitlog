// Fitlog 3D görüntüleyici: hareket ayrıntısındaki döndürülebilir figür.
// Kaynak dosya. Uygulama paketlenmiş hâlini yükler: vendor/three/fitlog3d.min.js
// Paketleme (three.js ile birlikte, yalnızca kullanılan parçalar):
//   npm i --no-save three@0.187.0 esbuild && npx esbuild 3d/uygulama/fitlog3d.js --bundle --format=esm --minify \
//     --legal-comments=inline --outfile=vendor/three/fitlog3d.min.js
//
// Kullanım (uygulama tarafı):
//   const m = await import('./vendor/three/fitlog3d.min.js');
//   await m.ac(kutu, { hareket, kaslar: { delt_s: 1, ... }, mg: ['chest_up', ...], ten: 'gri', oyna: true });
//   m.oynat(false); m.tenSec('ten'); m.kapat();
import {
  AnimationMixer, CanvasTexture, Color, DataTexture, DirectionalLight, HemisphereLight, LoopRepeat,
  Mesh, MeshBasicMaterial, NearestFilter, NoColorSpace, PerspectiveCamera, PlaneGeometry, RGBAFormat, Scene,
  SRGBColorSpace, TextureLoader, Timer, Vector3, WebGLRenderer,
} from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

const KOK = new URL('../../', import.meta.url); // vendor/three/ -> site kökü
const TEN = { gri: 0xffffff, ten: 0xe6b898 }; // doku rengiyle çarpılır (3d/build.py TENLER)
const VURGU = new Color(0xd6332c); // Fitlog --plate-red
const HEDEF = new Vector3(0, 0.92, 0);
// Kamera yönleri: figürden kameraya (glTF: yukarı +Y, figürün önü +Z, sol +X)
const KAMERA = {
  on_capraz: new Vector3(-0.6, 0.12, 1),
  arka_capraz: new Vector3(-0.6, 0.12, -1),
  on: new Vector3(0, 0.05, 1),
  yan: new Vector3(1, 0.05, 0),
};
const UZAKLIK = 4.3;

let yukleme = null; // tek seferlik yükleme sözü
let S = null; // sahne durumu

function yukle() {
  if (yukleme) return yukleme;
  yukleme = (async () => {
    const [glb, harita] = await Promise.all([
      new GLTFLoader().loadAsync(new URL('models/fitlog-body.glb', KOK).href),
      new TextureLoader().loadAsync(new URL('models/fitlog-kas-grup.png', KOK).href),
    ]);
    const renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = SRGBColorSpace;
    const canvas = renderer.domElement;
    canvas.style.cssText = 'display:block;width:100%;height:100%;touch-action:none;outline:none';
    canvas.setAttribute('role', 'img');

    const scene = new Scene();
    scene.add(new HemisphereLight(0xffffff, 0x5a5a64, 1.9));
    const anahtar = new DirectionalLight(0xffffff, 2.4);
    anahtar.position.set(-1.2, 2.2, 1.8);
    const arka = new DirectionalLight(0xffffff, 1.1);
    arka.position.set(1.0, 1.6, -1.8);
    const dolgu = new DirectionalLight(0xffffff, 0.5);
    dolgu.position.set(1.5, 0.6, 0.8);
    scene.add(anahtar, arka, dolgu);
    scene.add(golge());

    // Kas grubu haritası: piksel = grup no x 10 (en yakın piksel, karışım yok)
    harita.flipY = false;
    harita.colorSpace = NoColorSpace;
    harita.magFilter = harita.minFilter = NearestFilter;
    harita.generateMipmaps = false;
    // Grup başına parlama gücü (0..255), 32 x 1 doku
    const agirlikVeri = new Uint8Array(32 * 4);
    const agirlik = new DataTexture(agirlikVeri, 32, 1, RGBAFormat);
    agirlik.magFilter = agirlik.minFilter = NearestFilter;
    agirlik.needsUpdate = true;

    const model = glb.scene;
    const ekipman = [];
    let govde = null;
    model.traverse(o => {
      // Ekipman düğümü (alt parçaları da aynı adla başlar; yalnızca en üstteki gösterilip gizlenir)
      if (o.name.startsWith('ekipman_') && !(o.parent && o.parent.name.startsWith('ekipman_'))) ekipman.push(o);
      if (o.isSkinnedMesh) { govde = o; o.frustumCulled = false; }
    });
    const mat = govde.material;
    mat.onBeforeCompile = sh => {
      sh.uniforms.kasHarita = { value: harita };
      sh.uniforms.kasAgirlik = { value: agirlik };
      sh.uniforms.vurgu = { value: VURGU };
      sh.fragmentShader = 'uniform sampler2D kasHarita;\nuniform sampler2D kasAgirlik;\nuniform vec3 vurgu;\n' + sh.fragmentShader
        .replace('#include <map_fragment>', `#include <map_fragment>
  float kasNo = floor(texture2D(kasHarita, vMapUv).r * 25.5 + 0.5);
  float kasW = texture2D(kasAgirlik, vec2((kasNo + 0.5) / 32.0, 0.5)).r;
  float kasL = dot(diffuseColor.rgb, vec3(0.3333));
  diffuseColor.rgb = mix(diffuseColor.rgb, vurgu * (0.3 + 1.15 * kasL), 0.88 * kasW);`)
        .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
  totalEmissiveRadiance += vurgu * 0.1 * kasW;`);
    };
    scene.add(model);

    const camera = new PerspectiveCamera(28, 1, 0.1, 30);
    const controls = new OrbitControls(camera, canvas);
    controls.target.copy(HEDEF);
    controls.enablePan = false;
    controls.enableDamping = true;
    controls.minDistance = 2.2;
    controls.maxDistance = 7;
    controls.minPolarAngle = 0.25;
    controls.maxPolarAngle = 1.85;
    controls.addEventListener('change', () => { S.kirli = true; });

    const mixer = new AnimationMixer(model);
    S = {
      renderer, canvas, scene, camera, controls, mixer, clips: glb.animations, ekipman, mat, agirlik, agirlikVeri,
      timer: new Timer(), eylem: null, oyna: true, kutu: null, kirli: true, dongu: 0, gozlem: null,
    };
    S.gozlem = new ResizeObserver(boyut);
  })();
  yukleme.catch(() => { yukleme = null; });
  return yukleme;
}

function golge() {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  const r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  r.addColorStop(0, 'rgba(0,0,0,0.32)');
  r.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = r;
  g.fillRect(0, 0, 128, 128);
  const m = new Mesh(new PlaneGeometry(1.4, 0.9), new MeshBasicMaterial({ map: new CanvasTexture(c), transparent: true, depthWrite: false }));
  m.rotation.x = -Math.PI / 2;
  m.position.y = 0.002;
  return m;
}

function boyut() {
  if (!S || !S.kutu) return;
  const w = S.kutu.clientWidth, h = S.kutu.clientHeight;
  if (!w || !h) return;
  S.renderer.setSize(w, h, false);
  S.camera.aspect = w / h;
  S.camera.updateProjectionMatrix();
  S.kirli = true;
}

function kare() {
  S.dongu = 0;
  if (!S.kutu || !S.kutu.isConnected) { S.kutu = null; return; }
  S.timer.update();
  const dt = Math.min(S.timer.getDelta(), 0.1);
  if (S.oyna && S.eylem) { S.mixer.update(dt); S.kirli = true; }
  if (S.controls.update()) S.kirli = true;
  if (S.kirli) { S.renderer.render(S.scene, S.camera); S.kirli = false; }
  S.dongu = requestAnimationFrame(kare);
}

/** Görüntüleyiciyi kutuya yerleştirir. Model ilk çağrıda yüklenir, sonra bellekte kalır. */
export async function ac(kutu, { hareket, kaslar = {}, mg = [], ten = 'gri', oyna = true }) {
  await yukle();
  if (!kutu.isConnected) return;
  if (S.kutu && S.kutu !== kutu) S.gozlem.unobserve(S.kutu);
  kutu.replaceChildren(S.canvas);
  S.canvas.setAttribute('aria-label', `${hareket.ad}: 3D hareket. Sürükleyerek döndür, iki parmakla yakınlaştır.`);
  const yeni = S.kutu !== kutu;
  S.kutu = kutu;
  S.gozlem.observe(kutu);
  boyut();

  // Hareket ve ekipman
  if (!S.eylem || S.eylem.getClip().name !== hareket.id) {
    S.mixer.stopAllAction();
    const clip = S.clips.find(c => c.name === hareket.id);
    S.eylem = clip ? S.mixer.clipAction(clip).setLoop(LoopRepeat, Infinity).play() : null;
    const goster = new Set(hareket.ekipman || []);
    S.ekipman.forEach(o => { o.visible = goster.has(o.name); });
    const yon = (KAMERA[hareket.kamera] || KAMERA.on_capraz).clone().normalize();
    S.camera.position.copy(HEDEF).addScaledVector(yon, UZAKLIK);
    S.controls.update();
  }
  // Kas parlaması: oran 0..1 -> güç
  S.agirlikVeri.fill(0);
  mg.forEach((k, i) => {
    const v = Math.max(0, Math.min(1, Number(kaslar[k]) || 0));
    S.agirlikVeri[(i + 1) * 4] = Math.round(v * 255);
  });
  S.agirlik.needsUpdate = true;
  tenSec(ten);
  oynat(oyna);
  if (yeni) S.timer.update();
  S.kirli = true;
  if (!S.dongu) S.dongu = requestAnimationFrame(kare);
}

export function oynat(v) {
  if (!S) return;
  S.oyna = !!v;
  S.kirli = true;
}

export function tenSec(ad) {
  if (!S) return;
  S.mat.color.setHex(TEN[ad] ?? TEN.gri);
  S.kirli = true;
}

/** Panel kapanınca çizimi durdurur. Model bellekte kalır, tekrar açılış anlıktır. */
export function kapat() {
  if (!S) return;
  if (S.dongu) cancelAnimationFrame(S.dongu);
  S.dongu = 0;
  if (S.kutu) S.gozlem.unobserve(S.kutu);
  S.kutu = null;
  S.canvas.remove();
}
