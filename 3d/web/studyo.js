// Fitlog 3D stüdyo, three.js: hareketi canlı oynatır; videolar da bu sahneden çekilir (3d/web/video.mjs).
// Veri 3d/web_aktar.py çıktısıdır. Paketleme: 3d/web/paketle.mjs
import {
  AnimationMixer, BackSide, BufferAttribute, CanvasTexture, Color, DoubleSide, Group, HalfFloatType, LatheGeometry, Mesh,
  MeshBasicMaterial, MeshPhysicalMaterial, MeshStandardMaterial, NoToneMapping, PCFShadowMap, PerspectiveCamera,
  PMREMGenerator, PlaneGeometry, SRGBColorSpace, Scene, SpotLight, Vector2, Vector3, WebGLRenderTarget, WebGLRenderer,
} from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';

const HEDEF = new Vector3(0, 0.92, 0);
// Figürden kameraya. glTF: yukarı +Y, figürün önü +Z, solu +X
export const ACILAR = {
  capraz: new Vector3(-1, 0.19, 1).normalize(),
  on: new Vector3(0, 0.13, 1).normalize(),
  yan: new Vector3(1, 0.13, 0).normalize(),
  arka: new Vector3(0, 0.13, -1).normalize(),
};
const EKIPMAN = {
  dambil_sap: { color: 0xb8b8bc, metalness: 1, roughness: 0.3, envMapIntensity: 1.1 },
  dambil_bas: { color: 0x1c1c20, metalness: 0.1, roughness: 0.42 },
  sehpa_doseme: { color: 0x1d1d21, metalness: 0, roughness: 0.5 },
  sehpa_metal: { color: 0x60646e, metalness: 0.7, roughness: 0.4 },
  sehpa_lastik: { color: 0x101012, metalness: 0, roughness: 0.85 },
};
const FON = new Color(0x1c1e24);

/** Beden: mat manken derisi + çalışan kasın ışıması. Köşe maskesi: iç, ham ana kas, hale, oluk. */
function bedenMalzemesi(siddet) {
  const m = new MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.38, specularIntensity: 0.75, envMapIntensity: 1 });
  m.onBeforeCompile = s => {
    s.uniforms.siddet = siddet;
    s.vertexShader = s.vertexShader
      .replace('#include <common>', '#include <common>\nattribute vec4 maske;\nvarying vec4 vMaske;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvMaske = maske;');
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec4 vMaske;\nuniform float siddet;')
      .replace('#include <color_fragment>', `
        vec3 deri = mix(vec3(0.50, 0.525, 0.56), vec3(0.16, 0.175, 0.21), vMaske.w * 0.75);
        float oluk = 1.0 - vMaske.w * vMaske.x * siddet * 0.6;
        vec3 sicak = vec3(1.0, 0.13, 0.02) * oluk;
        diffuseColor.rgb = mix(deri, sicak, vMaske.x * (0.35 + 0.65 * siddet) * 0.92);`)
      .replace('#include <emissivemap_fragment>', `
        float kenar = exp(-pow((vMaske.y - 0.42) / 0.15, 2.0));
        totalEmissiveRadiance += sicak * vMaske.x * siddet * 0.50
          + vec3(1.0, 0.33, 0.85) * kenar * (0.30 + 1.15 * siddet)
          + vec3(0.30, 0.12, 1.0) * vMaske.z * siddet * 0.35;`);
  };
  return m;
}

/** Stüdyo yansımaları: koyu odada ışık kutuları (ön = +Z). */
function ortam(renderer) {
  const oda = new Scene();
  oda.background = new Color(0.050, 0.056, 0.070);
  for (const [x, y, z, boy, guc, renk] of [
    [-1.6, 2.1, 2.4, 1.5, 9, 0xfffbf5], [2.6, 0.6, 2.2, 2.0, 1.5, 0xcfe0ff],
    [-2.3, 1.4, -1.9, 1.1, 11, 0xa9c7ff], [2.4, 1.2, -1.7, 1.1, 12, 0xb3b8ff], [0, 3.2, -0.3, 1.8, 4, 0xebf2ff],
  ]) {
    const p = new Mesh(new PlaneGeometry(boy, boy), new MeshBasicMaterial({ color: new Color(renk).multiplyScalar(guc), side: DoubleSide }));
    p.position.set(x, y, z);
    p.lookAt(0, 0, 0);
    oda.add(p);
  }
  const yer = new Mesh(new PlaneGeometry(12, 12), new MeshBasicMaterial({ color: new Color(0.045, 0.048, 0.06) }));
  yer.rotation.x = -Math.PI / 2;
  yer.position.y = -1;
  oda.add(yer);
  const pm = new PMREMGenerator(renderer);
  const t = pm.fromScene(oda, 0.03).texture;
  pm.dispose();
  return t;
}

