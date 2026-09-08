export const normalizeAiAssistantId = (value) => {
  if (typeof value === 'number') {
    return Number.isSafeInteger(value) && value > 0 ? value : null
  }

  if (typeof value === 'string' && /^[1-9]\d*$/.test(value)) {
    const id = Number(value)
    return Number.isSafeInteger(id) ? id : null
  }

  return null
}
