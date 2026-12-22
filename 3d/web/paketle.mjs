// Tek dosyalık sayfayı üretir: node 3d/web/paketle.mjs <çıktı.html>
// Gerekenler: npm i --no-save three@0.187.0 esbuild playwright  (NODE_PATH ile başka klasörden de olur)
import { createRequire } from 'node:module';
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
const kok = path.resolve(import.meta.dirname, '../..');
const require = createRequire(path.join(process.env.MODULLER || kok, 'x.js'));
const { build } = require('esbuild');
const r = await build({
  entryPoints: [path.join(kok, '3d/web/sayfa.js')], bundle: true, minify: true, format: 'esm', write: false,
  legalComments: 'inline', nodePaths: [path.join(process.env.MODULLER || kok, 'node_modules')],
  define: { __GLB__: JSON.stringify('@@GLB@@'), __VERI__: readFileSync(path.join(kok, 'models/studyo-dumbbell-lateral-raise.json'), 'utf8') },
});
const js = r.outputFiles[0].text.replace('@@GLB@@', () => readFileSync(path.join(kok, 'models/studyo.glb')).toString('base64')).replaceAll('</script', '<\\/script');
const html = readFileSync(path.join(kok, '3d/web/sayfa.html'), 'utf8').replace('/*PAKET*/', () => js);
writeFileSync(process.argv[2], html);
console.log('sayfa', (html.length / 1e6).toFixed(2), 'MB');
