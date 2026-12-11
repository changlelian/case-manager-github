export function formatTestCaseText(value) {
  return (value ?? '').replace(/\r\n?|<br\s*\/?>/gi, '\n')
}
