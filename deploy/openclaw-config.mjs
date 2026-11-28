/** Pinned OpenClaw 2026.9.3 configuration; no host files or corpus mounts. */
export function buildConfig(env) {
  const token = env.OPENCLAW_GATEWAY_TOKEN;
  if (!token || token.length < 32) {
    throw new Error('Нужен OPENCLAW_GATEWAY_TOKEN длиной не менее 32 символов');
  }
  if (env.MODEL_BACKEND && env.MODEL_BACKEND !== 'local') {
    throw new Error('Поддерживается только локальная модель');
  }
  const backend = 'local';
  const modelId = 'Qwen2.5-1.5B-Instruct';
  const provider = { baseUrl: 'http://local-model:8080/v1', apiKey: 'local-internal' };
  return {
    gateway: {
      mode: 'local', bind: 'lan', port: 18789,
      auth: { mode: 'token', token },
      controlUi: { enabled: false },
      http: { endpoints: { chatCompletions: { enabled: true } } },
    },
    logging: { level: 'silent', consoleLevel: 'silent' },
    discovery: { mdns: { mode: 'off' } },
    plugins: { enabled: false },
    browser: { enabled: false },
    commands: {
      native: false, nativeSkills: false, text: false, bash: false,
      config: false, debug: false, restart: false,
    },
    tools: {
      deny: ['*'], exec: { mode: 'deny' }, elevated: { enabled: false },
      agentToAgent: { enabled: false }, sessions: { visibility: 'self' },
      web: { search: { enabled: false }, fetch: { enabled: false } },
    },
    agents: {
      defaults: {
        model: { primary: `${backend}/${modelId}`, fallbacks: [] },
        models: { [`${backend}/${modelId}`]: {
          streaming: false,
        } },
        thinkingDefault: 'off',
        workspace: '/home/node/.openclaw/workspace',
        skipBootstrap: true, contextInjection: 'never',
        startupContext: { enabled: false },
        heartbeat: { every: '0m' },
        compaction: { memoryFlush: { enabled: false } },
        // CPU inference has a bounded, longer wait limit.
        timeoutSeconds: 600,
      },
      entries: { 'sed-dss': { tools: { deny: ['*'] }, skills: [] } },
    },
    session: {
      maintenance: {
        mode: 'enforce', pruneAfter: '1h', maxEntries: 100,
        resetArchiveRetention: '1h', maxDiskBytes: '32mb', highWaterBytes: '24mb',
      },
    },
    models: {
      mode: 'replace',
      catalogRefresh: { enabled: false },
      providers: {
        [backend]: {
          ...provider, api: 'openai-completions',
          timeoutSeconds: 600,
          models: [{
            id: modelId, name: 'Локальная Qwen',
            reasoning: false, input: ['text'], contextWindow: 32000, maxTokens: 1600,
            compat: {
              supportsStore: false, supportsDeveloperRole: false,
              supportsReasoningEffort: false, supportsUsageInStreaming: false,
              maxTokensField: 'max_tokens',
              supportsTools: false, requiresStringContent: true, strictMessageKeys: true,
            },
          }],
        },
      },
    },
  };
}
