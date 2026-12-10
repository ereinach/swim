/* The owner's own browsers, and their profiles: where a link can go besides Swim's pane.

   One entry of BROWSERS per browser: its name, how it keeps its profiles (`chromium`: a "Local State" file,
   `firefox`: a profiles.ini) and where, per system, and how it is started. Read again at each right click, so a
   profile made since shows. A browser whose profiles cannot be chosen from outside (Safari, Arc) opens as it is. */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const HOME = os.homedir();
const MAC = path.join(HOME, 'Library', 'Application Support');
const LOCAL = process.env.LOCALAPPDATA || path.join(HOME, 'AppData', 'Local');
const ROAMING = process.env.APPDATA || path.join(HOME, 'AppData', 'Roaming');
const PROGRAMS = [process.env.ProgramFiles, process.env['ProgramFiles(x86)'], LOCAL].filter(Boolean);

/* mac: the .app's name; linux: commands on the PATH; win: the .exe under Program Files (or the user's AppData). */
const BROWSERS = [
  { name: 'Chrome', kind: 'chromium', mac: 'Google Chrome', linux: ['google-chrome', 'google-chrome-stable'], win: 'Google\\Chrome\\Application\\chrome.exe',
    data: { darwin: path.join(MAC, 'Google', 'Chrome'), linux: path.join(HOME, '.config', 'google-chrome'), win32: path.join(LOCAL, 'Google', 'Chrome', 'User Data') } },
  { name: 'Firefox', kind: 'firefox', mac: 'Firefox', linux: ['firefox'], win: 'Mozilla Firefox\\firefox.exe',
    data: { darwin: path.join(MAC, 'Firefox'), linux: path.join(HOME, '.mozilla', 'firefox'), win32: path.join(ROAMING, 'Mozilla', 'Firefox') } },
  { name: 'Safari', mac: 'Safari' },
  { name: 'Edge', kind: 'chromium', mac: 'Microsoft Edge', linux: ['microsoft-edge', 'microsoft-edge-stable'], win: 'Microsoft\\Edge\\Application\\msedge.exe',
    data: { darwin: path.join(MAC, 'Microsoft Edge'), linux: path.join(HOME, '.config', 'microsoft-edge'), win32: path.join(LOCAL, 'Microsoft', 'Edge', 'User Data') } },
  { name: 'Brave', kind: 'chromium', mac: 'Brave Browser', linux: ['brave-browser', 'brave'], win: 'BraveSoftware\\Brave-Browser\\Application\\brave.exe',
    data: { darwin: path.join(MAC, 'BraveSoftware', 'Brave-Browser'), linux: path.join(HOME, '.config', 'BraveSoftware', 'Brave-Browser'), win32: path.join(LOCAL, 'BraveSoftware', 'Brave-Browser', 'User Data') } },
  { name: 'Vivaldi', kind: 'chromium', mac: 'Vivaldi', linux: ['vivaldi', 'vivaldi-stable'], win: 'Vivaldi\\Application\\vivaldi.exe',
    data: { darwin: path.join(MAC, 'Vivaldi'), linux: path.join(HOME, '.config', 'vivaldi'), win32: path.join(LOCAL, 'Vivaldi', 'User Data') } },
  { name: 'Chromium', kind: 'chromium', mac: 'Chromium', linux: ['chromium', 'chromium-browser'], win: 'Chromium\\Application\\chrome.exe',
    data: { darwin: path.join(MAC, 'Chromium'), linux: path.join(HOME, '.config', 'chromium'), win32: path.join(LOCAL, 'Chromium', 'User Data') } },
  { name: 'Zen', kind: 'firefox', mac: 'Zen Browser', linux: ['zen', 'zen-browser'], win: 'Zen Browser\\zen.exe',
    data: { darwin: path.join(MAC, 'zen'), linux: path.join(HOME, '.zen'), win32: path.join(ROAMING, 'zen') } },
  { name: 'Arc', mac: 'Arc', win: 'Arc\\Arc.exe' },
  { name: 'Dia', mac: 'Dia' },
  { name: 'Opera', mac: 'Opera', linux: ['opera'], win: 'Programs\\Opera\\opera.exe' },
  { name: 'Orion', mac: 'Orion' },
];

