'use strict';
/* desktop/profiles.js: one partition per workspace and profile, and which one a workspace shows. */
const test = require('node:test');
const assert = require('node:assert');
const os = require('os');
const fs = require('fs');
const path = require('path');
const profiles = require('../../desktop/profiles');

test('each pair (workspace, profile) has its own partition, the own ones as before', () => {
  assert.strictEqual(profiles.partition('zero'), 'persist:browser');
  assert.strictEqual(profiles.partition('garden'), 'persist:browser-garden');
  assert.strictEqual(profiles.partition('garden', 'chrome-profile-1'), 'persist:browser-garden.chrome-profile-1');
  assert.strictEqual(profiles.partition('zero', 'chrome-default'), 'persist:browser.chrome-default');
  assert.notStrictEqual(profiles.partition('garden', 'a'), profiles.partition('garden', 'b'));
});

test('a workspace shows its choice while offered, else the first ticked, else its own', () => {
  assert.strictEqual(profiles.pick(undefined, ['a', 'b']), 'a');   /* nothing chosen: the first ticked */
  assert.strictEqual(profiles.pick('b', ['a', 'b']), 'b');
  assert.strictEqual(profiles.pick('', ['a', 'b']), '');            /* Swim's own, chosen */
  assert.strictEqual(profiles.pick('c', ['a', 'b']), 'a');          /* unticked since */
  assert.strictEqual(profiles.pick('c', []), '');
  assert.strictEqual(profiles.pick(undefined, []), '');
  assert.strictEqual(profiles.pick('c', null), 'c');                /* the plan not read yet: the choice trusted */
});

test('the choice is kept between launches', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'swim-profiles-'));
  profiles.load(dir);
  assert.strictEqual(profiles.choiceOf('garden'), undefined);
  profiles.choose('garden', 'chrome-profile-1');
  profiles.choose('zero', '');
  profiles.load(dir);
  assert.strictEqual(profiles.choiceOf('garden'), 'chrome-profile-1');
  assert.strictEqual(profiles.choiceOf('zero'), '');
});
