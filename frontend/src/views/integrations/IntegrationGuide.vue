<template>
  <section class="integration-guide" @click="navigateGuideLink">
    <article ref="guideContent" class="guide-content" v-html="guide.html" @click="copyCodeBlock"></article>

    <aside class="guide-sidebar">
      <nav class="guide-toc" aria-label="文档目录">
        <h2>目录</h2>
        <ul>
          <li v-for="section in guide.sections" :key="section.id">
            <a :href="`#${section.id}`" :aria-current="route.hash === `#${section.id}` ? 'location' : undefined">
              {{ section.label }}
            </a>
            <ul v-if="section.children.length" class="guide-subsections">
              <li v-for="entry in section.children" :key="entry.id">
                <a :href="`#${entry.id}`" :aria-current="route.hash === `#${entry.id}` ? 'location' : undefined">
                  {{ entry.label }}
                </a>
              </li>
            </ul>
          </li>
        </ul>
      </nav>
      <div class="guide-reference">
        <a v-if="channel === 'api'" href="/api/external/docs/" target="_blank" rel="noopener">
          OpenAPI 调试 <el-icon aria-hidden="true"><TopRight /></el-icon>
        </a>
        <template v-else>
          <div class="guide-address-header">
            <span>本站 MCP 地址</span>
            <button type="button" class="guide-copy" @click="copyText(mcpUrl, '已复制 MCP 地址')">复制地址</button>
          </div>
          <code>{{ mcpUrl }}</code>
        </template>
      </div>
    </aside>
  </section>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { TopRight } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import { apiGuideId, apiGuideLanguages, apiGuidePath, guideHeadingId } from './guideNavigation'
import apiMarkdown from '../../../../docs/external-testcase-api.md?raw'
import pythonMarkdown from '../../../../docs/external-api-python.md?raw'
import cppMarkdown from '../../../../docs/external-api-cpp.md?raw'
import csharpMarkdown from '../../../../docs/external-api-csharp.md?raw'
import phpMarkdown from '../../../../docs/external-api-php.md?raw'
import mcpMarkdown from '../../../../mcp_bridge/README.md?raw'
import windowsMarkdown from '../../../../docs/mcp-windows-lan-deployment.md?raw'

const props = defineProps({
  channel: { type: String, required: true },
  language: { type: String, default: '' }
})

const route = useRoute()
const router = useRouter()
const guideContent = ref(null)
const mcpUrl = new URL('/mcp', window.location.origin).href
const markdown = new MarkdownIt({ html: false })
const languageLabels = {
  bash: 'Shell', powershell: 'PowerShell', http: 'HTTP', json: 'JSON', nginx: 'Nginx',
  python: 'Python', cpp: 'C++', cmake: 'CMake', csharp: 'C#', php: 'PHP'
}

for (const rule of ['fence', 'code_block']) {
  const renderCode = markdown.renderer.rules[rule]
  markdown.renderer.rules[rule] = (tokens, index, options, env, self) => {
    const language = tokens[index].info.trim().split(/\s+/)[0]
    const label = markdown.utils.escapeHtml(languageLabels[language] ?? (language === 'text' ? '' : language)) || '示例'
    const code = renderCode(tokens, index, options, env, self)
    return `<div class="code-block"><div class="code-toolbar"><span>${label}</span><button type="button" class="guide-copy copy-code">复制代码</button></div>${code}</div>\n`
  }
}
markdown.renderer.rules.table_open = () => '<div class="table-scroll"><table>\n'
markdown.renderer.rules.table_close = () => '</table></div>\n'
const languageSources = { python: pythonMarkdown, cpp: cppMarkdown, csharp: csharpMarkdown, php: phpMarkdown }
const documents = {
  'external-testcase-api.md': { id: apiGuideId, path: apiGuidePath, source: apiMarkdown },
  ...Object.fromEntries(apiGuideLanguages.map(({ id, path }) => [
    `external-api-${id}.md`,
    { id: `${apiGuideId}-${id}`, path, source: languageSources[id] }
  ])),
  'README.md': { id: 'mcp-guide', path: '/integrations/mcp', source: mcpMarkdown },
  'mcp-windows-lan-deployment.md': { id: 'mcp-windows', path: '/integrations/mcp', source: windowsMarkdown }
}

function resolveDocumentLink(href, currentDocument) {
  const [file, hash] = href.split('#')
  const document = file ? documents[file.split('/').pop()] : currentDocument
  return document ? `${document.path}#${guideHeadingId(document.id, hash && decodeURIComponent(hash))}` : href
}

