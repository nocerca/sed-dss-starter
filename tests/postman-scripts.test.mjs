import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const collection = JSON.parse(fs.readFileSync(new URL('./postman/SED-DSS.postman_collection.json', import.meta.url), 'utf8'));
const items = collection.item.flatMap(folder => folder.item);
test('new analysis gets a fresh operation key; replay preserves it', () => {
  const requests = items.filter(item => item.request.body?.formdata);
  let count = 0;
  const keys = new Map();
  const pm = { collectionVariables: { set: (k,v) => keys.set(k,v) }, variables: { replaceIn: () => `synthetic-${++count}` } };
  const before = requests[0].event.find(e => e.listen === 'prerequest').script.exec.join('\n');
  vm.runInNewContext(before, { pm });
  const first = keys.get('analysis_key');
  assert.ok(!requests[1].event.some(e => e.listen === 'prerequest'));
  vm.runInNewContext(before, { pm });
  assert.notEqual(keys.get('analysis_key'), first);
});
test('deletion stays opt-in', () => {
  const item = items.find(item => item.request.method === 'DELETE');
  const code = item.event.find(e => e.listen === 'prerequest').script.exec.join('\n');
  for (const value of [undefined, 'false', true, 'true']) {
    let skipped = false;
    vm.runInNewContext(code, { pm: { environment: { get: () => value }, execution: { skipRequest: () => { skipped = true; } } } });
    assert.equal(skipped, value !== 'true');
  }
});
