/* The documents waiting for the next message are a place's, as its text is (web/dock.js): an annotation made in a thread
   stays in that thread when the owner goes to another workspace and back, and after a reload. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const dock = fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'dock.js'), 'utf8');
const part = dock.match(/function filesOf\(key\) \{[\s\S]*?\nfunction unfile\(item\) \{[\s\S]*?\n\}\n/)[0];

function page(store = new Map()) {
  const ctx = {
    F: { files: [], lists: new Map() }, revoked: [],
    URL: { revokeObjectURL: (u) => ctx.revoked.push(u) },
    localStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) },
  };
  vm.createContext(ctx);
  vm.runInContext(part + ';this.filesOf = filesOf; this.keepFiles = keepFiles; this.filed = filed; this.unfile = unfile;', ctx);
  return { ctx, store };
}

test('each place keeps its own documents', () => {
  const { ctx } = page();
  const a = ctx.filesOf('draft:one:t:A');
  a.push({ name: 'Annotation: test', id: 'u1', size: 3, type: 'text/markdown', more: ['u2.png'] });
  assert.equal(ctx.filesOf('draft:two:t:B').length, 0, 'another workspace starts empty');
  assert.equal(ctx.filesOf('draft:one:t:A').length, 1, 'back in the thread, the annotation is there');
  assert.equal(ctx.filesOf('draft:one:t:A'), a, 'the same list, so an upload in flight finishes into it');
});

test('uploaded ones are kept in the browser, the ones uploading are not', () => {
  const { ctx, store } = page();
  const a = ctx.filesOf('draft:one:t:A');
  a.push({ name: 'shot.png', id: 'u1', size: 3, type: 'image/png', preview: 'blob:x' }, { name: 'big.pdf', size: 9 });
  ctx.keepFiles();
  const again = page(store).ctx.filesOf('draft:one:t:A');   /* a reload */
  assert.deepEqual(JSON.parse(JSON.stringify(again)), [{ id: 'u1', name: 'shot.png', size: 3, type: 'image/png' }]);
  a.splice(0); ctx.keepFiles();
  assert.equal(store.has('files:draft:one:t:A'), false, 'an empty box leaves nothing behind');
});

test('an upload that ends after the owner left still lands in its place; one removed is forgotten', () => {
  const { ctx } = page();
  const item = { name: 'Annotation: x' };
  ctx.filesOf('draft:one:t:A').push(item);
  ctx.F.files = ctx.filesOf('draft:two');   /* the owner went elsewhere */
  assert.equal(ctx.filed(item), true);
  ctx.unfile(item);
  assert.equal(ctx.filed(item), false);
  assert.equal(ctx.filesOf('draft:one:t:A').length, 0);
});
