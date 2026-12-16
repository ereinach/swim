'use strict';
/* The Tools list's words (swim/web/approvals.js, toolSays): where a tool's value comes from at the slider's notch,
   and an Always accept that goes further than it. The table is the server's (permissions.LEVELS). */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/approvals.js'), 'utf8');
const body = src.slice(src.indexOf('const PREF ='), src.indexOf('/* The workspace\'s own Always accept'));
const MODE = { acceptEdits: ['Careful'], auto: ['Balanced'], bypassPermissions: ['Broad'], evil: ['Free'] };
const { toolSays } = new Function('MODE', `${body}; return { toolSays };`)(MODE);
const READS = { Read: 'level', Grep: 'level', Glob: 'level' };
const LEVELS = {
  default: { tools: READS, else: 'ask' },
  acceptEdits: { tools: { ...READS, Edit: 'folder', Write: 'folder' }, else: 'ask' },
  auto: { tools: READS, else: 'judge' },
  bypassPermissions: { tools: {}, else: 'level' },
  evil: { tools: {}, else: 'level' },
};

test('an Always accept saved here goes further than Careful, and says so', () => {
  const say = toolSays('Write', { Write: 'allow' }, {}, 'acceptEdits', LEVELS, false);
  assert.strictEqual(say.further, true);
  assert.strictEqual(say.from, 'saved here');
  assert.match(say.text, /goes further than Careful/);
});
test('one from Settings is marked, but not the workspace\'s to reset', () => {
  const say = toolSays('Bash', {}, { Bash: 'allow' }, 'acceptEdits', LEVELS, false);
  assert.strictEqual(say.further, false);
  assert.strictEqual(say.flagged, true);
  assert.match(say.text, /same as everywhere/);
  assert.strictEqual(toolSays('Bash', { Bash: 'allow' }, { Bash: 'allow' }, 'acceptEdits', LEVELS, true).further, true);   /* Zero's own */
});
test('at Free and Broad every tool is accepted by the level', () => {
  for (const mode of ['evil', 'bypassPermissions']) {
    const say = toolSays('Bash', {}, {}, mode, LEVELS, false);
    assert.strictEqual(say.from, 'slider');
    assert.strictEqual(say.further, false);
    assert.match(say.text, /Accepted by (Free|Broad)/);
  }
});
test('a tool with nothing saved says what the notch does with it', () => {
  assert.match(toolSays('Bash', {}, {}, 'auto', LEVELS, false).text, /Balanced's judge/);
  assert.match(toolSays('Bash', {}, {}, 'acceptEdits', LEVELS, false).text, /asks you every time · from the slider/);
  assert.match(toolSays('Edit', {}, {}, 'acceptEdits', LEVELS, false).text, /inside the thread's folder/);
  assert.match(toolSays('Read', { Read: 'allow' }, {}, 'acceptEdits', LEVELS, false).text, /Accepted by Careful/);
});
test('Never accept holds at every notch', () => {
  const say = toolSays('Bash', { Bash: 'deny' }, {}, 'evil', LEVELS, false);
  assert.match(say.text, /^Never accept · saved for this workspace/);
});
