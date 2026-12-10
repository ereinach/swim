/* Screen layouts: where each of Swim's windows goes, for each set of screens this computer has had plugged in.

   A layout is one set of screens (their ids, sizes and positions, as Electron's screen.getAllDisplays() gives them)
   and, for each window role, the screen it goes on and its bounds there, written relative to that screen's top left
   corner so that moving the screens around in the system's settings keeps each window on its own screen.

   Pure logic, no Electron: windows.js reads the screens and moves the windows; this file decides. Tested by
   tests/desktop/layouts.test.js. Kept in $SWIM_HOME/screens.json, beside desktop.json: layouts belong to this
   machine, not to a workspace. */
'use strict';

/* The windows Swim can open, and the page each one shows. `main` is Swim itself; `projector` the projector on its own;
   `day` the owner's day (a page another part of Swim draws: the web app shows a simple page until it exists). */
const ROLES = {
  main: { label: 'Swim', hash: '' },
  projector: { label: 'Projector', hash: '' },   /* follows the main window's page */
  day: { label: 'My day', hash: '#/w/zero/day' },
};

/* A screen as kept: what tells it apart, and a name for the owner. */
const screenOf = (d) => ({
  id: d.id, label: d.label || '', x: d.bounds.x, y: d.bounds.y, width: d.bounds.width, height: d.bounds.height,
  primary: !!d.primary,
});
const size = (s) => `${s.width}x${s.height}`;
/* Left to right, then top to bottom: the order the owner sees them in. */
const order = (a, b) => (a.x - b.x) || (a.y - b.y);

/* How each kept screen of a layout maps onto the screens plugged in now: { keptId: display }, or null when the layout
   is not the one plugged in. First by id (the same monitors); else, as ids may change between boots on some systems,
   by size, one for one, in the order they sit left to right. */
function match(layout, displays) {
  const kept = layout.screens || [], now = displays.map((d) => ({ d, s: screenOf(d) }));
  if (!kept.length || kept.length !== now.length) return null;
  const ids = new Map(now.map((n) => [String(n.s.id), n.d]));
  if (kept.every((k) => ids.has(String(k.id)))) return Object.fromEntries(kept.map((k) => [k.id, ids.get(String(k.id))]));
  const a = [...kept].sort(order), b = [...now].sort((x, y) => order(x.s, y.s));
  if (a.some((k, i) => size(k) !== size(b[i].s))) return null;
  return Object.fromEntries(a.map((k, i) => [k.id, b[i].d]));
}

/* The layout kept for the screens plugged in now, or null: one that matches by id wins over one that matches by size. */
function recognize(layouts, displays) {
  const ids = new Set(displays.map((d) => String(d.id)));
  let bySize = null;
  for (const l of layouts || []) {
    const m = match(l, displays);
    if (!m) continue;
    if ((l.screens || []).every((k) => ids.has(String(k.id)))) return l;
    bySize = bySize || l;
  }
  return bySize;
}

/* Bounds brought inside an area: never larger than it, moved in when they stick out. */
function fit(b, area) {
  const width = Math.max(1, Math.min(Math.round(b.width), area.width));
  const height = Math.max(1, Math.min(Math.round(b.height), area.height));
  const x = Math.min(Math.max(Math.round(b.x), area.x), area.x + area.width - width);
  const y = Math.min(Math.max(Math.round(b.y), area.y), area.y + area.height - height);
  return { x, y, width, height };
}

/* Where a window goes now: { display, bounds (absolute, inside the screen's work area), full }, or null when its screen
   is not plugged in. `spot` is what the layout kept for it: { screen, x, y, width, height, full }. */
function where(layout, spot, displays) {
  const m = match(layout, displays);
  const d = m && m[spot.screen];
  if (!d) return null;
  const abs = { x: d.bounds.x + spot.x, y: d.bounds.y + spot.y, width: spot.width, height: spot.height };
  return { display: d.id, bounds: fit(abs, d.workArea || d.bounds), full: !!spot.full };
}

/* What a window's place is, to keep: its screen (the one it is most on) and its bounds relative to that screen. */
function spotOf(bounds, display, full) {
  return { screen: display.id, x: bounds.x - display.bounds.x, y: bounds.y - display.bounds.y,
    width: bounds.width, height: bounds.height, full: !!full };
}

