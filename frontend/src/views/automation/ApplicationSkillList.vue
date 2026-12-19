<template>
  <section class="application-skills" aria-labelledby="application-skills-title">
    <el-card shadow="never" class="workspace-card">
      <template #header>
        <div class="toolbar">
          <h1 id="application-skills-title">{{ skillLabels.application.title }}<HelpHint v-bind="skillLabels.application" /></h1>
          <div class="filter-group project-filter">
            <span>项目</span>
            <el-select v-model="projectId" filterable aria-label="所属项目" placeholder="选择项目" :loading="loadingProjects" @change="changeProject">
              <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
            </el-select>
          </div>
          <div class="filter-group library-filter">
            <span>用例库</span>
            <el-select :model-value="executionLibrary" aria-label="用例库" disabled>
              <el-option :value="executionLibrary" :label="libraries[executionLibrary]" />
            </el-select>
          </div>
          <div class="filter-group">
            <span>用例版本</span>
            <el-select v-model="softwareVersion" :empty-values="[null, undefined]" aria-label="筛选用例版本" :disabled="!projectId">
              <el-option label="全部版本" value="" />
              <el-option v-for="version in filterVersions" :key="version" :label="version" :value="version" />
            </el-select>
          </div>
          <div class="toolbar-actions">
            <el-button :icon="DocumentChecked" :disabled="!projectId || loadingSkills || !versions.length" @click="openPreview()">用例预检</el-button>
            <el-dropdown trigger="click" :disabled="!canCreate || importing" @command="chooseCreateMethod">
              <el-button type="primary" :icon="Plus" :disabled="!canCreate" :loading="importing">
                新增技能 <el-icon class="el-icon--right"><ArrowDown /></el-icon>
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="write">自己编写</el-dropdown-item>
                  <el-dropdown-item command="import">导入</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <input ref="skillImportInput" type="file" accept=".md,.markdown,.txt" hidden @change="importSkillFile" />
          </div>
        </div>
      </template>

      <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" class="load-error">
        <el-button link type="primary" @click="projects.length ? loadSkills() : loadProjects()">重试</el-button>
      </el-alert>
      <el-tabs v-model="layer" class="layer-tabs">
        <el-tab-pane v-for="tab in layerTabs" :key="tab.name" :name="tab.name" :label="skillLabels[tab.name].title">
          <template #label>
            <span>{{ skillLabels[tab.name].title }}{{ tab.count == null ? '' : ` (${tab.count})` }}</span>
            <HelpHint v-bind="skillLabels[tab.name]" />
          </template>
        </el-tab-pane>
      </el-tabs>
      <div v-if="layer === 'platform'" class="platform-tools">
        <span></span>
        <el-button :icon="Setting" size="small" @click="policyOpen = true">前置条件设置</el-button>
      </div>
      <el-table :key="layer === 'platform' ? 'platform' : 'project'" v-loading="loadingProjects || loadingSkills"
        :data="visibleSkills" row-key="id" border stripe show-overflow-tooltip class="skills-table">
        <el-table-column label="技能名称" min-width="160">
          <template #default="{ row }">
            <el-link type="primary" :underline="false" @click="openDetails(row)">{{ row.name }}</el-link>
          </template>
        </el-table-column>
        <el-table-column label="技能层级" width="146">
          <template #default="{ row }">{{ skillLabels[row.kind].title }}</template>
        </el-table-column>
        <el-table-column v-if="layer === 'platform'" label="适用范围" min-width="205">
          <template #default="{ row }">{{ scopeLabel(row) }}</template>
        </el-table-column>
        <template v-else>
          <el-table-column label="用例库" width="94">
            <template #default="{ row }">{{ libraryLabel(row) }}</template>
          </el-table-column>
          <el-table-column label="用例版本" min-width="116">
            <template #default="{ row }">{{ row.kind === 'platform' ? '全部版本' : row.software_version || '未指定版本' }}</template>
          </el-table-column>
          <el-table-column label="关联模块" min-width="118">
            <template #default="{ row }">{{ row.module || '全部模块' }}</template>
          </el-table-column>
        </template>
        <el-table-column label="验证方式" min-width="112">
          <template #default="{ row }">{{ row.kind !== 'module' ? (verificationMode(row.rules) === 'auto' ? '随模块' : '界面检查') : verificationLabels[verificationMode(row.rules)] }}</template>
        </el-table-column>
        <el-table-column label="发布修订" width="94" align="center">
          <template #default="{ row }">{{ publishedRevision(row)?.number ?? '—' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="88" align="center">
          <template #default="{ row }">
            <el-tag :type="row.has_draft ? 'warning' : 'success'" size="small">{{ row.has_draft ? '有草稿' : '已发布' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="166" align="left" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :icon="View" title="查看" aria-label="查看" @click="openDetails(row)" />
            <el-button link type="primary" :icon="EditPen" title="编辑草稿" aria-label="编辑草稿" @click="openEditor(row)" />
            <el-button link type="primary" :icon="DocumentChecked" title="用例预检" aria-label="预检已发布技能"
              :disabled="!canPreview(publishedRevision(row))" @click="openPreview(publishedRevision(row))" />
            <el-button v-if="row.has_draft" link type="primary" :icon="Upload" :disabled="changingSkill" title="发布新版本" aria-label="发布新版本" @click="publishDraft(row)" />
            <el-button link type="danger" :icon="Delete" :disabled="changingSkill" title="删除" aria-label="删除" @click="removeSkill(row)" />
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="!loadingProjects && !loadingSkills" class="empty-skills">
            <strong>{{ layer === 'platform' ? '暂无平台执行规则' : !projectId ? '请选择项目' : !versions.length ? '当前用例库暂无版本' : '当前范围暂无技能' }}</strong>
            <template v-if="!loadError && (layer === 'platform' || (projectId && versions.length))">
              <span v-if="layer === 'platform'"></span>
              <span v-else>{{ layer === 'overview' ? '在这里说明软件入口、界面和通用限制。' : '先选择模块，编写操作说明和验证规则。已有 Markdown 文件也可以直接导入。' }}</span>
              <el-button type="primary" link :icon="Plus" @click="openEditor()">编写{{ skillLabels[newKind].title }}</el-button>
            </template>
          </div>
        </template>
      </el-table>
    </el-card>

    <el-dialog v-model="policyOpen" title="前置条件设置" width="min(780px, calc(100vw - 32px))" destroy-on-close>
      <SkillPlatformRules />
    </el-dialog>
    <el-drawer v-model="detailsOpen" :title="activeSkill?.name || '技能详情'" size="min(680px, 100vw)">
      <el-tabs v-if="activeSkill" v-model="activeTab" aria-label="技能详情">
        <el-tab-pane label="技能内容" name="content">
          <p class="muted">{{ activeSkill.has_draft ? '草稿 · 尚未生效' : '已发布' }} · {{ scopeLabel(activeSkill) }}</p>
          <SkillRuleSummary :rules="activeSkill.rules" />
          <div class="markdown" v-html="activeBody" />
        </el-tab-pane>
        <el-tab-pane label="发布记录" name="history">
          <el-table :data="[...activeSkill.revisions].reverse()" size="small" border row-key="number">
            <el-table-column type="expand">
              <template #default="{ row }">
                <div class="expanded-body">
                  <p>{{ scopeLabel(row) }}</p>
                  <SkillRuleSummary :rules="row.rules" />
                  <div class="markdown" v-html="renderMarkdown(row.body)" />
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="number" label="修订" width="96" />
            <el-table-column prop="name" label="技能名称" min-width="170" />
            <el-table-column label="用例库" width="104">
              <template #default="{ row }">{{ libraryLabel(row) }}</template>
            </el-table-column>
            <el-table-column label="发布时间" min-width="160">
              <template #default="{ row }">{{ formatPublishedAt(row.published_at) }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-drawer>

    <el-dialog v-model="editorOpen" :title="editorTitle" width="min(880px, calc(100vw - 32px))" top="5vh" class="skill-editor"
      :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
      <el-form label-position="top" :disabled="saving" class="skill-form" @submit.prevent="saveDraft">
        <div class="editor-grid">
          <el-form-item v-if="editor.kind === 'platform'" label="适用范围">
            <el-input model-value="所有项目、用例库和版本" readonly />
          </el-form-item>
          <el-form-item v-else label="所属项目"><el-input :model-value="selectedProject?.name" readonly /></el-form-item>
          <el-form-item v-if="editor.kind !== 'platform'" label="用例库">
            <el-select :model-value="editor.library" :empty-values="[null, undefined]" aria-label="技能用例库" disabled>
              <el-option v-if="!editor.library" label="项目通用" value="" />
              <el-option v-else :value="executionLibrary" :label="libraries[executionLibrary]" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="editor.kind !== 'platform'" label="用例版本" required>
            <el-select v-model="editor.software_version" aria-label="用例版本" placeholder="请选择用例版本"
              no-data-text="当前用例库暂无版本">
              <el-option v-for="version in versions" :key="version" :label="version" :value="version" />
            </el-select>
          </el-form-item>
          <el-form-item label="技能名称" required>
            <el-input v-model="editor.name" :maxlength="skillNameLimit" placeholder="输入便于识别的名称" />
          </el-form-item>
          <el-form-item label="技能类型" required>
            <el-select v-model="editor.kind" aria-label="技能类型" aria-describedby="skill-type-hint"
              :disabled="activeSkill?.kind === 'platform' || !projectId">
              <el-option v-if="!activeSkill || activeSkill.kind === 'platform'" :label="skillLabels.platform.title" value="platform" />
              <el-option :label="skillLabels.module.title" value="module" />
              <el-option :label="skillLabels.overview.title" value="overview" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="editor.kind === 'module'" label="关联模块" required>
            <el-select v-model="editor.module" clearable aria-label="关联模块" :disabled="!validVersion"
              :placeholder="validVersion ? '请选择关联模块' : '请先选择用例版本'"
              :loading="loadingModules" loading-text="正在加载模块" :no-data-text="moduleLoadFailed ? '模块加载失败' : '当前范围暂无用例模块'">
              <el-option v-for="module in moduleOptions" :key="module" :label="module" :value="module" />
              <el-option v-if="originalModule && !moduleOptions.includes(originalModule)"
                :label="`${originalModule}（原关联）`" :value="originalModule" />
            </el-select>
            <div v-if="moduleLoadFailed" class="editor-field-hint">
              模块加载失败 <el-button link type="primary" @click="loadModules">重试</el-button>
            </div>
          </el-form-item>
        </div>
        <el-tabs v-model="editorTab" class="editor-tabs">
          <el-tab-pane name="body" label="技能正文">
            <div class="body-toolbar">
              <span id="skill-type-hint">{{ skillLabels[editor.kind].help }}</span>
              <div>
                <el-button v-if="!editor.body.trim()" link type="primary" :icon="Document" @click="insertTemplate">插入模板</el-button>
                <el-button v-else link type="primary" :icon="showRendered ? EditPen : View" @click="showRendered = !showRendered">
                  {{ showRendered ? '继续编辑' : '预览 Markdown' }}
                </el-button>
              </div>
            </div>
            <div v-if="showRendered" class="markdown body-preview" v-html="renderMarkdown(editor.body)" />
            <el-input v-else v-model="editor.body" type="textarea" aria-label="技能正文" :rows="11" :maxlength="skillBodyLimit"
              placeholder="使用 Markdown 编写技能，或点击上方「插入模板」开始。" show-word-limit />
          </el-tab-pane>
          <el-tab-pane name="rules" :label="ruleCount ? `执行约束 (${ruleCount})` : '执行约束'">
            <div class="rule-checks">
              <el-form-item label="提交前检查">
                <el-checkbox v-model="editor.rules.require_data">必须填写测试数据</el-checkbox>
                <el-checkbox v-model="editor.rules.require_device">必须选择测试设备</el-checkbox>
              </el-form-item>
              <el-form-item>
                <template #label>
                  执行前核对<HelpHint title="前置条件" help="准备目标取自每条用例的「前置条件」。自动准备的开关、列表权限、次数和时限在「平台执行规则skill」中统一设置。" />
                </template>
                <el-checkbox v-model="editor.rules.check_preconditions">必须填写并核对前置条件</el-checkbox>
              </el-form-item>
            </div>
            <div class="rule-section">
              界面检查
              <HelpHint title="界面检查">
                <div>界面检查需要 Midscene 桌面或 Android 执行器，通过识别应用截图核对预期。默认在最后一步完成后核对。</div>
                <div v-if="editor.kind === 'module'">逐步验证时，步骤与预期须逐行对应。某一步未通过时，停止当前用例。</div>
              </HelpHint>
              <span v-if="desktopRequired">需要 Midscene 执行器</span>
            </div>
            <div class="rule-options">
              <el-form-item v-if="editor.kind === 'module'" label="验证方式">
                <el-select v-model="editor.rules.verification" aria-label="验证方式">
                  <el-option v-for="(name, key) in verificationLabels" :key="key" :value="key" :label="name" />
                </el-select>
              </el-form-item>
              <el-form-item>
                <template #label>
                  用例失败后<HelpHint title="用例失败后" help="「保留现场」仅约束本条用例失败时的清理。执行器 v1.39.1 起，下一条用例仍可按自身需要恢复页面。" />
                </template>
                <el-select v-model="editor.rules.failure_recovery" aria-label="用例失败后">
                  <el-option v-for="(name, key) in recoveryLabels" :key="key" :value="key" :label="name" />
                </el-select>
              </el-form-item>
              <el-form-item v-if="editor.kind === 'overview'">
                <template #label>
                  前置条件准备方式<HelpHint title="前置条件准备方式">
                    <div>按 Skill 自动准备支持 Windows 和 Android 执行器 v1.43.0 及以上版本。请在应用概览中说明允许的操作和目标，并在平台开启「按用例自动准备」。目标 IP 可留空。</div>
                    <div v-if="editor.sensorMode === 'legacy'">旧版按固定 IP 连接，需要填写目标 IPv4。</div>
                  </HelpHint>
                </template>
                <el-select v-model="editor.sensorMode" aria-label="前置条件准备方式">
                  <el-option value="check" label="仅检查前置条件" />
                  <el-option value="skill" label="按 Skill 自动准备" />
                  <el-option v-if="editor.sensorMode === 'legacy'" value="legacy" label="指定 IP 并核对 TCP 连接（旧版 Windows）" />
                </el-select>
                <el-input v-if="editor.sensorMode !== 'check'" v-model="editor.rules.reuse_sensor_ip" aria-label="目标 IP"
                  class="sensor-ip" clearable maxlength="15" :placeholder="editor.sensorMode === 'skill' ? '目标 IPv4（可选）' : '旧版需要填写目标 IPv4'" />
              </el-form-item>
            </div>
            <el-form-item v-for="item in editorFields" :key="item.key">
              <template #label>
                {{ item.title }}<HelpHint :title="item.title">
                  <div>{{ item.placeholder }}</div>
                  <div v-if="item.key === 'forbidden_actions'">禁止操作由模型判断，不能替代设备权限控制。</div>
                </HelpHint>
              </template>
              <el-input v-model="editor.rules[item.key]" type="textarea" :aria-label="item.title" :rows="2"
                maxlength="800" placeholder="选填" />
            </el-form-item>
          </el-tab-pane>
        </el-tabs>
      </el-form>
      <template #footer>
        <span class="draft-note">{{ editor.body.trim() ? '发布后对新任务生效' : '请填写技能正文' }}</span>
        <el-button :disabled="saving" @click="editorOpen = false">取消</el-button>
        <el-button type="primary" :disabled="!validDraft" :loading="saving" @click="saveDraft">保存草稿</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="previewOpen" title="用例预检" size="min(780px, 100vw)" destroy-on-close>
      <SkillPrecheck v-if="previewOpen && selectedProject" :project="selectedProject" :library="executionLibrary"
        :version-name="trialVersion" :initial-module="trialModule" />
    </el-drawer>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ArrowDown, Delete, Document, DocumentChecked, EditPen, Plus, Setting, Upload, View } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createApplicationSkill, deleteApplicationSkill, getApplicationSkills, getPlatformSkills,
  publishApplicationSkill, updateApplicationSkill,
} from '@/api/applicationSkills'
import { getProjects } from '@/api/projects'
import { getModules } from '@/api/testcases'
import { createAiAssistantMarkdownRenderer } from '@/composables/renderAiAssistantMarkdown'
import HelpHint from '@/components/HelpHint.vue'
import { skillLabels } from './skillLabels'
import SkillPlatformRules from './SkillPlatformRules.vue'
import SkillPrecheck from './SkillPrecheck.vue'
import SkillRuleSummary from './SkillRuleSummary.vue'
import { desktopFields, recoveryLabels, sensorMode, skillDraft, skillTemplate, verificationLabels, verificationMode } from './skillRules'

