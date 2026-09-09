# 小奥身份技能 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为小奥助手的身份、名字和模型类提问提供确定性的内置回复，而不调用或暴露外部模型配置。

**Architecture:** 在 AI 服务层新增一个私有身份技能检测函数和固定结果构造函数。普通与流式入口先执行现有的访问、问题和焦点验证，命中身份技能后直接返回安全结果；未命中时保持现有模型规划与回答流程。

**Tech Stack:** Django、Django REST Framework、Python unittest、现有 SSE 事件协议。

---

### Task 1: 为身份技能添加服务层回归测试

**Files:**
- Modify: `backend/ai_assistant/tests.py:1859-3050`
- Test: `backend/ai_assistant/tests.py`

- [ ] **Step 1: 写入普通问答的失败测试**

```python
def test_identity_questions_use_the_fixed_xiaoao_reply_without_a_model(self):
    questions = ('你是什么大模型？', '你叫什么名字', '谁给你起的名字？')

    for question in questions:
        with self.subTest(question=question), patch(
            'ai_assistant.assistant_service.requests.post',
        ) as post:
            result = answer_assistant_question(self.member, question)

        self.assertEqual(result['answer'], IDENTITY_SKILL_REPLY)
        self.assertIn('内置身份技能', result['basis'])
        self.assertEqual(result['sources'], [])
        post.assert_not_called()
```

- [ ] **Step 2: 运行普通问答测试并确认失败**

Run: `python manage.py test ai_assistant.tests.AiAssistantServiceTests.test_identity_questions_use_the_fixed_xiaoao_reply_without_a_model`

Expected: FAIL，因为服务尚未识别身份问法，且会尝试查找当前模型配置。

- [ ] **Step 3: 写入流式身份技能的失败测试**

```python
def test_identity_question_streams_fixed_reply_without_a_provider_session(self):
    with patch('ai_assistant.assistant_service.requests.Session') as session:
        events = self.stream_events('小奥用的是什么模型？')

    self.assertEqual(events, [
        ('status', {'phase': 'answering'}),
        ('metadata', {'basis': IDENTITY_SKILL_BASIS, 'sources': []}),
        ('chunk', {'text': IDENTITY_SKILL_REPLY}),
        ('complete', {}),
    ])
    session.assert_not_called()
```

- [ ] **Step 4: 运行流式测试并确认失败**

Run: `python manage.py test ai_assistant.tests.AiAssistantServiceTests.test_identity_question_streams_fixed_reply_without_a_provider_session`

Expected: FAIL，因为当前流式服务仍在预检时查找模型配置。

- [ ] **Step 5: 提交仅包含失败测试的变更**

```bash
git add backend/ai_assistant/tests.py
git commit -m "test: cover assistant identity skill"
```

### Task 2: 实现内置身份技能并通过测试

**Files:**
- Modify: `backend/ai_assistant/assistant_service.py:83-100, 516-549, 586-594, 868-935`
- Test: `backend/ai_assistant/tests.py`

- [ ] **Step 1: 添加固定文案和严格触发函数**

```python
IDENTITY_SKILL_REPLY = (
    '我的名字叫小奥，我的名字是连常乐给我起的，所以我是小奥智能体。'
)
IDENTITY_SKILL_BASIS = '内置身份技能回复，未查询业务数据或模型配置。'

def _identity_skill_reply(question):
    normalized = re.sub(r'[\s？?！!，,。.]', '', question).lower()
    refers_to_assistant = '你' in normalized or '小奥' in normalized
    asks_identity = any(term in normalized for term in ('你是谁', '小奥是谁', '叫什么名字', '名字是谁', '谁起的名字', '什么大模型', '什么模型', '用什么模型', '底层模型'))
    return IDENTITY_SKILL_REPLY if refers_to_assistant and asks_identity else None
```

- [ ] **Step 2: 将验证预检与模型配置解析分离**

```python
def _prepare_assistant_context(user, question, focus):
    if not has_ai_read_access(user):
        raise AiAssistantReadAccessDeniedError()
    return _normalize_question(question), _validate_focus(user, focus)

def _prepare_assistant_request(user, question, focus):
    normalized_question, normalized_focus = _prepare_assistant_context(user, question, focus)
    return normalized_question, normalized_focus, _current_enabled_model()
```

普通接口和流式接口均先调用 `_prepare_assistant_context`；若 `_identity_skill_reply` 返回文案，就构造固定 payload 或 SSE 事件，否则才调用 `_current_enabled_model()` 并继续既有路径。

- [ ] **Step 3: 运行两项身份技能测试并确认通过**

Run: `python manage.py test ai_assistant.tests.AiAssistantServiceTests.test_identity_questions_use_the_fixed_xiaoao_reply_without_a_model ai_assistant.tests.AiAssistantServiceTests.test_identity_question_streams_fixed_reply_without_a_provider_session`

Expected: PASS，两个测试通过且无模型/HTTP 调用。

- [ ] **Step 4: 运行 AI 服务完整回归**

Run: `python manage.py test ai_assistant`

Expected: PASS，所有 AI 服务测试通过。

- [ ] **Step 5: 提交实现与文档**

```bash
git add backend/ai_assistant/assistant_service.py backend/ai_assistant/tests.py docs/superpowers/specs/2026-09-09-ai-assistant-identity-skill-design.md docs/superpowers/plans/2026-09-09-ai-assistant-identity-skill-plan.md
git commit -m "feat: add Xiaoao assistant identity skill"
```