/* The screen a rectangle is most on (as screen.getDisplayMatching does), for a test or a system without it. */
function mostOn(bounds, displays) {
  let best = displays[0], most = -1;
  for (const d of displays) {
    const b = d.bounds;
    const w = Math.max(0, Math.min(bounds.x + bounds.width, b.x + b.width) - Math.max(bounds.x, b.x));
    const h = Math.max(0, Math.min(bounds.y + bounds.height, b.y + b.height) - Math.max(bounds.y, b.y));
    if (w * h > most) { most = w * h; best = d; }
  }
  return best;
}

/* A name for a new layout: its screens, as "2 screens: 2560x1440, 1512x982". */
function named(displays) {
  const list = displays.map(screenOf).sort(order);
  return list.length === 1 ? `1 screen: ${size(list[0])}` : `${list.length} screens: ${list.map(size).join(', ')}`;
}

/* Keep the windows' places for the screens plugged in now: in the layout they match, or a new one. Answers the
   layouts, changed (a new list: the one given is not touched). `places` is { role: spot }. */
function save(layouts, displays, places, make = () => 'l' + Date.now().toString(36)) {
  const list = (layouts || []).map((l) => ({ ...l }));
  const at = list.find((l) => l === recognize(list, displays));
  const screens = displays.map(screenOf).sort(order);
  if (at) { at.screens = screens; at.windows = places; return list; }
  list.push({ id: make(), name: named(displays), screens, windows: places });
  return list;
}

/* Where a window of a role is last: kept as `last` in the layout (not `windows`, which opens a window with the screens).
   Used by the projector exposed on another screen: remembered whenever it is moved or closed. */
function remember(layouts, displays, role, spot, make = () => 'l' + Date.now().toString(36)) {
  const list = (layouts || []).map((l) => ({ ...l }));
  let at = list.find((l) => l === recognize(list, displays));
  if (!at) { at = { id: make(), name: named(displays), screens: displays.map(screenOf).sort(order), windows: {} }; list.push(at); }
  at.last = { ...(at.last || {}), [role]: spot };
  return list;
}

/* Where the exposed projector goes: the screen it was last on, else the first screen that is not `avoid` (the main
   window's). Null when there is no other screen: it never becomes a second window on the same screen. */
function exposeAt(layout, displays, avoid) {
  if (displays.length < 2) return null;
  const spot = layout && ((layout.last || {}).projector || (layout.windows || {}).projector);
  const at = spot && where(layout, spot, displays);
  if (at && at.display !== avoid) return at;
  const d = displays.filter((x) => x.id !== avoid).sort((a, b) => order(screenOf(a), screenOf(b)))[0];
  if (!d) return null;
  const a = d.workArea || d.bounds;
  return { display: d.id, bounds: fit({ x: a.x + 40, y: a.y + 40, width: Math.min(1200, a.width - 80), height: Math.min(900, a.height - 80) }, a), full: false };
}

/* The file's content, made sound: what a person or an older Swim wrote is read as far as it makes sense. */
function clean(data) {
  const ok = (n) => typeof n === 'number' && isFinite(n);
  const layouts = [];
  for (const l of (data && Array.isArray(data.layouts) ? data.layouts : [])) {
    if (!l || typeof l.id !== 'string' || !Array.isArray(l.screens)) continue;
    const screens = l.screens.filter((s) => s && s.id !== undefined && ok(s.x) && ok(s.y) && ok(s.width) && ok(s.height));
    const windows = {};
    for (const [role, s] of Object.entries(l.windows || {})) {
      if (ROLES[role] && s && s.screen !== undefined && ok(s.x) && ok(s.y) && ok(s.width) && ok(s.height)) windows[role] = { ...s, full: !!s.full };
    }
    const last = {};
    for (const [role, s] of Object.entries(l.last || {})) {
      if (ROLES[role] && s && s.screen !== undefined && ok(s.x) && ok(s.y) && ok(s.width) && ok(s.height)) last[role] = { ...s, full: !!s.full };
    }
    layouts.push({ id: l.id, name: typeof l.name === 'string' && l.name.trim() ? l.name.trim() : 'Screens', screens, windows, last });
  }
  return { layouts };
}

module.exports = { ROLES, screenOf, match, recognize, fit, where, spotOf, mostOn, named, save, remember, exposeAt, clean };
