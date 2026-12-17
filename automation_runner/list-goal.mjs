// Extract operands from the frozen case. The model can locate the picker, never
// invent an option to select or turn a test-data value into a click target.
function newName(data) {
  const names = []
  const nameField = /^(?:[\u4e00-\u9fff]{0,12}名称|库名|name)$/i
  const text = String(data ?? '').trim()
  if (text.startsWith('{')) {
    try {
      for (const [key, value] of Object.entries(JSON.parse(text))) {
        if (nameField.test(key) && typeof value === 'string') names.push(value)
      }
    } catch { return }
  } else {
    for (const row of text.split(/\r?\n|<br\s*\/?>/i)) {
      const pair = row.trim().match(/^([^\s:：=]+)(?:\s*[:：=]\s*|\s+)(.+)$/)
      if (pair && nameField.test(pair[1])) names.push(pair[2].trim())
    }
  }
  if (names.length === 1 && names[0].trim() && !/[\u0000-\u001f]/.test(names[0])) return names[0]
}

export function listGoal(testCase) {
  const mode = testCase.policy?.preparation?.list_mode
  if (!mode) return
  const lines = testCase.preconditions.split(/[\r\n。；]+|<br\s*\/?>/i)
    .map(row => row.trim().replace(/^\d+[.、)）]\s*/, '')).filter(Boolean)
  const absent = new Set()
  const choices = new Set()
  let record = false
  for (const line of lines) {
    if (/列表|清单/.test(line) && /没有|不(?:存在|含|包含)|未(?:包含|出现)/.test(line)) {
      const quoted = [...line.matchAll(/[“「"]([^”」"\r\n]{1,128})[”」"]/g)]
      if (quoted.length === 1) absent.add(quoted[0][1])
      else if (quoted.length > 1) return { error: '待核对名称不唯一，请逐行填写需要确认不存在的名称。' }
      else if (/本次新名称|测试数据中(?:的)?(?:新)?名称/.test(line)) {
        const name = newName(testCase.test_data)
        if (!name) return { error: '无法从测试数据中确定唯一的名称，请填写名称字段。' }
        absent.add(name)
      }
    }
    if (/记录.{0,20}(?:清单|列表|总数|数量)|保存.{0,16}总数/.test(line)) record = true
    const choice = line.match(/^(?:右侧|左侧|顶部)?(?:当前([\u4e00-\u9fffA-Za-z ]{0,14}?)(?:为|是|选中)|已选中)\s*[“「"]([^”」"]{1,40})[”」"](?:$|[，,])/)
    if (choice && !/不|未|非|禁|无|设备|连接|传感器|权限|用户|账号|激光|机器人|硬件|网络|标定|模式|参数|开关|状态|页面|窗口|密码|端口|电源/.test(choice[1] || '') &&
        !/禁止|不要|不得|不能|不允许|不可|无需/.test(line)) {
      choices.add(choice[2])
    }
  }
  if (choices.size > 1) return { error: '存在多个待选目标，请拆分前置条件或事先选好目标。' }
  if (choices.size || absent.size || record) return { mode, absent: [...absent], selected: [...choices][0], record }
}

export function checkList(goal, snapshot) {
  const existing = goal.absent.find(name => snapshot.items.includes(name))
  if (existing) return '列表中已存在「' + existing + '」，未删除或覆盖已有记录。'
  if (goal.selected && snapshot.current !== goal.selected) {
    if (!snapshot.items.includes(goal.selected)) return '已遍历完整列表，未找到「' + goal.selected + '」，未新建记录。'
    if (goal.mode !== 'select') return '当前为「' + snapshot.current + '」，列表权限为只读，需预先选择「' + goal.selected + '」。'
  }
}

// Resolve only complete, standalone clauses over this case's verified list.
// Compound clauses (including JOB requirements) still need a live check.
export function listFact(rule, goal, snapshot) {
  if (!snapshot || !goal || rule.field !== 'preconditions' ||
      !snapshot.items.length || snapshot.count !== snapshot.items.length ||
      new Set(snapshot.items).size !== snapshot.count || !snapshot.items.includes(snapshot.current)) return
  const text = rule.text.trim().replace(/^\d+[.、．)）]\s*/, '').replace(/[。；]$/, '').trim()
  if (goal.record && /^(?:已)?(?:记录|保存)(?:了)?(?:原始?|当前)?(?:工件库|库名|名称|选项)?(?:清单|列表)(?:和|及|与)总数\s*N$/i.test(text)) {
    return '已记录清单，N = ' + snapshot.count
  }
  const literal = text.match(/^(?:工件库|库名|名称|选项)?(?:列表|清单)(?:里|中|内)?(?:没有|不存在|不含|不包含|未包含|未出现)[“「"]([^”」"]{1,128})[”」"]$/)
  const fromData = /^(?:本次新名称|测试数据中(?:的)?(?:新)?名称)在(?:工件库)?(?:列表|清单)(?:里|中|内)?不存在$/.test(text)
  const name = literal?.[1] ?? (fromData && goal.absent.length === 1 ? goal.absent[0] : undefined)
  if (name && goal.absent.includes(name) && !snapshot.items.includes(name)) {
    return '清单共 ' + snapshot.count + ' 项，不含「' + name + '」'
  }
}

export function comparisonRule(expected) {
  const clause = expected.split(/[\n。；]+|<br\s*\/?>/i).find(line =>
    /(?:列表|清单|总数|数量|选项).{0,30}(?:不变|相同|一致|未变|仍为|原来|原有|原始|\bN\b)/i.test(line))
  if (!clause) return
  const count = clause.match(/\bN\b(?:\s*([+＋\-−])\s*(\d+))?/i)
  const delta = count?.[1] ? (/[+＋]/.test(count[1]) ? 1 : -1) * Number(count[2]) : 0
  const same = !delta && /(?:清单|列表|选项).{0,20}(?:不变|未变|一致|相同|仍为原来|仍为原有)/.test(clause)
  return { same, delta: count ? delta : undefined }
}

export function compareList(before, after) {
  const same = before.items.length === after.items.length && before.items.every(name => after.items.includes(name))
  return {
    same, before: before.items.length, after: after.items.length,
    previous: before.current, current: after.current,
    added: after.items.filter(name => !before.items.includes(name)),
    removed: before.items.filter(name => !after.items.includes(name)),
  }
}
