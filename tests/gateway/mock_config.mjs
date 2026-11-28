// Test-only endpoint substitution. The network is internal and has no Internet egress.
import { buildConfig as buildBaseConfig } from './base-config.mjs';
export function buildConfig(env) {
  const config = buildBaseConfig(env);
  config.models.providers.local.baseUrl = 'http://mock-model:8002/v1';
  return config;
}
