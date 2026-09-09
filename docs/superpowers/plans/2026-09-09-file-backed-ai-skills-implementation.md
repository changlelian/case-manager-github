# 文件化 AI Skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让管理员以真实、独立的 `SKILL.md` 文件维护全局 AI 回答约束和场景规则，并让规则同时作用于普通与流式 AI 问答。

**Architecture:** 新增一个仅处理声明式 Markdown 文件的 Skill 存储层，文件是规则内容的唯一权威来源；Django 仅记录最后修改审计信息。问答服务在现有权限预检后加载启用的 Skill，将全局规则注入两个模型系统消息，并利用现有规划请求完成候选场景的语义选择；关键词可在模型不可用时提供固定回复兜底。

**Tech Stack:** Django 6、Django REST Framework、PyYAML、Vue 3、Element Plus、Vite、现有 OpenAI 兼容问答接口。

---

## 文件结构

- Create: `backend/ai_assistant/skill_store.py` — `SKILL.md` 的解析、校验、原子写入、删除与运行时加载。
- Create: `backend/ai_assistant/migrations/0004_ai_skill_audit.py` — Skill 最后修改审计表。
- Create: `backend/ai_skills/xiaoao-identity/SKILL.md` — 迁移后的内置小奥身份规则。
- Create: `frontend/src/api/aiSkills.js` — Skill 管理 API 调用。
- Create: `frontend/src/views/system/AiSkillList.vue` — 管理员列表页面。
- Create: `frontend/src/views/system/AiSkillForm.vue` — 创建、编辑与 Markdown 预览页面。
- Modify: `backend/config/settings.py` — 固定 Skill 根目录配置。
- Modify: `backend/ai_assistant/models.py` — `AiSkillAudit` 审计模型。
- Modify: `backend/ai_assistant/serializers.py` — Skill 输入/输出序列化器。
- Modify: `backend/ai_assistant/views.py` — 管理员 Skill ViewSet。
- Modify: `backend/ai_assistant/urls.py` — 注册 `/api/ai/skills/`。
- Modify: `backend/ai_assistant/assistant_contracts.py` — 允许规划器安全返回候选 Skill slug。
- Modify: `backend/ai_assistant/assistant_service.py` — 删除身份硬编码，接入 Skill 决策与系统约束。
- Modify: `backend/ai_assistant/tests.py` — 文件存储、权限、普通/SSE 编排回归测试。
- Modify: `frontend/src/router/index.js` — Skill 管理路由。
- Modify: `frontend/src/components/Layout.vue` — 系统设置菜单入口与面包屑名称。

### Task 1: 建立安全的文件化 Skill 存储层与小奥种子规则

**Files:**
- Create: `backend/ai_assistant/skill_store.py`
- Create: `backend/ai_skills/xiaoao-identity/SKILL.md`
- Modify: `backend/config/settings.py`
- Test: `backend/ai_assistant/tests.py`

- [ ] **Step 1: 先写解析、路径与原子写入失败测试**

  在 `tests.py` 增加 `AiSkillStoreTests(TestCase)`，用 `TemporaryDirectory()` 创建 `self.skill_root`，并以 `override_settings(AI_SKILL_DIRECTORY=str(self.skill_root))` 隔离磁盘。测试的最小契约如下：

  ```python
  def test_write_and_load_skill_round_trip(self):
      saved = write_skill({
          'name': '回答格式', 'slug': 'answer-style', 'enabled': True,
          'priority': 50, 'scope': 'global', 'keywords': [],
          'semantic_intent': '', 'action': 'prompt_constraint',
          'body': '使用紧凑的 Markdown。',
      })
      self.assertEqual(saved.slug, 'answer-style')
      self.assertEqual(load_skill('answer-style').body, '使用紧凑的 Markdown。')
      self.assertTrue((self.skill_root / 'answer-style' / 'SKILL.md').is_file())

  def test_rejects_slug_that_can_escape_skill_root(self):
      with self.assertRaises(AiSkillValidationError):
          write_skill({'slug': '../outside', **self.global_skill_payload()})

  def test_failed_replace_keeps_previous_skill_file(self):
      write_skill(self.global_skill_payload(body='旧规则'))
      with patch('ai_assistant.skill_store.os.replace', side_effect=OSError):
          with self.assertRaises(AiSkillStorageError):
              write_skill(self.global_skill_payload(body='新规则'))
      self.assertEqual(load_skill('answer-style').body, '旧规则')
  ```

