export function formatTestCaseText(value) {
  return (value ?? '').replace(/\r\n?|<br\s*\/?>/gi, '\n')
}

export function formatTestDevices(row) {
  const names = row.test_device_names ?? row.test_device_name?.split('、')
  return names?.join('\n') || '—'
}