const renderMarkdown = createAiAssistantMarkdownRenderer()
const libraries = { case_library: '用例基线', dev_library: '用例执行' }
const executionLibrary = 'dev_library'
const skillNameLimit = 80
const skillBodyLimit = 12000
const projects = ref([])
const projectId = ref(null)
const skills = ref([])
const softwareVersion = ref('')
const trialVersion = ref('')
const loadingProjects = ref(false)
const loadingSkills = ref(false)
const loadError = ref('')
const saving = ref(false)
const importing = ref(false)
const skillImportInput = ref(null)
const changingSkill = ref(false)
let skillRequest = 0
const activeSkill = ref(null)
const activeTab = ref('content')
const detailsOpen = ref(false)
const editorOpen = ref(false)
const editorTitle = ref('新增技能')
const editor = reactive({ library: '', name: '', body: '', kind: 'module', module: '', software_version: '', rules: {} })
const moduleOptions = ref([])
const loadingModules = ref(false)
const moduleLoadFailed = ref(false)
let moduleRequest = 0
const previewOpen = ref(false)
const trialModule = ref('')
const layer = ref('all')
const policyOpen = ref(false)
const newKind = computed(() => layer.value === 'all' ? 'module' : layer.value)
const canCreate = computed(() => !loadingSkills.value && !loadingProjects.value
  && (layer.value === 'platform' || Boolean(projectId.value)))