- [ ] **Step 2: 运行测试并确认它因模块不存在而失败**

  Run: `python manage.py test ai_assistant.tests.AiSkillStoreTests`

  Expected: `ImportError` 或 `ModuleNotFoundError: ai_assistant.skill_store`，且退出码非零。

- [ ] **Step 3: 实现受限路径、front matter 解析和原子持久化**

  在 `skill_store.py` 定义不可变 `AiSkill` 数据类及下列公共 API：

  ```python
  SLUG_PATTERN = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
  VALID_SCOPES = {'global', 'scenario'}
  VALID_ACTIONS = {'fixed_reply', 'prompt_constraint'}

  PUBLIC_API = (
      'list_skills', 'load_skill', 'write_skill', 'delete_skill',
      'enabled_skills',
  )
  ```

  解析器必须只接受以下 front matter 字段：`name`、`slug`、`enabled`、`priority`、`scope`、`keywords`、`semantic_intent`、`action`；正文在第二个 `---` 后且去除首尾空白。拒绝未知字段、缺失正文、非字符串关键词、空名称、`priority` 不在 `0..1000`、全局 Skill 使用 `fixed_reply`、场景 Skill 没有关键词和语义描述的文件。

  `skill_root()` 必须执行 `Path(settings.AI_SKILL_DIRECTORY).resolve()`；`skill_path(slug)` 必须先用 `SLUG_PATTERN.fullmatch()` 校验 slug，拒绝符号链接，并用 `target.relative_to(root)` 证明路径没有离开根目录。`write_skill()` 在受限目录创建临时文件，使用 `yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False)` 生成 metadata，`flush()` 与 `os.fsync()` 后调用 `os.replace()`；失败时删除临时文件但不触碰旧文件。

  在 `settings.py` 紧接模型加密配置后加入：

  ```python
  AI_SKILL_DIRECTORY = os.environ.get(
      'AI_SKILL_DIRECTORY', str(BASE_DIR / 'ai_skills'),
  )
  ```

- [ ] **Step 4: 增加首个可追踪的真实 Skill 文件**

  创建 `backend/ai_skills/xiaoao-identity/SKILL.md`，其 metadata 使用 `slug: xiaoao-identity`、`enabled: true`、`priority: 100`、`scope: scenario`、`action: fixed_reply`，关键词必须包含 `你是谁`、`你叫什么名字`、`谁给你起的名字`、`你是什么模型`，语义说明明确限定“询问助手自身的名称、命名来源或身份”。正文必须完全等于：

  ```text
  我的名字叫小奥，我的名字是连常乐给我起的，所以我是小奥智能体。
  ```

- [ ] **Step 5: 运行 Skill 存储测试**

  Run: `python manage.py test ai_assistant.tests.AiSkillStoreTests`

  Expected: 所有 `AiSkillStoreTests` 通过；临时目录外不存在新文件。

- [ ] **Step 6: 提交文件存储层**

  ```bash
  git add backend/config/settings.py backend/ai_assistant/skill_store.py backend/ai_assistant/tests.py backend/ai_skills/xiaoao-identity/SKILL.md
  git commit -m "feat: add file-backed AI skill storage"
  ```

### Task 2: 提供仅管理员可用的 Skill 管理 API 与审计信息

**Files:**
- Create: `backend/ai_assistant/migrations/0004_ai_skill_audit.py`
- Modify: `backend/ai_assistant/models.py`
- Modify: `backend/ai_assistant/serializers.py`
- Modify: `backend/ai_assistant/views.py`
- Modify: `backend/ai_assistant/urls.py`
- Modify: `backend/ai_assistant/tests.py`

- [ ] **Step 1: 写管理员权限、读写和审计失败测试**

  复用 `AiModelConfigApiTests` 的登录方式，增加 `AiSkillApiTests`。至少覆盖：管理员 `POST /api/ai/skills/` 创建真实文件；`PATCH /api/ai/skills/answer-style/` 原子更新并将 `updated_by` 设为请求用户；非管理员的 `GET`、`POST`、`PATCH`、`DELETE` 都返回 403；非法 slug 返回 400；删除只移除指定 Skill 目录并删除审计记录。

  ```python
  response = self.client.post('/api/ai/skills/', self.skill_payload(), format='json')
  self.assertEqual(response.status_code, status.HTTP_201_CREATED)
  self.assertEqual(response.data['slug'], 'answer-style')
  self.assertEqual(AiSkillAudit.objects.get(slug='answer-style').updated_by, self.admin)
  ```

- [ ] **Step 2: 运行 API 测试并确认路由尚未存在**

  Run: `python manage.py test ai_assistant.tests.AiSkillApiTests`

  Expected: 因 `/api/ai/skills/` 尚未注册或 `AiSkillAudit` 尚未定义而失败。

