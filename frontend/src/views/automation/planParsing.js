export function parseScopes(items, current, matches) {
  const scopes = []
  if (current) scopes.push({ key: 'current', label: '当前用例 #' + current.id, rows: [current] })
  if (matches.length && matches.length < items.length) {
    scopes.push({ key: 'filtered', label: '当前筛选结果', rows: matches })
  }
  const pending = items.filter(row => row.state === 'pending' || row.state === 'stale')
  if (pending.length && pending.length < items.length) {
    scopes.push({ key: 'pending', label: '仅未解析或已变更', rows: pending })
  }
  scopes.push({ key: 'all', label: '全部用例', rows: items })
  return scopes
}

// The model endpoint accepts one case per revision. Original parsing is atomic for the entire selection.
export async function parseRows(rows, method, revision, send, stopped = () => false) {
  const size = method === 'ai' ? 1 : rows.length
  for (let i = 0; i < rows.length && !stopped(); i += size) {
    const batch = rows.slice(i, i + size)
    const result = await send({
      method, revision, cases: batch.map(row => row.id),
      replace_existing: batch.some(row => row.state === 'ready'),
    })
    revision = result.revision
  }
}