const editorTab = ref('body')
const showRendered = ref(false)

const selectedProject = computed(() => projects.value.find(project => project.id === projectId.value))
const projectVersions = computed(() => selectedProject.value?.versions ?? [])
const versions = computed(() => [...new Set(projectVersions.value
  .filter(version => version.name && version.category === executionLibrary)
  .map(version => version.name))])
const validVersion = computed(() => versions.value.includes(editor.software_version))
const filterVersions = computed(() => {
  const storedNames = skills.value.flatMap(skill => [skill, publishedRevision(skill)])
    .filter(skill => skill?.software_version && belongsToExecutionLibrary(skill))
    .map(skill => skill.software_version)
  return [...new Set([...versions.value, ...storedNames])]
})
const scopedSkills = computed(() => skills.value.filter(skill => skill.kind === 'platform' ||
  belongsToExecutionLibrary(skill) && (
    !softwareVersion.value || !skill.software_version || skill.software_version === softwareVersion.value
  )))
const originalModule = computed(() => {
  const skill = activeSkill.value
  return skill?.project === projectId.value && skill.library === editor.library
    && skill.software_version === editor.software_version ? skill.module : ''
})
const validModule = computed(() => editor.module && !loadingModules.value
  && (editor.module === originalModule.value || moduleOptions.value.includes(editor.module)))