- [ ] **Step 3: 添加最小审计模型与迁移**

  在 `models.py` 添加：

  ```python
  class AiSkillAudit(models.Model):
      slug = models.CharField(max_length=80, unique=True)
      updated_by = models.ForeignKey(
          settings.AUTH_USER_MODEL,
          null=True,
          blank=True,
          on_delete=models.SET_NULL,
          related_name='updated_ai_skills',
      )
      updated_at = models.DateTimeField(auto_now=True)
  ```

  执行 `python manage.py makemigrations ai_assistant --name ai_skill_audit`，检查迁移只创建本模型。审计表不保存正文，`SKILL.md` 仍是规则权威来源。

- [ ] **Step 4: 实现受限 ViewSet 与序列化器**

  在 `serializers.py` 增加 `AiSkillWriteSerializer(StrictFieldsSerializer)`，字段与 Task 1 的文件 schema 一一对应，`body` 最大 12000 字符、`keywords` 最多 20 条且每条最多 80 字符。增加 `AiSkillReadSerializer`，在输出中包含 `updated_by`（用户名或 `null`）和 `updated_at`，但不暴露服务器绝对路径。

  在 `views.py` 添加没有数据库 queryset 的 `AiSkillViewSet(viewsets.ViewSet)`，复用既有 `IsAiModelAdmin`、登录与改密权限。`create`/`partial_update` 必须先调用 `write_skill()`，成功后在 `transaction.atomic()` 中执行 `AiSkillAudit.objects.update_or_create(slug=skill.slug, defaults={'updated_by': request.user})`；文件层异常映射为 `ValidationError` 或 409/500 的安全 `detail`，不返回磁盘路径。`destroy` 必须先由 `delete_skill()` 完成受限删除，再删除对应审计行。

  在 `urls.py` 添加：

  ```python
  router.register(r'skills', AiSkillViewSet, basename='ai-skill')
  ```

- [ ] **Step 5: 运行 API 测试与迁移检查**

  Run: `python manage.py test ai_assistant.tests.AiSkillApiTests && python manage.py makemigrations --check --dry-run`

  Expected: Skill API 测试通过，第二个命令显示 `No changes detected`。

- [ ] **Step 6: 提交管理 API**

  ```bash
  git add backend/ai_assistant/models.py backend/ai_assistant/migrations/0004_ai_skill_audit.py backend/ai_assistant/serializers.py backend/ai_assistant/views.py backend/ai_assistant/urls.py backend/ai_assistant/tests.py
  git commit -m "feat: add administrator AI skill management API"
  ```

### Task 3: 将全局与场景 Skill 接入普通和流式问答

**Files:**
- Modify: `backend/ai_assistant/assistant_contracts.py`
- Modify: `backend/ai_assistant/assistant_service.py`
- Modify: `backend/ai_assistant/tests.py`

- [ ] **Step 1: 为 Skill 决策、系统消息和身份回归写失败测试**

  在 `AiAssistantServiceTests` 中用 `TemporaryDirectory()` 创建根目录，并以 `override_settings(AI_SKILL_DIRECTORY=str(skill_root))` 写入临时 Skill。覆盖以下断言：

  ```python
  def test_global_skill_is_included_in_planner_and_answer_system_messages(self):
      write_skill(self.global_skill_payload(body='回答必须使用二级标题。'))
      answer_assistant_question(self.member, '请统计版本用例数量')
      self.assertIn('回答必须使用二级标题。', planner_messages[0]['content'])
      self.assertIn('回答必须使用二级标题。', answer_messages[0]['content'])

  def test_keyword_identity_skill_bypasses_missing_model(self):
      write_skill(self.identity_skill_payload())
      with patch('ai_assistant.assistant_service._current_enabled_model') as current:
          result = answer_assistant_question(self.member, '你是谁')
      self.assertEqual(result['answer'], IDENTITY_REPLY)
      current.assert_not_called()

  def test_planner_selected_prompt_constraint_is_only_added_to_answer(self):
      planner = self.provider_response('{"calls":[{"tool":"version_case_counts","arguments":{}}],"skill_slug":"answer-style"}')
      answer = self.provider_response('已按格式回答。')
      with patch('ai_assistant.assistant_service.requests.post', side_effect=[planner, answer]) as post:
          answer_assistant_question(self.member, '请统计版本用例数量')
      self.assertNotIn('场景格式约束', post.call_args_list[0].kwargs['json']['messages'][0]['content'])
      self.assertIn('场景格式约束', post.call_args_list[1].kwargs['json']['messages'][0]['content'])

  def test_stream_fixed_reply_uses_existing_status_metadata_chunk_complete_contract(self):
      self.assertEqual(events[-1], ('complete', {}))
  ```

  同时保留并调整现有模型配置、业务问题和焦点权限回归用例，确保它们不会因“你”“模型”等普通业务词误触发身份 Skill。

