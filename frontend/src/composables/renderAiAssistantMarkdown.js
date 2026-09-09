import MarkdownIt from 'markdown-it';
import createDOMPurify from 'dompurify';

const ALLOWED_TAGS = [
  'a', 'blockquote', 'br', 'code', 'del', 'em', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
  'hr', 'li', 'ol', 'p', 'pre', 's', 'strong', 'table', 'tbody', 'td', 'th', 'thead',
  'tr', 'ul',
];
const ALLOWED_ATTR = ['class', 'href', 'rel', 'target'];
const HTTP_URI = /^https?:/i;

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[character]));
}

function getSanitizeFunction(sanitizer) {
  if (sanitizer && typeof sanitizer.sanitize === 'function') {
    return (html, config) => sanitizer.sanitize.call(sanitizer, html, config);
  }
  if (typeof sanitizer === 'function') return sanitizer;
  if (globalThis.window) {
    const purifier = createDOMPurify(globalThis.window);
    return (html, config) => purifier.sanitize.call(purifier, html, config);
  }
  return null;
}

export function createAiAssistantMarkdownRenderer({ sanitizer } = {}) {
  const markdown = new MarkdownIt({ html: false, breaks: true, linkify: false });
  const defaultRenderLink = markdown.renderer.rules.link_open
    || ((tokens, index, options, env, self) => self.renderToken(tokens, index, options));

  markdown.renderer.rules.link_open = (tokens, index, options, env, self) => {
    const token = tokens[index];
    const href = token.attrGet('href');
    if (href && HTTP_URI.test(href)) {
      token.attrSet('target', '_blank');
      token.attrSet('rel', 'noopener noreferrer');
    }
    return defaultRenderLink(tokens, index, options, env, self);
  };

  const sanitize = getSanitizeFunction(sanitizer);
  return (input) => {
    const source = typeof input === 'string' ? input : '';
    try {
      const rendered = markdown.render(source);
      if (!sanitize) return escapeHtml(source);
      const sanitized = sanitize(rendered, {
        ALLOWED_TAGS,
        ALLOWED_ATTR,
        ALLOWED_URI_REGEXP: HTTP_URI,
        RETURN_DOM_FRAGMENT: true,
      });
      if (!sanitized || typeof sanitized !== 'object' || sanitized.nodeType !== 11) return sanitized;
      const container = sanitized.ownerDocument.createElement('div');
      for (const anchor of sanitized.querySelectorAll('a')) {
        if (HTTP_URI.test(anchor.getAttribute('href') || '')) {
          anchor.setAttribute('target', '_blank');
          anchor.setAttribute('rel', 'noopener noreferrer');
        }
      }
      container.append(sanitized);
      return container.innerHTML;
    } catch {
      return escapeHtml(source);
    }
  };
}

export function renderAiAssistantMarkdown(input, options) {
  return createAiAssistantMarkdownRenderer(options)(input);
}