const validDraft = computed(() => editor.name.trim() && editor.body.trim()
  && (editor.kind === 'platform' || (projectId.value && validVersion.value
    && (editor.kind === 'overview' || validModule.value))))
const activeBody = computed(() => renderMarkdown(activeSkill.value?.body))
const scopedCount = kind => scopedSkills.value.filter(skill => skill.kind === kind).length
const layerTabs = computed(() => [
  { name: 'all', count: scopedSkills.value.length },
  { name: 'platform', count: scopedCount('platform') },
  { name: 'overview', count: scopedCount('overview') },
  { name: 'module', count: scopedCount('module') },
])
const visibleSkills = computed(() => scopedSkills.value.filter(skill => layer.value === 'all' || skill.kind === layer.value))
const editorFields = computed(() => desktopFields.filter(field => editor.kind === 'module' || field.key !== 'completion_condition'))
const sensorEnabled = computed(() => editor.kind === 'overview' && editor.sensorMode !== 'check')
const desktopRequired = computed(() => editor.rules.check_preconditions || sensorEnabled.value
  || editor.rules.failure_recovery !== 'inherit'
  || (editor.kind === 'module' && editor.rules.verification !== 'auto')
  || editorFields.value.some(field => editor.rules[field.key]?.trim()))
const ruleCount = computed(() => [editor.rules.require_data, editor.rules.require_device, editor.rules.check_preconditions,
  editor.rules.failure_recovery !== 'inherit',
  sensorEnabled.value,
  editor.kind === 'module' && editor.rules.verification !== 'auto',
  ...editorFields.value.map(field => editor.rules[field.key]?.trim())].filter(Boolean).length)

