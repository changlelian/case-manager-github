// Midscene constructs a client even with a custom transport. Use inert values:
// only the task-bound callback below can reach the platform or a real model.
export function platformModelOptions(model, invoke) {
  if (model?.error) throw new Error(model.error)
  if (!model?.name || !model.family) {
    throw new Error('未收到平台视觉模型配置，请检查平台版本和「AI模型管理」中的当前模型。')
  }
  return {
    // Configure only model identity and the isolated transport. Midscene
    // supplies protocol, streaming, parsing retries and the request deadline.
    modelConfig: {
      MIDSCENE_MODEL_NAME: model.name,
      MIDSCENE_MODEL_FAMILY: model.family,
      MIDSCENE_MODEL_BASE_URL: 'http://127.0.0.1:1/v1',
      MIDSCENE_MODEL_API_KEY: 'platform-managed',
    },
    createOpenAIClient: (_client, clientOptions) => ({
      chat: {
        completions: {
          create: (completion, options) => invoke(completion, options?.signal, clientOptions.timeout),
        },
      },
    }),
  }
}