/* Where the browser is on this computer, or null. */
function where(b) {
  if (process.platform === 'darwin') {
    if (!b.mac) return null;
    for (const root of ['/Applications', path.join(HOME, 'Applications')]) {
      const app = path.join(root, b.mac + '.app');
      if (fs.existsSync(app)) return app;
    }
    return null;
  }
  if (process.platform === 'win32') {
    for (const root of b.win ? PROGRAMS : []) if (fs.existsSync(path.join(root, b.win))) return path.join(root, b.win);
    return null;
  }
  for (const cmd of b.linux || []) {
    for (const dir of (process.env.PATH || '').split(path.delimiter)) if (dir && fs.existsSync(path.join(dir, cmd))) return path.join(dir, cmd);
  }
  return null;
}

/* Chrome and its kin: each profile's folder and name, in the order the browser shows them. */
function chromium(dir) {
  try {
    const p = JSON.parse(fs.readFileSync(path.join(dir, 'Local State'), 'utf8')).profile || {};
    const cache = p.info_cache || {};
    const order = (p.profiles_order || []).filter((k) => cache[k]).concat(Object.keys(cache).filter((k) => !(p.profiles_order || []).includes(k)));
    return order.map((k) => ({ id: k, name: cache[k].name || k, account: cache[k].user_name || '' }));
  } catch { return []; }
}

/* Firefox and its kin: the profiles named in profiles.ini. */
function firefox(dir) {
  let text;
  try { text = fs.readFileSync(path.join(dir, 'profiles.ini'), 'utf8'); } catch { return []; }
  const out = [];
  for (const block of text.split(/^(?=\[)/m)) {
    if (!/^\[Profile\d+\]/.test(block)) continue;
    const name = (block.match(/^Name=(.*)$/m) || [])[1], at = ((block.match(/^Path=(.*)$/m) || [])[1] || '').trim();
    const relative = !/^IsRelative=0/m.test(block);
    if (name) out.push({ id: name.trim(), name: name.trim(), account: '', dir: at ? (relative ? path.join(dir, at) : at) : '' });
  }
  return out;
}

/* The browsers found, each with its profiles (none when they cannot be chosen, or there is only one; every one
   with `all`, each with its folder, `dir`: cookies.js reads them). */
function list(opts = {}) {
  const found = [];
  for (const b of BROWSERS) {
    const at = where(b);
    if (!at) continue;
    const dir = b.data && b.data[process.platform];
    const profiles = b.kind === 'chromium' ? chromium(dir) : b.kind === 'firefox' ? firefox(dir) : [];
    for (const p of profiles) if (!p.dir) p.dir = path.join(dir, p.id);
    found.push({ name: b.name, at, kind: b.kind, data: dir || '', profiles: profiles.length > 1 || opts.all ? profiles : [] });
  }
  return found;
}

/* Opens the address in the browser, in that profile if one is given. */
function open(browser, url, profile) {
  const extra = !profile ? [] : browser.kind === 'chromium' ? ['--profile-directory=' + profile] : browser.kind === 'firefox' ? ['-P', profile] : [];
  /* macOS: `open -n` hands the address to the browser even when it already runs, and to the right profile. */
  const [cmd, args] = process.platform === 'darwin'
    ? ['open', extra.length ? ['-na', browser.at, '--args', ...extra, url] : ['-a', browser.at, url]]
    : [browser.at, [...extra, url]];
  const child = spawn(cmd, args, { detached: true, stdio: 'ignore' });
  child.on('error', () => { /* the browser went away since the menu was drawn */ });
  child.unref();
}

module.exports = { list, open, BROWSERS };