function publishedRevision(skill) {
  return skill.revisions.at(-1)
}

function libraryLabel(skill) {
  return skill.kind === 'platform' ? '全部库' : libraries[skill.library] || '项目通用'
}

function scopeLabel(skill) {
  return skill.kind === 'platform' ? '所有项目 · 全部版本 · 全部模块'
    : [skill.software_version, skill.module || '全部模块'].join(' · ')
}

function canPreview(revision) {
  if (!revision || !versions.value.length) return false
  return revision.kind === 'platform' || (versions.value.includes(revision.software_version)
    && belongsToExecutionLibrary(revision))
}

function belongsToExecutionLibrary(skill) {
  if (skill.library) return skill.library === executionLibrary
  const matchingVersions = projectVersions.value.filter(version => version.name === skill.software_version)
  return !matchingVersions.length || matchingVersions.some(version => version.category === executionLibrary)
}

function errorText(error, fallback) {
  const data = error.response?.data
  const messages = value => value && typeof value === 'object' ? Object.values(value).flatMap(messages) : [value]
  return messages(data).filter(Boolean).join('、') || fallback
}

watch([editorOpen, projectId, () => editor.software_version, () => editor.kind], loadModules)

async function loadModules() {
  const request = ++moduleRequest
  moduleOptions.value = []
  moduleLoadFailed.value = false
  loadingModules.value = Boolean(editorOpen.value && projectId.value && validVersion.value && editor.kind === 'module')
  if (!loadingModules.value) return
  try {
    const result = await getModules({
      project: projectId.value,
      category: executionLibrary,
      version_name: editor.software_version,
    })
    if (request !== moduleRequest) return
    moduleOptions.value = result.filter(module => module.trim())
    if (editor.module !== originalModule.value && !moduleOptions.value.includes(editor.module)) editor.module = ''
  } catch {
    if (request === moduleRequest) moduleLoadFailed.value = true
  } finally {
    if (request === moduleRequest) loadingModules.value = false
  }
}

