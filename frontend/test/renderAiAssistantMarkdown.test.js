import test from 'node:test';
import assert from 'node:assert/strict';
import { JSDOM } from 'jsdom';
import createDOMPurify from 'dompurify';
import {
  createAiAssistantMarkdownRenderer,
  renderAiAssistantMarkdown,
} from '../src/composables/renderAiAssistantMarkdown.js';

function setup() {
  const window = new JSDOM('').window;
  const purifier = createDOMPurify(window);
  return createAiAssistantMarkdownRenderer({ sanitizer: purifier });
}

test('renders headings, lists, GFM tables, and fenced text code', () => {
  const render = setup();
  const html = render(`## 执行概览

- 完成准备
- 验证结果

| 项目 | 状态 |
| --- | --- |
| 构建 | 通过 |

\u0060\u0060\u0060text
echo hello
\u0060\u0060\u0060`);

  assert.match(html, /<h2>执行概览<\/h2>/);
  assert.match(html, /<ul>[\s\S]*<li>完成准备<\/li>[\s\S]*<\/ul>/);
  assert.match(html, /<table>[\s\S]*<th>项目<\/th>[\s\S]*<td>通过<\/td>[\s\S]*<\/table>/);
  assert.match(html, /<pre><code class="language-text">echo hello\n?<\/code><\/pre>/);
});

test('sanitizes unsafe links and raw HTML', () => {
  const render = setup();
  const html = render('[危险](javascript:alert(1)) <img src=x onerror=alert(1)> <script>alert(1)</script>');

  assert.doesNotMatch(html, /href=["']javascript:/i);
  assert.doesNotMatch(html, /<img\b/i);
  assert.doesNotMatch(html, /<[^>]+\bonerror\s*=/i);
  assert.doesNotMatch(html, /<script\b/i);
  assert.match(html, /javascript:alert\(1\)/);
});

test('preserves safe link attributes after sanitization', () => {
  const render = setup();
  const html = render('[安全](https://example.com)');

  assert.match(html, /href="https:\/\/example\.com"/);
  assert.match(html, /target="_blank"/);
  assert.match(html, /rel="noopener noreferrer"/);
});

test('uses the imported sanitizer without relying on globalThis.DOMPurify', () => {
  const previous = globalThis.DOMPurify;
  globalThis.DOMPurify = { sanitize() { throw new Error('global sanitizer used'); } };
  try {
    const window = new JSDOM('').window;
    globalThis.window = window;
    const html = renderAiAssistantMarkdown('**安全**');
    assert.match(html, /<strong>安全<\/strong>/);
  } finally {
    delete globalThis.window;
    if (previous === undefined) delete globalThis.DOMPurify;
    else globalThis.DOMPurify = previous;
  }
});

test('does not register hooks on an injected purifier', () => {
  const window = new JSDOM('').window;
  const purifier = createDOMPurify(window);
  let hookCalls = 0;
  const addHook = purifier.addHook;
  purifier.addHook = () => { hookCalls += 1; };
  try {
    const first = createAiAssistantMarkdownRenderer({ sanitizer: purifier });
    const second = createAiAssistantMarkdownRenderer({ sanitizer: purifier });
    assert.equal(hookCalls, 0);
    assert.match(first('[安全](https://example.com)'), /target="_blank"/);
    assert.match(second('[安全](https://example.com)'), /rel="noopener noreferrer"/);
  } finally {
    purifier.addHook = addHook;
  }
});

test('escapes source text when sanitizer throws', () => {
  const render = createAiAssistantMarkdownRenderer({ sanitizer: { sanitize() { throw new Error('boom'); } } });
  assert.equal(render('<b>原始内容</b>'), '&lt;b&gt;原始内容&lt;/b&gt;');
});

test('exported renderer accepts injected sanitizer options', () => {
  const window = new JSDOM('').window;
  const purifier = createDOMPurify(window);
  assert.match(renderAiAssistantMarkdown('**安全**', { sanitizer: purifier }), /<strong>安全<\/strong>/);
});