function renderGuide(files) {
  const sections = []
  const html = files.map((file, fileIndex) => {
    const env = {}
    const tokens = markdown.parse(file.source, env)
    for (const [index, token] of tokens.entries()) {
      if (token.type === 'heading_open') {
        const label = tokens[index + 1].content
        const id = guideHeadingId(file.id, token.tag === 'h1' ? '' : label)
        token.attrSet('id', id)
        const level = Number(token.tag.slice(1)) + Number(fileIndex > 0)
        if (level === 2) sections.push({ id, label, children: [] })
        if (level === 3) sections.at(-1)?.children.push({ id, label })
      }
      if (fileIndex > 0 && (token.type === 'heading_open' || token.type === 'heading_close')) {
        token.tag = `h${Math.min(6, Number(token.tag.slice(1)) + 1)}`
      }
      for (const child of token.children || []) {
        if (child.type === 'link_open') {
          child.attrSet('href', resolveDocumentLink(child.attrGet('href'), file))
        }
      }
    }
    return markdown.renderer.render(tokens, markdown.options, env)
  }).join('')

  return { sections, html: DOMPurify.sanitize(html) }
}

const guide = computed(() => renderGuide(props.channel === 'api'
  ? [documents[props.language ? `external-api-${props.language}.md` : 'external-testcase-api.md']]
  : [documents['README.md'], documents['mcp-windows-lan-deployment.md']]))

function copyWithSelection(value) {
  const previouslyFocused = document.activeElement
  const field = document.createElement('textarea')
  field.value = value
  field.readOnly = true
  field.style.cssText = 'position:fixed;inset:0 auto auto 0;opacity:0;pointer-events:none;'
  document.body.append(field)
  try {
    field.select()
    return document.execCommand('copy')
  } finally {
    field.remove()
    previouslyFocused?.focus({ preventScroll: true })
  }
}

async function copyText(value, successMessage) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value)
      ElMessage.success(successMessage)
      return
    }
  } catch {
    // Try selection-based copying when browser permissions restrict the Clipboard API.
  }

  try {
    if (copyWithSelection(value)) {
      ElMessage.success(successMessage)
      return
    }
  } catch {
    // The visible source remains selectable if both clipboard methods fail.
  }
  ElMessage.error('复制失败，请选中文本手动复制。')
}

function copyCodeBlock(event) {
  const button = event.target.closest('button.copy-code')
  const code = button?.closest('.code-block')?.querySelector('pre > code')
  if (code) copyText(code.textContent, '已复制代码')
}

function scrollToHeading(hash) {
  if (!hash) return
  guideContent.value?.querySelector(`#${CSS.escape(hash.slice(1))}`)?.scrollIntoView({ block: 'start' })
}

watch([() => route.path, () => route.hash, guideContent], ([path, hash, content], [previousPath, previousHash]) => {
  if (hash) scrollToHeading(hash)
  else if (path !== previousPath || previousHash) content?.scrollIntoView({ block: 'start' })
}, { flush: 'post' })

async function navigateGuideLink(event) {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  const anchor = event.target.closest('a[href]')
  if (!anchor || anchor.origin !== window.location.origin || !anchor.hash) return
  if (!Object.values(documents).some(document => document.path === anchor.pathname)) return

  event.preventDefault()
  const destination = router.resolve(anchor.pathname + anchor.hash)
  const navigate = destination.path === route.path ? router.replace : router.push
  await navigate(destination.fullPath)
  await nextTick()
  scrollToHeading(destination.hash)
}
</script>

<style scoped>
.integration-guide {
  --guide-ink: #17263c;
  --guide-text: #38475b;
  --guide-muted: #52647b;
  --guide-line: #e3e9f1;
  --guide-link: #215c9e;
  --guide-soft: #f5f8fc;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(176px, 216px);
  align-items: start;
  gap: clamp(20px, 3vw, 40px);
}

.guide-content {
  min-width: 0;
  padding: clamp(20px, 3.2vw, 44px);
  border: 1px solid var(--guide-line);
  border-radius: 12px;
  background: #fff;
  color: var(--guide-text);
  font-size: 15px;
  line-height: 1.8;
  overflow-wrap: anywhere;
}

.guide-content :deep(h1),
.guide-content :deep(h2),
.guide-content :deep(h3) {
  scroll-margin-top: 20px;
  color: var(--guide-ink);
  font-weight: 650;
  line-height: 1.35;
}

.guide-content :deep(h1) {
  margin: 0 0 18px;
  font-size: clamp(25px, 2.3vw, 34px);
}

.guide-content :deep(h2) {
  margin: 36px 0 14px;
  padding-block-end: 10px;
  border-block-end: 1px solid var(--guide-line);
  font-size: 22px;
}

.guide-content :deep(h3) {
  margin: 24px 0 12px;
  font-size: 18px;
}

.guide-content :deep(p),
.guide-content :deep(ol),
.guide-content :deep(ul),
.guide-content :deep(.code-block),
.guide-content :deep(.table-scroll) {
  margin: 0 0 16px;
}

.guide-content :deep(:last-child) {
  margin-block-end: 0;
}

.guide-content :deep(p),
.guide-content :deep(ol),
.guide-content :deep(ul) {
  max-inline-size: 90ch;
}

.guide-content :deep(ol),
.guide-content :deep(ul) {
  padding-inline-start: 1.55em;
}

.guide-content :deep(li + li) {
  margin-block-start: 5px;
}