async function loadProjects() {
  loadingProjects.value = true
  loadError.value = ''
  try {
    const items = []
    let page = 1
    let response
    do {
      response = await getProjects({ page, page_size: 100 })
      items.push(...response.results)
      page += 1
    } while (response.next)
    projects.value = items
    projectId.value = items[0]?.id ?? null
    await loadSkills()
  } catch (error) {
    loadError.value = errorText(error, '加载项目失败')
  } finally {
    loadingProjects.value = false
  }
}

async function loadSkills() {
  const request = ++skillRequest
  loadingSkills.value = true
  loadError.value = ''
  try {
    const [platform, project] = await Promise.all([
      getPlatformSkills(), projectId.value ? getApplicationSkills(projectId.value) : [],
    ])
    if (request === skillRequest) skills.value = [...platform, ...project]
  } catch (error) {
    if (request === skillRequest) loadError.value = errorText(error, '加载技能失败')
  } finally {
    if (request === skillRequest) loadingSkills.value = false
  }
}

function changeProject() {
  skills.value = []
  softwareVersion.value = ''
  loadSkills()
}

function openDetails(skill) {
  activeSkill.value = skill
  activeTab.value = 'content'
  detailsOpen.value = true
}

function openEditor(skill, importedDraft) {
  activeSkill.value = skill ?? null
  editorTitle.value = skill ? '编辑技能草稿' : importedDraft ? '导入技能' : '新增技能'
  editorTab.value = 'body'
  showRendered.value = false
  Object.assign(editor, {
    // Keep existing project-wide skills in their original scope.
    library: skill?.library ?? executionLibrary,
    name: skill?.name ?? importedDraft?.name ?? '',
    body: skill?.body ?? importedDraft?.body ?? '',
    kind: skill?.kind ?? newKind.value,
    module: skill?.module ?? '',
    software_version: skill?.software_version ?? softwareVersion.value,
    sensorMode: skill ? sensorMode(skill.rules) : 'skill',
    rules: {
      require_device: false, require_data: false, check_preconditions: false, verification: 'auto',
      ready_condition: '', forbidden_actions: '', completion_condition: '', failure_recovery: 'inherit', ...skill?.rules,
    },
  })
  if (!validVersion.value) editor.software_version = ''
  editorOpen.value = true
}

function insertTemplate() {
  if (!editor.body.trim()) editor.body = skillTemplate(editor.kind, editor.module)
}

