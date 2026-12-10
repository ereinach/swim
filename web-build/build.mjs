/* Makes swim/web/vendor/a2ui.js, one file a <script> line loads, and the notice beside it. `npm install`, then `npm run build`. */
import { build } from 'esbuild';
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url)), vendor = join(here, '..', 'swim', 'web', 'vendor');
const done = await build({
  entryPoints: [join(here, 'a2ui.entry.js')], bundle: true, format: 'iife', minify: true, target: 'es2022',
  legalComments: 'none', metafile: true, outfile: join(vendor, 'a2ui.js'),
  banner: { js: '/* A2UI renderer (a2ui.org), built by web-build/. Licences: vendor/LICENSE-a2ui. Do not edit. */' },
});
/* every package that went into the file, with its version and licence */
const used = new Set(Object.keys(done.metafile.inputs).map((p) => (p.match(/node_modules\/((?:@[^/]+\/)?[^/]+)\//g) || []).pop()).filter(Boolean));
const lines = [...used].sort().map((dir) => {
  const pkg = JSON.parse(readFileSync(join(here, dir, 'package.json'), 'utf8'));
  return `- ${pkg.name} ${pkg.version}: ${pkg.license || 'see its repository'}${pkg.homepage ? ` (${pkg.homepage})` : ''}`;
});
writeFileSync(join(vendor, 'LICENSE-a2ui'), `a2ui.js is built from these packages, each under its own licence:\n\n${lines.join('\n')}\n\n` +
  'A2UI (@a2ui/lit, @a2ui/web_core) is Copyright Google LLC, licensed under the Apache License, Version 2.0:\n' +
  'https://www.apache.org/licenses/LICENSE-2.0\n');
console.log(lines.join('\n'));
