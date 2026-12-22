// three.js sahnesinden video çeker: ekransız Chromium her kareyi tek tek çizer, ffmpeg birleştirir.
// node 3d/web/video.mjs <sayfa.html> <çıktı klasörü> [--boy 1080] [--aci capraz,on,yan,arka] [--isci 4] [--kare 0,50,90 (yalnızca resim)]
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
const { chromium } = createRequire(import.meta.url)('playwright');
const [sayfa, cikis, ...a] = process.argv.slice(2);
const sec = (ad, v) => { const i = a.indexOf('--' + ad); return i < 0 ? v : a[i + 1]; };
const boy = +sec('boy', 1080), acilar = sec('aci', 'capraz,on,yan,arka').split(','), isci = +sec('isci', 4), tek = sec('kare', '');
const id = 'dumbbell-lateral-raise', FPS = 60, TEKRAR = 3;
mkdirSync(cikis, { recursive: true });
const tarayici = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const ara = mkdtempSync(path.join(tmpdir(), 'kare-'));
const isler = [];
const acilis = async () => {
  const p = await tarayici.newPage({ viewport: { width: boy, height: boy } });
  p.on('pageerror', e => console.error('SAYFA', e.message));
  p.on('console', m => m.type() === 'error' && console.error('KONSOL', m.text()));
  await p.addInitScript(() => { window.__video = true; });
  await p.goto('file://' + path.resolve(sayfa));
  await p.waitForFunction(() => window.studyo, null, { timeout: 60000 });
  await p.evaluate(b => studyo.boyut(b, b, 1), boy);
  return p;
};
const ilk = await acilis();
const n = Math.round(await ilk.evaluate(() => studyo.sure) * FPS);
for (const aci of acilar) { mkdirSync(path.join(ara, aci)); for (const i of tek ? tek.split(',').map(Number) : Array(n).keys()) isler.push([aci, i]); }
const t0 = Date.now();
let sira = 0;
await Promise.all(Array.from({ length: Math.min(isci, isler.length) }, async (_, w) => {
  const p = w ? await acilis() : ilk;
  while (sira < isler.length) {
    const [aci, i] = isler[sira++];
    const veri = await p.evaluate(([aci, t]) => {
      studyo.aciSec(aci); studyo.an(t); studyo.ciz();
      return studyo.canvas.toDataURL('image/png').slice(22);
    }, [aci, i / FPS]);
    writeFileSync(tek ? path.join(cikis, `${aci}-${i}.png`) : path.join(ara, aci, String(i).padStart(4, '0') + '.png'), Buffer.from(veri, 'base64'));
  }
}));
console.log(isler.length, 'kare', ((Date.now() - t0) / 1000).toFixed(1), 'sn');
await tarayici.close();
if (!tek) for (const aci of acilar) {
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-stream_loop', String(TEKRAR - 1), '-framerate', String(FPS), '-i', path.join(ara, aci, '%04d.png'),
    '-vf', 'scale=out_color_matrix=bt709', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p',
    '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', path.join(cikis, `${id}-${aci}.mp4`)]);
}
rmSync(ara, { recursive: true });
