'use strict';
/* Sub-threads under the thread they came from, in every list of threads (swim/web/inbox.js: threadFamilies). */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/inbox.js'), 'utf8');
const pick = (name) => { const a = src.indexOf(`function ${name}`); let i = src.indexOf('{', a), n = 0; do { if (src[i] === '{') n++; else if (src[i] === '}') n--; i++; } while (n); return src.slice(a, i); };
const T = new Function(`${pick('bgQuiet')}; ${pick('threadFamilies')}; ${pick('familySections')}; return { threadFamilies, familySections };`)();
const t = (id, updated, parent, more = {}) => ({ id, updated: `2026-12-${String(updated).padStart(2, "0")}`, parent, ...more });
const ids = (fams) => fams.map((f) => f.rows.map(([x, d]) => `${x.id}${d ? ':' + d : ''}`).join(' '));

test('a sub-thread sits under its parent, the family where its newest member is', () => {
  const every = [t('c', 10, 'p'), t('x', 9), t('g', 8, 'c'), t('p', 1)];
  assert.deepStrictEqual(ids(T.threadFamilies(every)), ['p c:1 g:2', 'x']);
});
test('a parent the list left out comes back; an archived one (not in every) leaves the sub-thread alone', () => {
  const every = [t('c', 10, 'p'), t('x', 9), t('p', 1)], orphan = t('o', 5, 'gone');
  assert.deepStrictEqual(ids(T.threadFamilies([every[0], every[1], orphan], [...every, orphan])), ['p c:1', 'x', 'o']);
});
test('a quiet background thread shows only under its parent; one that needs the owner, or loud, stands on its own', () => {
  const every = [t('b', 10, 'p', { background: true }), t('lone', 9, null, { background: true }), t('asks', 8, null, { background: true, needs_you: true }), t('p', 1)];
  assert.deepStrictEqual(ids(T.threadFamilies(every)), ['asks', 'p b:1']);
  assert.deepStrictEqual(ids(T.threadFamilies([every[3]], every)), ['p b:1'], 'under its parent even when the list left it out');
  assert.deepStrictEqual(ids(T.threadFamilies(every, every, (x) => x.id === 'lone')), ['lone', 'asks', 'p b:1']);
});
test('a run of a series sits under the thread it reports to, as a quiet sub-thread', () => {
  const every = [t('r', 10, null, { background: true, reports: { thread: 'h' } }), t('h', 1, null, { background: true, needs_you: true })];
  assert.deepStrictEqual(ids(T.threadFamilies(every)), ['h r:1']);
});
test('sections: a family goes whole to the most pressing section of its members', () => {
  const every = [t('c', 10, 'p', { run: true }), t('x', 9), t('p', 1)];
  const [work, rest] = T.familySections(every, [(x) => x.run, () => true]);
  assert.deepStrictEqual([ids(work), ids(rest)], [['p c:1'], ['x']]);
});
const stubs = `const isToday = (iso) => new Date(iso).toDateString() === new Date().toDateString();
    const esc = (s) => String(s), when = () => '', threadAt = (t) => t.id, archLine = (t, r) => r, agentName = () => 'Main';
    const ctxBadge = () => '', countBadge = () => '', projBadge = () => '', artBadge = () => '', threadLook = () => 'open';
    const whyIcon = () => '', readyTag = () => '', mailRow = (c) => '<i>' + c.key + '</i>', Life = { icon: () => '' };
    const ASKS = 7 * 24 * 3600 * 1000, ALERTS_OPEN = false;
    const alertKind = (c) => c.from + '|' + String(c.subject).replace(/[\\d]+/g, '');`;
const rowsFn = () => new Function(`${stubs} ${pick('forYou')}; ${pick('alertRows')}; ${pick('bgQuiet')}; ${pick('bgTag')}; ${pick('threadFamilies')}; ${pick('familySections')}; ${pick('inboxRows')}; return inboxRows;`)();
test('Home list: a thread or a mail of today is under Today, an older one under Earlier', () => {
  const inboxRows = rowsFn();
  const now = new Date().toISOString(), old = '2020-01-01T10:00:00Z';
  const th = (id, updated) => ({ id, updated, title: id, from: 'Main', preview: '' });
  const html = inboxRows([th('fresh', now), th('stale', old)], [{ key: 'newmail', date: now }, { key: 'oldmail', date: old }]);
  const today = html.slice(html.indexOf('>Today<'), html.indexOf('>Earlier<')), earlier = html.slice(html.indexOf('>Earlier<'));
  assert.ok(today.includes('data-go="fresh"') && today.includes('newmail'), 'today\'s thread and mail under Today');
  assert.ok(earlier.includes('data-go="stale"') && earlier.includes('oldmail'), 'older ones under Earlier');
  assert.ok(!today.includes('stale') && !earlier.includes('fresh'));
});

test('Home list: For you ranks a person waiting, then a reply ready, then an agent\'s question; a refused tool and the nightly pass stay below', () => {
  const inboxRows = rowsFn();
  const now = new Date().toISOString(), old = '2020-01-01T10:00:00Z';
  const th = (id, more = {}) => ({ id, updated: now, title: id, from: 'Main', preview: '', ...more });
  const html = inboxRows(
    [th('asks', { needs_you: true, why: 'reply' }), th('lock', { needs_you: true, why: 'lock' }), th('night', { needs_you: true, why: 'reply', nightly: true }),
     th('forgot', { needs_you: true, why: 'reply', updated: old })],
    [{ key: 'ready', date: now, attn: 'you', draft: 't9' }, { key: 'human', date: old, attn: 'you' },
     { key: 'build1', date: now, attn: 'alert', from: 'Railway', subject: 'Build failed 1' }, { key: 'build2', date: old, attn: 'alert', from: 'Railway', subject: 'Build failed 2' }]);
  const you = html.slice(html.indexOf('>For you<'), html.indexOf('Alerts'));
  assert.ok(you.indexOf('human') < you.indexOf('ready') && you.indexOf('ready') < you.indexOf('data-go="asks"'), 'person, reply ready, then the agent');
  for (const x of ['lock', 'night', 'forgot', 'build']) assert.ok(!you.includes(x), x + ' is not For you');
  const alerts = html.slice(html.indexOf('Alerts'), html.indexOf('>Today<'));
  assert.ok(alerts.includes('build1') && !alerts.includes('build2'), 'the same alert once');
  assert.ok(html.slice(html.indexOf('>Today<')).includes('data-go="lock"'));
});
