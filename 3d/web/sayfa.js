// Sayfanın denetimleri. __GLB__ ve __VERI__ paketleme sırasında gömülür (tek dosya, internetsiz çalışır).
import { kur } from './studyo.js';

const $ = s => document.querySelector(s);
const kutu = $('#kutu');
const video = new URLSearchParams(location.search).has('video') || window.__video;

(async () => {
  try {
    const glb = Uint8Array.from(atob(__GLB__), c => c.charCodeAt(0)).buffer;
    const s = await kur(kutu, { glb, veri: __VERI__, video });
    if (video) { window.studyo = s; return; } // video.mjs kareleri tek tek ister
    const boyutla = () => { s.boyut(kutu.clientWidth, kutu.clientHeight, Math.min(devicePixelRatio || 1, 2)); };
    new ResizeObserver(boyutla).observe(kutu);
    boyutla();
    s.aciSec('capraz');
    $('#durum').remove();
    let t = 0, son = 0, oyna = !matchMedia('(prefers-reduced-motion: reduce)').matches, hiz = 1;
    const etiket = () => { $('#oynat').textContent = oyna ? 'Durdur' : 'Oynat'; };
    etiket();
    document.querySelectorAll('[data-aci]').forEach(b => b.addEventListener('click', () => {
      s.aciSec(b.dataset.aci);
      document.querySelectorAll('[data-aci]').forEach(x => x.setAttribute('aria-pressed', x === b));
    }));
    s.kontrol.addEventListener('start', () => document.querySelectorAll('[data-aci]').forEach(x => x.setAttribute('aria-pressed', false)));
    $('#oynat').addEventListener('click', () => { oyna = !oyna; etiket(); });
    $('#hiz').addEventListener('click', () => { hiz = hiz === 1 ? 0.5 : hiz === 0.5 ? 0.25 : 1; $('#hiz').textContent = { 1: '1×', 0.5: '½×', 0.25: '¼×' }[hiz]; });
    s.renderer.setAnimationLoop(z => {
      const d = Math.min(0.05, (z - son) / 1000); son = z;
      if (oyna) t = (t + d * hiz) % s.sure;
      s.an(t); s.ciz();
    });
  } catch (e) {
    console.error(e);
    if ($('#durum')) $('#durum').textContent = 'Figür açılamadı. Tarayıcı WebGL 2 desteklemiyor olabilir.';
  }
})();
