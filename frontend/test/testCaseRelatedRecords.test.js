import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import test from 'node:test'
import { parse as parseTemplate } from '@vue/compiler-dom'
import { parse as parseSfc } from '@vue/compiler-sfc'

const apiPath = fileURLToPath(new URL('../src/api/testcases.js', import.meta.url))
const formPath = fileURLToPath(new URL('../src/views/testcases/TestCaseForm.vue', import.meta.url))

const hasClass = (node, className) => node.type === 1 && node.props.some(
  (prop) => prop.type === 6 && prop.name === 'class' && prop.value?.content.split(/\s+/).includes(className)
)

const findElement = (node, predicate) => {
  if (predicate(node)) return node
  for (const child of node.children || []) {
    const found = findElement(child, predicate)
    if (found) return found
  }
  return null
}

test('places related records last in the detail scroll area, outside the disabled case form', () => {
  const source = readFileSync(formPath, 'utf8')
  const { descriptor } = parseSfc(source)
  const template = parseTemplate(descriptor.template.content)
  const detailScroll = findElement(template, (node) => hasClass(node, 'dialog-content'))

  assert.ok(detailScroll, 'detail scroll container exists')
  const sections = detailScroll.children.filter((node) => node.type === 1)
  assert.equal(sections[0].tag, 'el-form')
  assert.ok(hasClass(sections[1], 'ai-context-section'))
  assert.ok(hasClass(sections[2], 'related-records-section'))
  assert.equal(sections.length, 3)

  const commentInput = findElement(sections[2], (node) => node.type === 1 && node.tag === 'el-input' && node.props.some(
    (prop) => prop.type === 7 && prop.name === 'model' && prop.exp?.content === 'newComment'
  ))
  assert.ok(commentInput, 'member note editor is outside the disabled case form')
  assert.match(source, /const canComment = computed\(\(\) => Boolean\(isExistingTestCase\.value\)\)/)
})

test('keeps member notes available in view mode and loads case logs page by page', () => {
  const apiSource = readFileSync(apiPath, 'utf8')
  const formSource = readFileSync(formPath, 'utf8')

  assert.match(apiSource, /export const getTestCaseLogs = \(id, params = \{\}\) =>/)
  assert.match(formSource, /const canComment = computed\(\(\) => Boolean\(isExistingTestCase\.value\)\)/)
  assert.match(formSource, /const logsTotal = ref\(0\)/)
  assert.match(formSource, /const hasMoreLogs = computed\(\(\) => logs\.value\.length < logsTotal\.value\)/)
  assert.match(formSource, /const caseId = props\.testCaseId[\s\S]*?getTestCaseLogs\(caseId, \{ limit: logsPageSize, offset \}\)/)
  assert.match(formSource, /const loadMoreLogs = \(\) => fetchLogs\(\{ append: true \}\)/)
  assert.match(formSource, /@click="loadMoreLogs"/)
})

test('renders change records as compact localized timeline events', () => {
  const formSource = readFileSync(formPath, 'utf8')

  assert.match(formSource, /const logActionLabels = \{[\s\S]*Update: '更新用例'/)
  assert.match(formSource, /const logFieldLabels = \{[\s\S]*assigned_to: '执行人'/)
  assert.match(formSource, /const getLogDetails = \(content\) =>/)
  assert.match(formSource, /class="log-event"/)
  assert.match(formSource, /class="log-change-row"/)
  assert.match(formSource, /v-if="hasMoreLogs"/)
  const logContainerStyles = formSource.match(/\.log-container\s*\{[\s\S]*?\n\}/)?.[0] || ''

  assert.match(logContainerStyles, /padding:\s*0/)
  assert.doesNotMatch(logContainerStyles, /max-height:\s*300px/)
  assert.doesNotMatch(formSource, /<el-card class="log-card">/)
})
