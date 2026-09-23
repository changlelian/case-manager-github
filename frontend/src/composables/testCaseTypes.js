export const caseTypeOptions = (types, { includeDisabledCode = '' } = {}) =>
  types
    .filter(type => type.is_enabled || type.code === includeDisabledCode)
    .map(type => ({
      label: type.is_enabled ? type.name : `${type.name}（已停用）`,
      value: type.code,
      disabled: !type.is_enabled,
    }))

export const defaultCaseType = types =>
  types.find(type => type.is_default && type.is_enabled)?.code || ''