.guide-content :deep(strong) {
  color: var(--guide-ink);
}

.guide-content :deep(a),
.guide-reference a {
  color: var(--guide-link);
  text-decoration: underline;
  text-decoration-color: #8bb1d8;
  text-underline-offset: 3px;
}

.guide-content :deep(code),
.guide-reference code {
  font-family: 'Cascadia Mono', Consolas, 'Courier New', monospace;
  font-size: 0.88em;
}

.guide-content :deep(:not(pre) > code) {
  padding: 2px 5px;
  border-radius: 4px;
  background: #edf2f8;
  color: #254b70;
  box-decoration-break: clone;
  -webkit-box-decoration-break: clone;
}

.guide-content :deep(.code-block),
.guide-content :deep(.table-scroll) {
  overflow: hidden;
  border: 1px solid var(--guide-line);
  border-radius: 8px;
}

.guide-content :deep(.code-block) {
  background: var(--guide-soft);
}

.guide-content :deep(.code-toolbar),
.guide-address-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.guide-content :deep(.code-toolbar) {
  padding: 4px 10px 4px 14px;
  border-block-end: 1px solid var(--guide-line);
  color: var(--guide-muted);
  font-size: 12px;
  font-weight: 650;
}

.guide-copy,
.guide-content :deep(.guide-copy) {
  flex: 0 0 auto;
  min-height: 28px;
  padding: 2px 8px;
  border: 1px solid #cdd9e8;
  border-radius: 5px;
  background: #fff;
  color: var(--guide-link);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}

.guide-copy:hover,
.guide-content :deep(.guide-copy:hover) {
  border-color: #8bb1d8;
  background: #edf4fc;
}

.guide-copy:focus-visible,
.guide-content :deep(.guide-copy:focus-visible) {
  outline: 2px solid var(--guide-link);
  outline-offset: 2px;
}

.guide-content :deep(pre) {
  margin: 0;
  padding: 12px 14px;
  overflow: auto;
  color: var(--guide-ink);
  line-height: 1.65;
}

.guide-content :deep(pre > code) {
  font-size: 13px;
}

.guide-content :deep(.table-scroll) {
  overflow-x: auto;
}

.guide-content :deep(table) {
  width: 100%;
  min-width: 420px;
  border-collapse: collapse;
  font-size: 14px;
  line-height: 1.6;
}

.guide-content :deep(th),
.guide-content :deep(td) {
  padding: 10px 12px;
  border-block-end: 1px solid var(--guide-line);
  text-align: start;
  vertical-align: top;
}

.guide-content :deep(th) {
  background: #edf2f8;
  color: var(--guide-ink);
  font-weight: 650;
}

.guide-content :deep(tbody tr:nth-child(even)) {
  background: #f8fafd;
}

.guide-content :deep(tbody tr:last-child td) {
  border-block-end: 0;
}

.guide-sidebar {
  position: sticky;
  top: 12px;
  min-width: 0;
  max-height: calc(100dvh - 156px);
  padding-block: 11px;
  overflow-y: auto;
  color: var(--guide-muted);
  font-size: 13px;
}

.guide-toc h2 {
  margin: 0 0 10px;
  color: var(--guide-ink);
  font-size: 14px;
  font-weight: 650;
}

.guide-toc ul {
  margin: 0;
  padding: 0;
  border-inline-start: 1px solid #d0dae8;
  list-style: none;
}

.guide-toc a {
  display: block;
  padding: 5px 10px;
  border-inline-start: 2px solid transparent;
  line-height: 1.5;
}

.guide-toc > ul > li > a {
  font-weight: 600;
}

.guide-toc .guide-subsections {
  margin-inline-start: 11px;
}

.guide-toc a:hover,
.guide-toc a[aria-current] {
  border-inline-start-color: #4686cf;
  background: #e8f0fa;
  color: var(--guide-link);
}

.guide-toc a:focus-visible,
.guide-reference a:focus-visible {
  outline: 2px solid var(--guide-link);
  outline-offset: -2px;
}

.guide-reference {
  margin-block-start: 20px;
  padding-block-start: 12px;
  border-block-start: 1px solid #dbe3ee;
}

.guide-reference a {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.guide-reference code {
  display: block;
  margin-block-start: 6px;
  color: var(--guide-ink);
  overflow-wrap: anywhere;
}

@media (max-width: 1100px) {
  .integration-guide {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }

  .guide-sidebar {
    position: static;
    grid-row: 1;
    max-height: none;
    padding: 12px 16px;
    border: 1px solid var(--guide-line);
    border-radius: 10px;
    background: #fff;
  }

  .guide-toc > ul {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 145px), 1fr));
    gap: 4px 8px;
    border: 0;
  }

  .guide-toc a {
    padding-inline: 8px;
  }

  .guide-reference {
    margin-block-start: 8px;
    padding-block-start: 8px;
  }
}

@media (max-width: 520px) {
  .guide-content {
    padding: 16px;
  }

  .guide-content :deep(code) {
    font-size: 12px;
  }
}
</style>