function chooseCreateMethod(command) {
  if (command === 'write') openEditor()
  if (command === 'import') skillImportInput.value?.click()
}

function importedSkillName(fileName, body) {
  const frontMatter = body.match(/^---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/)?.[1]
  const name = frontMatter?.match(/^name:[ \t]*([^\r\n]+)$/m)?.[1].trim().replace(/^(['"])(.*)\1$/, '$2')
  const heading = body.match(/^#[ \t]+([^\r\n]+)$/m)?.[1].replace(/[ \t]+#+[ \t]*$/, '').trim()
  return (name || heading || fileName.replace(/\.[^.]+$/, '').trim() || '导入技能').slice(0, skillNameLimit)
}

async function importSkillFile(event) {
  const input = event.target
  const file = input.files?.[0]
  input.value = ''
  if (!file || importing.value) return
  if (!/\.(md|markdown|txt)$/i.test(file.name)) {
    ElMessage.error('请选择 Markdown 或 TXT 文件')
    return
  }
  const bodyLimitMessage = `技能正文最多 ${skillBodyLimit} 个字符`
  if (file.size > skillBodyLimit * 4 + 3) {
    ElMessage.error(bodyLimitMessage)
    return
  }

  importing.value = true
  const currentProject = projectId.value
  const currentVersion = softwareVersion.value
  const currentLayer = layer.value
  try {
    const body = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()).trim()
    if (!body || body.includes('\u0000')) {
      ElMessage.error('文件没有可导入的文本')
      return
    }
    if (body.length > skillBodyLimit) {
      ElMessage.error(bodyLimitMessage)
      return
    }
    if (currentProject === projectId.value
      && currentVersion === softwareVersion.value && currentLayer === layer.value && !editorOpen.value) {
      openEditor(null, { name: importedSkillName(file.name, body), body })
    }
  } catch {
    ElMessage.error('无法读取文件，请确认文件采用 UTF-8 编码')
  } finally {
    importing.value = false
  }
}

async function saveDraft() {
  if (saving.value || !validDraft.value) return
  saving.value = true
  const data = skillDraft(editor, projectId.value)
  try {
    const saved = activeSkill.value
      ? await updateApplicationSkill(activeSkill.value.id, data)
      : await createApplicationSkill(data)
    editorOpen.value = false
    if (layer.value !== 'all') layer.value = data.kind
    if (softwareVersion.value && data.software_version) {
      softwareVersion.value = data.software_version
    }
    if (saved.has_draft) {
      await Promise.all([loadSkills(), publishDraft(saved, true)])
    } else {
      ElMessage.success('内容未变，当前版本已发布')
      await loadSkills()
    }
  } catch (error) {
    ElMessage.error(errorText(error, '保存技能失败'))
  } finally {
    saving.value = false
  }
}

async function publishDraft(skill, afterSave = false) {
  if (changingSkill.value) return
  if (skill.kind !== 'platform' && !versions.value.includes(skill.software_version)) {
    openEditor(skill)
    ElMessage.warning('请先选择用例版本并保存草稿')
    return
  }
  changingSkill.value = true
  try {
    const platform = skill.kind === 'platform'
    if (afterSave || platform) {
      const message = platform
        ? `发布「${skill.name}」后，所有项目的新任务都将使用这份规则。已有执行计划需要重新解析和审核，Midscene 执行器需要 1.28 或以上版本。是否立即发布？`
        : `是否立即发布「${skill.name}」？发布后对新任务生效。`
      await ElMessageBox.confirm(message, afterSave ? '草稿已保存' : '发布平台执行规则', {
        confirmButtonText: afterSave ? '确定发布' : '发布',
        cancelButtonText: afterSave ? '仅保存草稿' : '取消',
      })
    }
    const published = await publishApplicationSkill(skill.id)
    ElMessage.success(`已发布修订 ${publishedRevision(published).number}`)
    await loadSkills()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorText(error, '发布技能失败'))
  } finally {
    changingSkill.value = false
  }
}

async function removeSkill(skill) {
  if (changingSkill.value) return
  changingSkill.value = true
  try {
    const scope = skill.kind === 'platform' && publishedRevision(skill) ? '这将影响所有项目，已有执行计划需要重新解析和审核。' : ''
    await ElMessageBox.confirm(`${scope}确定删除「${skill.name}」及其发布记录吗？`, '删除技能', {
      type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消',
    })
    await deleteApplicationSkill(skill.id)
    ElMessage.success('技能已删除')
    await loadSkills()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorText(error, '删除技能失败'))
  } finally {
    changingSkill.value = false
  }
}

function formatPublishedAt(value) {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

function openPreview(skill) {
  trialVersion.value = skill?.software_version || softwareVersion.value
  trialModule.value = skill?.module || undefined
  previewOpen.value = true
}

onMounted(loadProjects)
</script>

<style scoped>
.workspace-card :deep(.el-card__header) { padding: 14px 18px; }
.workspace-card :deep(.el-card__body) { padding: 12px 16px 16px; }

.toolbar,
.toolbar-actions,
.filter-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}

.toolbar { gap: 8px 16px; font-size: 14px; }
.platform-tools { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
  margin-bottom: 12px; font-size: 13px; color: var(--el-text-color-regular); }
.toolbar-actions { margin-inline-start: auto; gap: 12px; }
.toolbar-actions :deep(.el-button + .el-button) { margin-left: 0; }
.filter-group { gap: 8px; }
.filter-group :deep(.el-select) { width: 152px; }
.project-filter :deep(.el-select) { width: min(190px, 60vw); }
.library-filter :deep(.el-select) { width: 110px; }
.load-error { margin-bottom: 10px; }
.editor-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 0 16px; }
.editor-field-hint { width: 100%; margin: 6px 0 0; color: var(--el-text-color-secondary); font-size: 12px; line-height: 1.45; }

