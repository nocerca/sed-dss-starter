import test from 'node:test';
import assert from 'node:assert/strict';
import { buildConfig } from '../deploy/openclaw-config.mjs';

const env = { OPENCLAW_GATEWAY_TOKEN: 't'.repeat(40) };

test('isolated agent and no tool/command/browser access', () => {
  const config = buildConfig(env);
  assert.deepEqual(config.tools.deny, ['*']);
  assert.deepEqual(config.agents.entries['sed-dss'].tools.deny, ['*']);
  assert.equal(config.tools.exec.mode, 'deny');
  assert.equal(config.tools.elevated.enabled, false);
  assert.equal(config.plugins.enabled, false);
  assert.equal(config.browser.enabled, false);
  assert.equal(config.commands.text, false);
  assert.equal(config.gateway.controlUi.enabled, false);
});

test('gateway requires authentication and no background model calls', () => {
  const config = buildConfig(env);
  assert.equal(config.gateway.auth.mode, 'token');
  assert.equal(config.gateway.http.endpoints.chatCompletions.enabled, true);
  assert.equal(config.agents.defaults.heartbeat.every, '0m');
  assert.equal(config.agents.defaults.compaction.memoryFlush.enabled, false);
  assert.deepEqual(config.agents.defaults.model.fallbacks, []);
  assert.equal(config.logging.level, 'silent');
});

test('missing or weak token prevents gateway launch', () => {
  for (const token of ['', 'short']) {
    assert.throws(() => buildConfig({ OPENCLAW_GATEWAY_TOKEN: token }));
  }
});

test('only the internal local backend is configured', () => {
  const config = buildConfig(env);
  assert.deepEqual(Object.keys(config.models.providers), ['local']);
  assert.equal(config.models.providers.local.baseUrl, 'http://local-model:8080/v1');
  assert.deepEqual(config.agents.defaults.model.fallbacks, []);
  for (const backend of ['yandex', 'gigachat', 'zai', 'unknown']) {
    assert.throws(() => buildConfig({ ...env, MODEL_BACKEND: backend }));
  }
});