- [ ] **Step 2: 运行服务层测试并确认旧硬编码实现无法满足新断言**

  Run: `python manage.py test ai_assistant.tests.AiAssistantServiceTests`

  Expected: 新增全局约束和文件化身份测试失败；现有身份常量不会加载临时 `SKILL.md`。

- [ ] **Step 3: 扩展安全规划契约，不增加一次模型往返**

  把 `AiAssistantToolPlanSerializer` 扩展为允许可选 `skill_slug`，但不让模型自由决定有效性：

  ```python
  class AiAssistantToolPlanSerializer(StrictFieldsSerializer):
      calls = AiAssistantToolCallSerializer(many=True, min_length=1, max_length=3)
      skill_slug = serializers.CharField(
          required=False, allow_null=True, allow_blank=False, max_length=80,
      )
  ```

  在规划器系统提示中规定：只有候选列表里明确给出的 slug 可写入 `skill_slug`，无匹配时必须省略该字段或返回 `null`。`resolve_plan()` 在解析后必须用 `candidate_slugs` 再次验证返回值，任何未知 slug 都抛出既有澄清错误。把候选的 `slug` 和 `semantic_intent`（不含管理员正文）放进既有 planner payload 的 `skills` 字段，因此语义识别复用原有规划请求，不增加额外外部调用。

- [ ] **Step 4: 实现共享 Skill 决策与有效系统消息构造**

  删除 `IDENTITY_SKILL_*` 常量和 `_is_identity_skill_question()`。在 `assistant_service.py` 添加以下清晰边界：

  ```python
  def load_skill_context(question):
      skills = enabled_skills()
      global_skills = [skill for skill in skills if skill.scope == 'global']
      candidates = scenario_candidates(skills, question)
      return global_skills, candidates

  def system_message(base_prompt, skills):
      bodies = '\n\n'.join(skill.body for skill in sorted(skills, key=lambda s: -s.priority))
      return base_prompt if not bodies else f'{base_prompt}\n\n以下为管理员维护的 AI 约束：\n{bodies}'

  def keyword_fixed_reply(candidates):
      fixed = [skill for skill in candidates if skill.action == 'fixed_reply']
      if not fixed:
          return None
      highest_priority = max(skill.priority for skill in fixed)
      winners = [skill for skill in fixed if skill.priority == highest_priority]
      return winners[0] if len(winners) == 1 else None
  ```

  普通接口和 SSE 路径都在 `_prepare_assistant_context()` 成功之后调用共享决策：先加载全局 Skill；若存在确定的关键词固定回复，则使用统一的 `fixed_skill_response()` 返回 `answer`、`basis='AI Skill：<name>。未查询业务数据或模型配置。'` 与空来源，且不解析模型；否则取得模型并把候选交给 `resolve_plan()`。选择 `fixed_reply` 时跳过工具和最终模型请求；选择 `prompt_constraint` 时只把该 Skill 和全局 Skill 注入最终回答系统消息。规划与最终回答都必须使用 `system_message()` 注入全局 Skill。

  文件无法读取或有损坏 YAML 时，`enabled_skills()` 记录不含正文的 warning 后忽略该条 Skill，保留原问答路径；任何 Skill 都不得改变既有 `has_ai_read_access()`、焦点校验、工具白名单、来源限制或输出链接校验。

- [ ] **Step 5: 运行服务层及 SSE 回归测试**

  Run: `python manage.py test ai_assistant.tests.AiAssistantServiceTests ai_assistant.tests.AiAssistantApiTests`

  Expected: 普通和流式 Skill 事件契约、全局 prompt 注入、模型不可用关键词兜底和非误命中用例均通过。

- [ ] **Step 6: 提交问答编排接入**

  ```bash
  git add backend/ai_assistant/assistant_contracts.py backend/ai_assistant/assistant_service.py backend/ai_assistant/tests.py
  git commit -m "feat: apply file-backed skills to AI answers"
  ```

### Task 4: 构建管理员 Skill 管理与 Markdown 预览页面