/** Ayak altı temas gölgesi (yumuşak leke). */
function temas() {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  const r = g.createRadialGradient(64, 64, 4, 64, 64, 62);
  r.addColorStop(0, 'rgba(0,0,0,.8)'); r.addColorStop(0.45, 'rgba(0,0,0,.42)'); r.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = r; g.fillRect(0, 0, 128, 128);
  return new CanvasTexture(c);
}

export async function kur(kutu, { glb, veri, video = false }) {
  // Tarifteki sahne (Blender eksenleri: ön -Y, yukarı +Z) three.js eksenlerine çevrilir
  const sahne = veri.sahne || {};
  const cevir = ([x, y, z]) => new Vector3(x, z, -y);
  const hedef = sahne.hedef ? cevir(sahne.hedef) : HEDEF.clone();
  const kayma = new Vector3(-hedef.x, 0, -hedef.z); // figür, bakılan yer dönüş merkezine gelecek şekilde kayar
  hedef.add(kayma);
  const acilar = { ...ACILAR }, ozel = {};
  for (const [k, v] of Object.entries(sahne.acilar || {})) {
    // Açı ya yalnız yön ya da { yon, hedef, uzaklik }: yakın plan kendi hedefini taşır
    acilar[k] = cevir(v.yon || v).normalize();
    if (v.yon) ozel[k] = { hedef: v.hedef && cevir(v.hedef).add(kayma), uzaklik: v.uzaklik };
  }
  const uzaklik = sahne.uzaklik || 3.7;
  const kabarma = sahne.kabarma || [0, 1]; // kas gerilmişken ve tam kasılıyken kabarma (1 = 2,5 mm)
  const [matX, matZ] = sahne.mat || [1.9, 1.5];

  const renderer = new WebGLRenderer({ antialias: false, powerPreference: 'high-performance', preserveDrawingBuffer: video });
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.toneMapping = NoToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFShadowMap;
  kutu.appendChild(renderer.domElement);

  const scene = new Scene();
  scene.background = FON;
  scene.environment = ortam(renderer);
  scene.environmentIntensity = 0.38;

  // Zemin ve fon tek parça: uzaklaştıkça yumuşakça kararan yarı saydam olmayan çanak
  const profil = [[0.001, 0], [2, 0], [3.6, 0]];
  for (let i = 1; i <= 14; i++) { const t = i / 14 * Math.PI / 2; profil.push([3.6 + 1.6 * Math.sin(t), 1.6 - 1.6 * Math.cos(t)]); }
  profil.push([5.2, 8]);
  const fon = new Mesh(new LatheGeometry(profil.map(p => new Vector2(...p)), 96),
    new MeshStandardMaterial({ color: 0x3a3d47, roughness: 0.75, side: DoubleSide, envMapIntensity: 0.55 }));
  fon.position.y = -0.012;
  fon.receiveShadow = true;
  scene.add(fon);
  const mat = new Mesh(new RoundedBoxGeometry(matX, 0.012, matZ, 3, 0.005), new MeshStandardMaterial({ color: 0x24262c, roughness: 0.72, envMapIntensity: 0.7 }));
  mat.position.y = -0.006;
  mat.receiveShadow = true;
  scene.add(mat);

  // Işıklar kamerayla birlikte döner: her açı aynı kalitede aydınlanır
  const isiklar = new Group();
  scene.add(isiklar);
  const golgeBoy = 2048;
  for (const [x, y, z, guc, renk, aci, golge] of [
    [-1.6, 3.4, 2.4, 19, 0xfffbf5, 0.42, 9],
    [2.6, 1.6, 2.4, 2.2, 0xcfe0ff, 0.5, 0],
    [-2.3, 2.3, -1.9, 19, 0xa9c7ff, 0.48, 0],
    [2.4, 2.1, -1.7, 21, 0xb3b8ff, 0.48, 0],
    [0, 4.2, -0.4, 7.5, 0xebf2ff, 0.40, 14],
  ]) {
    const l = new SpotLight(renk, guc, 0, aci, 0.9, 2);
    l.position.set(x, y, z);
    l.target.position.set(0, hedef.y, 0);
    if (golge) {
      l.castShadow = true;
      l.shadow.mapSize.set(golgeBoy, golgeBoy);
      l.shadow.radius = golge;
      l.shadow.bias = -0.0004;
      l.shadow.normalBias = 0.022;
      l.shadow.camera.near = 1; l.shadow.camera.far = 7;
      l.shadow.intensity = golge > 10 ? 0.7 : 0.72;
    }
    isiklar.add(l, l.target);
  }

  const g = await new GLTFLoader().parseAsync(glb, '');
  g.scene.position.copy(kayma);
  scene.add(g.scene);
  const siddet = { value: 0 };
  const morflar = [];
  const ayak = [];
  g.scene.traverse(o => {
    if (/^foot_[lr]$/.test(o.name)) ayak.push(o);
    if (!o.isMesh) return;
    o.frustumCulled = false;
    o.castShadow = o.receiveShadow = true;
    if (o.name.startsWith('beden')) {
      const k = o.geometry.getAttribute('_maske');
      o.geometry.setAttribute('maske', k);
      o.geometry.deleteAttribute('_maske');
      o.material = bedenMalzemesi(siddet);
    } else if (o.name.startsWith('sort')) {
      o.material = new MeshStandardMaterial({ color: 0x1a1a1e, roughness: 0.78, envMapIntensity: 0.8 });
    } else if (o.material) {
      const ad = Object.keys(EKIPMAN).find(k => o.material.name.includes(k));
      o.material = new MeshStandardMaterial(EKIPMAN[ad] || EKIPMAN.dambil_bas);
    }
    if (o.morphTargetDictionary) morflar.push(o);
  });

  const mixer = new AnimationMixer(g.scene);
  mixer.clipAction(g.animations[0]).play();
  const sure = veri.kare / veri.fps;
  const ara = (d, x) => { const i = Math.floor(x), f = x - i; return d[i % veri.kare] * (1 - f) + d[(i + 1) % veri.kare] * f; };
  function an(t) {
    t = ((t % sure) + sure) % sure;
    mixer.setTime(t);
    const x = t * veri.fps, i = Math.floor(x) % veri.kare, j = (i + 1) % veri.kare, f = x - Math.floor(x);
    const kas = ara(veri.kasilma, x);
    siddet.value = kas;
    for (const o of morflar) for (const [ad, k] of Object.entries(o.morphTargetDictionary)) {
      const e = o.morphTargetInfluences;
      if (ad === 'nefes') e[k] = ara(veri.nefes, x);
      else if (ad === 'kasilma') e[k] = kabarma[0] + (kabarma[1] - kabarma[0]) * kas;
      else if (ad.startsWith('duz_')) { const q = +ad.slice(4); e[k] = veri.duzeltme[i][q] * (1 - f) + veri.duzeltme[j][q] * f; }
    }
  }
  an(0);
  g.scene.updateMatrixWorld(true);
  const leke = temas();
  for (const a of ayak) {
    const p = a.getWorldPosition(new Vector3());
    const m = new Mesh(new PlaneGeometry(0.22, 0.42), new MeshBasicMaterial({ map: leke, transparent: true, opacity: 0.85, depthWrite: false }));
    m.rotation.set(-Math.PI / 2, 0, Math.sign(p.x) * 0.17);
    m.position.set(p.x + Math.sign(p.x) * 0.012, 0.0015, p.z + 0.065);
    scene.add(m);
  }

  const cam = new PerspectiveCamera(32.4, 1, 0.1, 30);
  const kontrol = new OrbitControls(cam, renderer.domElement);
  kontrol.enablePan = false;
  kontrol.enableDamping = !video;
  kontrol.minDistance = 1.2; kontrol.maxDistance = 4.6;
  kontrol.maxPolarAngle = Math.PI * 0.53;
  function aciSec(ad) { const o = ozel[ad] || {}, h = o.hedef || hedef; kontrol.target.copy(h); cam.position.copy(h).addScaledVector(acilar[ad], o.uzaklik || uzaklik); kontrol.update(); }

  const composer = new EffectComposer(renderer, new WebGLRenderTarget(1, 1, { type: HalfFloatType, samples: 4 }));
  composer.addPass(new RenderPass(scene, cam));
  const parilti = new UnrealBloomPass(new Vector2(256, 256), 0.30, 0.5, 1.02);
  composer.addPass(parilti);
  composer.addPass(new OutputPass());

  function boyut(w, h, oran) {
    renderer.setPixelRatio(oran);
    renderer.setSize(w, h);
    composer.setPixelRatio(oran);
    composer.setSize(w, h);
    cam.aspect = w / h;
    cam.fov = w < h ? 2 * Math.atan(Math.tan(32.4 * Math.PI / 360) * h / w) * 180 / Math.PI : 32.4;
    cam.updateProjectionMatrix();
  }
  function ciz() {
    kontrol.update();
    const y = Math.atan2(cam.position.x - kontrol.target.x, cam.position.z - kontrol.target.z);
    isiklar.rotation.y = y;
    scene.environmentRotation.y = y;
    composer.render();
  }
  return { an, ciz, boyut, aciSec, sure, canvas: renderer.domElement, kontrol, cam, scene, renderer };
}