.toolbar h1,
.toolbar h3 {
  margin: 0;
  color: var(--el-text-color-primary);
}

.toolbar h1 { display: inline-flex; align-items: center; font-size: 18px; }
.toolbar h3 { font-size: 15px; }
.muted { color: var(--el-text-color-secondary); font-size: 13px; }

.markdown { color: var(--el-text-color-regular); line-height: 1.65; overflow-wrap: anywhere; }
.markdown :deep(h3) { margin: 14px 0 5px; color: var(--el-text-color-primary); font-size: 15px; }
.markdown :deep(ul), .markdown :deep(ol) { padding-inline-start: 21px; margin-block: 6px 10px; }
.markdown :deep(p) { margin-block: 7px; }
.markdown :deep(pre) { overflow: auto; padding: 10px; background: var(--el-fill-color-light); }
.expanded-body { padding: 10px 16px; }
.layer-tabs :deep(.el-tabs__header) { margin-bottom: 12px; }
.layer-tabs :deep(.el-tabs__nav-wrap::after) { height: 1px; }
.layer-tabs :deep(.el-tabs__item) { font-size: 14px; }
.empty-skills { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 38px 10px; line-height: 1.6; font-size: 13px; }
.empty-skills strong { color: var(--el-text-color-primary); font-size: 14px; }
.empty-skills :deep(.el-button) { margin-top: 6px; }
.skill-form { max-height: calc(90vh - 114px); overflow-y: auto; padding-inline: 2px 8px; }
.skill-form :deep(.el-form-item) { margin-bottom: 12px; }
.skill-form :deep(.el-form-item__label) { margin-bottom: 6px; }
.skill-form :deep(.el-checkbox) { margin-right: 16px; }
.skill-form :deep(.el-checkbox__label) { white-space: normal; }
.body-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin: 0 0 9px; font-size: 13px; color: var(--el-text-color-regular); }
.body-preview { min-height: 246px; padding: 0 14px; border: 1px solid var(--el-border-color); border-radius: 4px; }
.rule-checks, .rule-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 20px; }
.rule-options > :only-child { grid-column: 1 / -1; }
.rule-section { display: flex; align-items: center; border-top: 1px solid var(--el-border-color-lighter); padding: 14px 0 12px; font-size: 14px; font-weight: 600; }
.rule-section span { margin-left: auto; font-size: 12px; font-weight: 400; color: var(--el-text-color-secondary); }
.sensor-ip { margin: 8px 0; }
.draft-note { float: left; color: var(--el-text-color-secondary); font-size: 13px; line-height: 32px; }
@media (max-width: 640px) {
  .rule-checks, .rule-options { grid-template-columns: 1fr; }
  .draft-note { display: none; }
  .filter-group { width: 100%; justify-content: space-between; }
  .filter-group :deep(.el-select) { width: calc(100% - 70px); }
}

</style>