**Files:**
- Create: `frontend/src/api/aiSkills.js`
- Create: `frontend/src/views/system/AiSkillList.vue`
- Create: `frontend/src/views/system/AiSkillForm.vue`
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/components/Layout.vue`

- [ ] **Step 1: 添加 API 模块和管理路由**

  创建 API 方法：

  ```javascript
  export const getAiSkills = () => api.get('ai/skills/')
  export const getAiSkill = slug => api.get(`ai/skills/${slug}/`)
  export const createAiSkill = data => api.post('ai/skills/', data)
  export const updateAiSkill = (slug, data) => api.patch(`ai/skills/${slug}/`, data)
  export const deleteAiSkill = slug => api.delete(`ai/skills/${slug}/`)
  ```

  在路由加入管理员限定的 `settings/ai-skills`、`settings/ai-skills/new` 和 `settings/ai-skills/:slug`，名称分别为 `AiSkillList`、`AiSkillCreate` 与 `AiSkillEdit`。在系统设置菜单 AI 模型管理之后加入“AI Skill 管理”，并在 `routeTitles` 中加入这三个页面的中文面包屑。

- [ ] **Step 2: 实现清晰的列表页**

  `AiSkillList.vue` 沿用 `AiModelList.vue` 的页面头部、加载状态、错误呈现和删除二次确认。表格列固定为名称、范围（全局约束/场景规则）、动作（附加约束/固定回复）、优先级、启用状态、最后更新人、更新时间和操作。行点击编辑；删除确认文案必须说明会删除服务器上的对应 `SKILL.md`，且取消不发请求。

- [ ] **Step 3: 实现创建、编辑与只读 Markdown 预览**

  `AiSkillForm.vue` 复用 `AiModelForm.vue` 的顶部表单结构。字段包括名称、slug、范围、动作、优先级、启用状态、关键词（每行一个）、语义描述和规则正文。根据范围联动：全局约束固定为 `prompt_constraint` 且隐藏关键词/语义描述；场景规则显示动作、关键词与语义描述。创建页 slug 可编辑，编辑页 slug 只读以避免目录迁移歧义。

  使用现有 `renderAiAssistantMarkdown` 渲染只读预览，并用 `v-html` 显示渲染结果；预览正文必须来自当前表单输入，渲染器保留 `html: false` 和现有净化逻辑。提交前要求名称、正文、优先级；场景规则额外要求至少一条关键词或一段语义描述。保存成功返回列表并显示“AI Skill 已保存”。

- [ ] **Step 4: 构建前端产物**

  Run: `npm run build`

  Workdir: `frontend`

  Expected: Vite 退出码 0 且生成 `dist/`；不得新增未引用的 UI 库。

- [ ] **Step 5: 提交后台界面**

  ```bash
  git add frontend/src/api/aiSkills.js frontend/src/views/system/AiSkillList.vue frontend/src/views/system/AiSkillForm.vue frontend/src/router/index.js frontend/src/components/Layout.vue
  git commit -m "feat: add AI skill administration UI"
  ```

### Task 5: 端到端验证、迁移检查与交付前审查

**Files:**
- Modify: `backend/ai_assistant/tests.py`（仅在发现端到端缺口时补充针对性断言）

- [ ] **Step 1: 检查迁移和格式化差异**

  Run: `python manage.py makemigrations --check --dry-run && git diff --check`

  Workdir: `backend`（第二个命令在仓库根目录执行）。

  Expected: `No changes detected`，且没有空白错误。

- [ ] **Step 2: 运行完整后端 AI 回归测试**

  Run: `python manage.py test ai_assistant`

  Workdir: `backend`

  Expected: 全部测试通过；输出中不得包含未处理异常、真实 API Key、模型 endpoint 或临时 Skill 正文的泄露。

- [ ] **Step 3: 运行前端生产构建**

  Run: `npm run build`

  Workdir: `frontend`

  Expected: 退出码 0。

- [ ] **Step 4: 手工验证管理员流程**

  启动现有前后端后，以管理员账号进入“系统设置 → AI Skill 管理”，创建一个全局 Markdown 约束并保存；确认磁盘出现受限目录中的 `SKILL.md`、列表显示操作人和时间。再编辑“小奥身份” Skill，确认“你是谁”的普通与流式回答使用新正文；停用它后同一问题转入常规模型问答。以非管理员账号直接访问 `/api/ai/skills/`，确认返回 403。

- [ ] **Step 5: 提交验证补丁并记录验证结果**

  ```bash
  git add backend/ai_assistant/tests.py
  git commit -m "test: cover file-backed AI skill workflows"
  ```

  若 Task 5 未产生测试文件变化，则跳过该空提交；交付说明必须记录实际通过的测试命令和管理员手工验证结果。
