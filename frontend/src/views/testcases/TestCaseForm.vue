<template>
  <el-dialog
    v-model="dialogVisible"
    :title="dialogTitle"
    width="85%"
    top="5vh"
    :close-on-click-modal="false"
    :destroy-on-close="true"
    @close="handleClose"
  >
    <div v-if="isViewMode && navigation" class="detail-navigation" aria-label="当前用例列表导航">
      <span class="detail-navigation-scope">当前列表 · {{ navigation.total }} 条</span>
      <el-button :disabled="!navigation.hasPrevious || navigation.loading" @click="emit('navigate', -1)">← 上一条</el-button>
      <span class="detail-navigation-position">{{ navigation.position }} / {{ navigation.total }}</span>
      <el-button :disabled="!navigation.hasNext || navigation.loading" @click="emit('navigate', 1)">下一条 →</el-button>
    </div>
    <el-alert v-if="loadError" :title="loadError" type="error" :closable="false" show-icon />
    <div v-else ref="dialogContentRef" class="dialog-content" v-loading="loading">
      <el-form :model="form" ref="formRef" :rules="rules" label-width="100px" class="form-content" :disabled="isViewMode">
      <div class="form-section basic-info-section">
        <div class="section-title">基础信息</div>
        <div class="basic-info-grid">
          <el-form-item label="所属项目" prop="project">
            <el-select v-model="form.project" placeholder="请选择项目" @change="handleProjectChange">
              <el-option
                v-for="p in projects"
                :key="p.id"
                :label="p.name"
                :value="p.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="关联版本" prop="version">
            <el-select v-model="form.version" placeholder="请选择版本" clearable :disabled="!form.project">
              <el-option
                v-for="v in availableVersions"
                :key="v.id"
                :label="v.name"
                :value="v.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="模块名称" prop="module">
            <el-select
              v-model="form.module"
              placeholder="请选择或输入模块名称"
              filterable
              remote
              reserve-keyword
              allow-create
              default-first-option
              :remote-method="remoteModuleMethod"
              :loading="loading"
              @focus="handleModuleFocus"
              @change="handleModuleChange"
              @visible-change="handleModuleVisibleChange"
            >
              <el-option
                v-for="item in moduleOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="测试项" prop="test_item">
            <el-input v-model="form.test_item" placeholder="例如：用户名测试" />
          </el-form-item>
          <el-form-item class="case-title-field" label="用例标题" prop="title">
            <el-input v-model="form.title" placeholder="简明扼要地描述测试用例" />
          </el-form-item>
          <el-form-item label="测试设备" prop="test_devices">
            <span v-if="isViewMode" class="device-names">{{ deviceName || '—' }}</span>
            <el-select
              v-else
              v-model="form.test_devices"
              multiple
              collapse-tags
              collapse-tags-tooltip
              clearable
              filterable
              :disabled="!form.project"
              :loading="deviceLoading"
              :placeholder="form.project ? '选择测试设备（可多选）' : '请先选择项目'"
              no-data-text="该项目暂无启用的测试设备"
            >
              <el-option
                v-for="device in deviceOptions"
                :key="device.id"
                :label="device.is_enabled ? device.name : `${device.name}（停用）`"
                :value="device.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="优先级" prop="priority">
            <el-select v-model="form.priority">
              <el-option label="P0 - 紧急" value="P0" />
              <el-option label="P1 - 高" value="P1" />
              <el-option label="P2 - 中" value="P2" />
              <el-option label="P3 - 低" value="P3" />
            </el-select>
          </el-form-item>
          <el-form-item label="测试类型" prop="type">
            <el-select v-model="form.type" :disabled="!form.project" :loading="typeLoading" placeholder="请选择类型">
              <el-option
                v-for="type in typeOptions"
                :key="type.value"
                :label="type.label"
                :value="type.value"
                :disabled="type.disabled"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="执行方式" prop="execution_method">
            <el-select v-model="form.execution_method">
              <el-option label="人工" value="manual" />
              <el-option label="自动化" value="automated" />
            </el-select>
          </el-form-item>
          <el-form-item label="用例状态" prop="status">
            <el-select v-model="form.status" :disabled="!isEdit">
              <el-option label="PEND-待执行" value="pending" />
              <el-option label="N/A-待确定" value="na" />
              <el-option label="PASS-通过" value="pass" />
              <el-option label="FAIL-失败" value="fail" />
            </el-select>
          </el-form-item>
        </div>
      </div>

      <div class="form-section">
        <div class="section-title">详细步骤</div>
        
        <el-form-item label="前置条件" prop="preconditions">
          <el-input 
            v-model="form.preconditions" 
            type="textarea" 
            :rows="3" 
            placeholder="执行此用例前需要满足的条件"
          />
        </el-form-item>

        <el-form-item label="测试步骤" prop="steps">
          <el-input 
            v-model="form.steps" 
            type="textarea" 
            :rows="6" 
            placeholder="1. 第一步操作...&#10;2. 第二步操作..." 
          />
        </el-form-item>

        <el-form-item label="测试数据" prop="test_data">
          <el-input 
            v-model="form.test_data" 
            type="textarea" 
            :rows="3" 
            placeholder="请输入测试数据（可选）" 
          />
        </el-form-item>

        <el-form-item label="预期结果" prop="expected">
          <el-input 
            :model-value="isViewMode ? formatTestCaseText(form.expected) : form.expected"
            @update:model-value="form.expected = $event"
            type="textarea" 
            :rows="3" 
            placeholder="执行步骤后应达到的结果"
          />
        </el-form-item>
      </div>

      <!-- 附件区域 -->
      <div v-if="isEdit || isViewMode" class="attachments-section">
        <el-divider content-position="left">附件管理</el-divider>
        <div class="upload-container" v-if="!isViewMode">
          <el-upload
            class="upload-demo"
            action="#"
            :http-request="handleUpload"
            :show-file-list="false"
          >
            <el-button type="primary" plain icon="Upload">点击上传附件</el-button>
            <template #tip>
              <div class="el-upload__tip">
                支持上传图片、文档等文件，大小不超过 10MB
              </div>
            </template>
          </el-upload>
        </div>

        <el-table :data="attachments" style="width: 100%; margin-top: 15px;" border max-height="200">
          <el-table-column prop="name" label="文件名" min-width="200">
             <template #default="{ row }">
               <div style="display: flex; align-items: center;">
                 <el-icon style="margin-right: 5px;"><Document /></el-icon>
                 {{ row.name }}
               </div>
             </template>
          </el-table-column>
          <el-table-column prop="size" label="大小" width="120" align="center">
            <template #default="{ row }">
              {{ (row.size / 1024).toFixed(2) }} KB
            </template>
          </el-table-column>
          <el-table-column prop="uploaded_at" label="上传时间" width="180" align="center">
             <template #default="{ row }">
              {{ new Date(row.uploaded_at).toLocaleString() }}
            </template>
          </el-table-column>
          <el-table-column label="操作" width="150" align="center">
            <template #default="{ row }">
              <el-link :href="row.file_url" target="_blank" type="primary" :underline="false" style="margin-right: 15px;">
                <el-icon><Download /></el-icon> 下载
              </el-link>
              <el-button v-if="!isViewMode" link type="danger" @click="removeAttachment(row)">
                 <el-icon><Delete /></el-icon> 删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      </el-form>

      <!-- 相关记录 -->
      <div v-if="isEdit || isViewMode" class="form-section related-records-section">
        <div class="section-title">相关记录</div>
        <el-tabs class="records-tabs">
          <el-tab-pane label="成员备注">
            <section class="comments-section" aria-label="成员备注">
              <form v-if="canComment" class="comment-composer" @submit.prevent="submitComment">
                <h3>写备注</h3>
                <el-input
                  v-model="newComment"
                  type="textarea"
                  :autosize="{ minRows: 2, maxRows: 6 }"
                  aria-label="备注内容"
                  placeholder="输入备注内容"
                />
                <div class="comment-form-actions">
                  <el-button type="primary" native-type="submit" :loading="commentLoading" :disabled="!newComment.trim()">发布备注</el-button>
                </div>
              </form>

              <div class="records-list-header">
                <h3>历史备注</h3>
                <span v-if="comments.length" class="record-meta">{{ comments.length }} 条</span>
              </div>
              <ul v-if="comments.length" class="comment-list">
                <li v-for="comment in commentsByNewest" :key="comment.id" class="comment-item">
                  <div class="comment-header">
                    <span class="comment-author">
                      <el-icon class="comment-avatar" aria-hidden="true"><User /></el-icon>
                      {{ comment.author_name || '未知成员' }}
                    </span>
                    <time class="record-meta" :datetime="comment.created_at">{{ formatRecordTime(comment.created_at) }}</time>
                  </div>
                  <div class="comment-content">
                    <template v-if="editingCommentId === comment.id">
                      <el-input
                        v-model="editingContent"
                        type="textarea"
                        :rows="2"
                        aria-label="编辑备注内容"
                      />
                      <div class="comment-form-actions">
                        <el-button type="primary" size="small" @click="saveEditComment(comment.id)">保存</el-button>
                        <el-button size="small" @click="cancelEditComment">取消</el-button>
                      </div>
                    </template>
                    <p v-else class="comment-text">{{ comment.content }}</p>
                  </div>
                  <div class="comment-actions" v-if="comment.can_edit && editingCommentId !== comment.id && !isViewMode">
                    <el-button link type="primary" size="small" @click="startEditComment(comment)">编辑</el-button>
                    <el-button link type="danger" size="small" @click="handleDeleteComment(comment.id)">删除</el-button>
                  </div>
                </li>
              </ul>
              <p v-else class="records-empty">暂无备注</p>
            </section>
          </el-tab-pane>

          <el-tab-pane label="变更记录">
            <div class="log-container">
              <div v-if="logs.length" class="records-list-header record-meta">
                <span>按时间倒序</span>
                <span v-if="hasMoreLogs">已显示 {{ logs.length }} / {{ logsTotal }} 条</span>
                <span v-else>共 {{ logsTotal }} 条</span>
              </div>

              <el-timeline v-if="logs.length" class="log-timeline">
                <el-timeline-item
                  v-for="log in displayedLogs"
                  :key="log.id"
                  hide-timestamp
                  :type="log.action === 'Create' ? 'success' : 'primary'"
                >
                  <article class="log-event">
                    <div class="log-event-header">
                      <div class="log-heading">
                        <span class="log-operator">{{ log.operator_name || '系统' }}</span>
                        <span class="log-action" :class="getLogActionClass(log.action)">{{ getLogActionLabel(log.action) }}</span>
                      </div>
                      <time class="record-meta" :datetime="log.created_at">{{ formatRecordTime(log.created_at) }}</time>
                    </div>
                    <div v-if="log.changes.length" class="log-details">
                      <div v-for="(detail, detailIndex) in log.changes" :key="detailIndex" class="log-change-row">
                        <template v-if="detail.field">
                          <span class="log-field">{{ detail.field }}</span>
                          <div class="log-value log-before">
                            <span class="log-value-label">变更前</span>
                            <span class="log-value-text">{{ detail.before }}</span>
                          </div>
                          <span class="log-arrow" aria-hidden="true">→</span>
                          <div class="log-value log-after">
                            <span class="log-value-label">变更后</span>
                            <span class="log-value-text">{{ detail.after }}</span>
                          </div>
                        </template>
                        <span v-else class="log-summary-text">{{ detail.summary }}</span>
                      </div>
                    </div>
                  </article>
                </el-timeline-item>
              </el-timeline>
              <p v-else class="records-empty">{{ logsLoading ? '正在加载变更记录…' : '暂无变更记录' }}</p>
              <div v-if="hasMoreLogs" class="log-load-more">
                <el-button link type="primary" :loading="logsLoading" @click="loadMoreLogs">加载更多记录</el-button>
              </div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>
    </div>

    <template #footer>
      <div class="dialog-footer">
        <el-button v-if="loadError" @click="handleCancel" size="large">关闭</el-button>
        <template v-else-if="!isViewMode">
          <el-button type="primary" @click="save" :loading="loading" size="large">保存用例</el-button>
          <el-button @click="handleCancel" size="large">取消</el-button>
        </template>
        <template v-else>
          <el-button v-if="showEditAction" type="primary" @click="switchToEditMode" size="large" :disabled="!canEdit">编辑用例</el-button>
          <el-button @click="handleCancel" size="large">关闭</el-button>
        </template>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { formatTestCaseText, formatTestDevices } from '@/composables/formatTestCaseText'
import { ref, reactive, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { getTestCase, createTestCase, updateTestCase, uploadAttachment, deleteAttachment, getTestCaseLogs, getTestCaseComments, createTestCaseComment, updateTestCaseComment, deleteTestCaseComment, getModules } from '../../api/testcases'
import { getProjects } from '../../api/projects'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Upload, Document, Download, Delete, User } from '@element-plus/icons-vue'
import { caseTypeOptions, defaultCaseType } from '@/composables/testCaseTypes'
import { getCaseTypes } from '@/api/caseTypes'
import { getTestDevices } from '@/api/testDevices'

const props = defineProps({
  visible: {
    type: Boolean,
    default: false
  },
  mode: {
    type: String,
    default: 'create'
  },
  testCaseId: {
    type: [Number, String],
    default: null
  },
  defaultProject: {
    type: [Number, String],
    default: null
  },
  defaultVersion: {
    type: [Number, String],
    default: null
  },
  versionName: {
    type: String,
    default: ''
  },
  showEditAction: {
    type: Boolean,
    default: true
  },
  navigation: {
    type: Object,
    default: null
  }
})

const emit = defineEmits(['update:visible', 'saved', 'close', 'update:mode', 'navigate'])

const route = useRoute()
const router = useRouter()

const userRole = localStorage.getItem('user_role')
const canEdit = computed(() => ['admin', 'manager', 'tester'].includes(userRole))

const dialogVisible = computed({
  get: () => props.visible,
  set: (val) => emit('update:visible', val)
})

const dialogTitle = computed(() => {
  if (isViewMode.value) return '查看测试用例'
  if (isEdit.value) return '编辑测试用例'
  return '新建测试用例'
})

const isViewMode = computed(() => props.mode === 'view')
const isEdit = computed(() => props.mode === 'edit' && props.testCaseId)
const isExistingTestCase = computed(() => Boolean(props.testCaseId) && (isEdit.value || isViewMode.value))

const formRef = ref(null)
const dialogContentRef = ref(null)
const loading = ref(false)
const loadError = ref('')
const moduleOptions = ref([])
const projects = ref([])
const caseTypes = ref([])
const typeLoading = ref(false)
const typeOptions = computed(() => caseTypeOptions(caseTypes.value, { includeDisabledCode: form.type }))
let typeRequestId = 0
const devices = ref([])
const deviceName = ref('')
const deviceLoading = ref(false)
const deviceOptions = computed(() => devices.value.filter(device =>
  device.is_enabled || form.test_devices.includes(device.id)
))
let deviceRequestId = 0
const attachments = ref([])
const logs = ref([])
const logsTotal = ref(0)
const logsLoading = ref(false)
const logsPageSize = 20
const comments = ref([])
const commentsByNewest = computed(() => [...comments.value].sort((left, right) => (
  Date.parse(right.created_at) - Date.parse(left.created_at) || right.id - left.id
)))
const commentLoading = ref(false)
const newComment = ref('')
const editingCommentId = ref(null)
const editingContent = ref('')
const commentDrafts = new Map()
let loadRequestId = 0
let commentsRequestId = 0

const canComment = computed(() => Boolean(isExistingTestCase.value))
const hasMoreLogs = computed(() => logs.value.length < logsTotal.value)

const logActionLabels = {
  Create: '新建用例',
  Update: '更新用例',
  Import: '导入用例',
  Delete: '移入回收站',
  Restore: '恢复用例'
}

const logFieldLabels = {
  project: '所属项目',
  version: '关联版本',
  module: '模块名称',
  test_item: '测试项',
  title: '用例标题',
  priority: '优先级',
  type: '测试类型',
  execution_method: '执行方式',
  status: '执行状态',
  assigned_to: '执行人',
  preconditions: '前置条件',
  steps: '测试步骤',
  test_data: '测试数据',
  test_device: '测试设备',
  test_devices: '测试设备',
  expected: '预期结果'
}

const displayLogValue = (value) => {
  const normalizedValue = String(value ?? '').trim()
  return normalizedValue || '未填写'
}

const getLogActionLabel = (action) => logActionLabels[action] || action || '更新用例'
const getLogActionClass = (action) => `log-action--${String(action || '').toLowerCase()}`
const recordTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})

const formatRecordTime = (value) => {
  if (!value) return '—'
  const time = new Date(value)
  return Number.isNaN(time.getTime()) ? '—' : recordTimeFormatter.format(time)
}

const getLogDetails = (content) => {
  if (typeof content !== 'string' || !content.trim()) return []

  return content.split('\n').map((line) => {
    const text = line.trim()
    if (!text) return null

    const assigned = text.match(/^Assigned to\s+(.+)$/i)
    if (assigned) {
      return { field: '执行人', before: '未分配', after: assigned[1].trim() }
    }

    const importedFromVersion = text.match(/^Imported from version\s+(.+)$/i)
    if (importedFromVersion) {
      return { summary: `从版本 ${importedFromVersion[1].trim()} 导入` }
    }

    const summaries = {
      'Created test case': '已创建此用例',
      'Imported via file': '从文件导入',
      'Moved to Recycle Bin': '已移入回收站',
      'Batch moved to Recycle Bin': '批量移入回收站',
      'Restored from Recycle Bin': '已从回收站恢复'
    }
    if (summaries[text]) return { summary: summaries[text] }

    const change = text.match(/^([^:]+):\s*(.*?)\s*->\s*(.*)$/)
    if (change) {
      const [, field, before, after] = change
      return {
        field: logFieldLabels[field.trim()] || field.trim(),
        before: displayLogValue(before),
        after: displayLogValue(after)
      }
    }

    if (text.startsWith('Batch update:')) return { summary: '已批量更新用例字段' }
    return { summary: text }
  }).filter(Boolean)
}

const displayedLogs = computed(() => logs.value.map(log => ({
  ...log,
  changes: getLogDetails(log.content),
})))

const form = reactive({
  project: null,
  version: null,
  module: '',
  test_item: '',
  title: '',
  priority: 'P2',
  type: '',
  execution_method: 'manual',
  status: 'pending',
  preconditions: '',
  steps: '',
  test_data: '',
  test_devices: [],
  expected: ''
})

const availableVersions = computed(() => {
  if (!form.project) return []
  const project = projects.value.find(p => p.id === form.project)
  return project ? (project.versions || []) : []
})

const rules = {
  project: [{ required: true, message: '请选择所属项目', trigger: 'change' }],
  version: [{ required: true, message: '请选择关联版本', trigger: 'change' }],
  title: [{ required: true, message: '请输入用例标题', trigger: 'blur' }],
  type: [{ required: true, message: '请选择测试类型', trigger: 'change' }],
  execution_method: [{ required: true, message: '请选择执行方式', trigger: 'change' }],
  module: [{ required: true, message: '请输入模块名称', trigger: ['blur', 'change'] }],
  test_item: [{ required: true, message: '请输入测试项', trigger: 'blur' }],
}

const loadCaseTypes = async (projectId, resetType = true) => {
  const requestId = ++typeRequestId
  caseTypes.value = []
  if (resetType) form.type = ''
  if (!projectId) {
    return
  }
  typeLoading.value = true
  try {
    const response = await getCaseTypes(projectId)
    if (requestId !== typeRequestId) return
    caseTypes.value = response.results || response
    if (resetType) form.type = defaultCaseType(caseTypes.value)
  } catch (error) {
    if (requestId === typeRequestId) ElMessage.error('加载用例类型失败')
  } finally {
    if (requestId === typeRequestId) typeLoading.value = false
  }
}

const loadTestDevices = async projectId => {
  const requestId = ++deviceRequestId
  devices.value = []
  deviceLoading.value = Boolean(projectId)
  if (!projectId) return
  try {
    const response = await getTestDevices(projectId)
    if (requestId === deviceRequestId) devices.value = response
  } catch {
    if (requestId === deviceRequestId) ElMessage.error('加载测试设备失败')
  } finally {
    if (requestId === deviceRequestId) deviceLoading.value = false
  }
}

const handleProjectChange = () => {
  form.version = null
  form.test_devices = []
  deviceName.value = ''
  loadCaseTypes(form.project)
  loadTestDevices(form.project)
}

const fetchLogs = async ({ append = false } = {}) => {
  if (!props.testCaseId) return
  if (append && !hasMoreLogs.value) return

  const caseId = props.testCaseId
  const requestId = loadRequestId
  const offset = append ? logs.value.length : 0
  logsLoading.value = true
  try {
    const res = await getTestCaseLogs(caseId, { limit: logsPageSize, offset })
    if (requestId !== loadRequestId || String(caseId) !== String(props.testCaseId)) return
    const page = Array.isArray(res) ? res : (res.results || [])
    logs.value = append ? [...logs.value, ...page] : page
    logsTotal.value = Number.isFinite(res?.count) ? res.count : logs.value.length
  } catch (error) {
    console.error('Failed to fetch logs', error)
  } finally {
    if (requestId === loadRequestId) logsLoading.value = false
  }
}

const loadMoreLogs = () => fetchLogs({ append: true })

const fetchComments = async () => {
  if (!props.testCaseId) return
  const caseId = props.testCaseId
  const requestId = loadRequestId
  const commentsRequest = ++commentsRequestId
  try {
    const res = await getTestCaseComments(caseId)
    if (requestId !== loadRequestId || commentsRequest !== commentsRequestId) return
    comments.value = res
  } catch (error) {
    console.error('Failed to fetch comments', error)
  }
}

const submitComment = async () => {
  if (commentLoading.value || !newComment.value.trim()) return
  const caseId = props.testCaseId
  const requestId = loadRequestId
  const content = newComment.value
  commentLoading.value = true
  try {
    const comment = await createTestCaseComment({
      test_case: caseId,
      content
    })
    ElMessage.success('备注发布成功')
    if (commentDrafts.get(String(caseId)) === content) commentDrafts.delete(String(caseId))
    if (requestId === loadRequestId) {
      if (!comments.value.some(note => note.id === comment.id)) comments.value = [...comments.value, comment]
      if (newComment.value === content) newComment.value = ''
      fetchComments()
    }
  } catch (error) {
    ElMessage.error('发布备注失败')
  } finally {
    commentLoading.value = false
  }
}

const startEditComment = (comment) => {
  editingCommentId.value = comment.id
  editingContent.value = comment.content
}

const cancelEditComment = () => {
  editingCommentId.value = null
  editingContent.value = ''
}

const saveEditComment = async (id) => {
  if (!editingContent.value.trim()) return
  
  try {
    await updateTestCaseComment(id, {
      content: editingContent.value
    })
    ElMessage.success('备注更新成功')
    cancelEditComment()
    fetchComments()
  } catch (error) {
    console.error(error)
    ElMessage.error(error.response?.data?.detail || '更新失败，可能已超过编辑时限')
  }
}

const handleDeleteComment = async (id) => {
  try {
    await ElMessageBox.confirm('确定要删除这条备注吗？', '提示', { type: 'warning' })
    await deleteTestCaseComment(id)
    ElMessage.success('删除成功')
    fetchComments()
  } catch (error) {
    if (error !== 'cancel') {
        ElMessage.error(error.response?.data?.detail || '删除失败')
    }
  }
}

const remoteModuleMethod = async (query) => {
  if (!form.project || !form.version) {
    moduleOptions.value = [];
    return;
  }

  loading.value = true;
  try {
    const params = { project_id: form.project, version_id: form.version };
    if (query) {
      params.search = query;
    }
    const res = await getModules(params);
    moduleOptions.value = res.map(m => ({ label: m, value: m }));
  } catch (error) {
    console.error('Failed to fetch modules', error);
    moduleOptions.value = [];
  } finally {
    loading.value = false;
  }
};

const handleModuleFocus = async () => {
  if (form.project && form.version) {
    await remoteModuleMethod('');
  }
};

const handleModuleChange = (val) => {
  if (!val) {
    moduleOptions.value = []
  }
}

const handleModuleVisibleChange = (visible) => {
  if (!visible && !form.module) {
    moduleOptions.value = []
  }
}

const loadData = async () => {
  const requestId = ++loadRequestId
  const caseId = props.testCaseId
  loading.value = true
  loadError.value = ''
  try {
    const projRes = await getProjects({ page_size: 100 })
    if (requestId !== loadRequestId) return
    projects.value = projRes.results || []

    resetForm()
    newComment.value = commentDrafts.get(String(caseId)) || ''

    if (props.defaultProject) {
      form.project = parseInt(props.defaultProject)
    }
    if (props.defaultVersion) {
      form.version = parseInt(props.defaultVersion)
    }

    if (caseId && (props.mode === 'edit' || props.mode === 'view')) {
      const res = await getTestCase(caseId)
      if (requestId !== loadRequestId) return
      Object.assign(form, {
        project: typeof res.project === 'object' ? res.project.id : res.project,
        version: typeof res.version === 'object' ? res.version?.id : res.version,
        module: res.module || '',
        test_item: res.test_item || '',
        title: res.title || '',
        priority: res.priority || 'P2',
        type: res.type || '',
        execution_method: res.execution_method || 'manual',
        status: res.status || 'pending',
        preconditions: res.preconditions || '',
        steps: res.steps || '',
        test_data: res.test_data || '',
        test_devices: res.test_devices ?? (res.test_device ? [res.test_device] : []),
        expected: res.expected || ''
      })
      attachments.value = res.attachments || []
      deviceName.value = formatTestDevices(res)
      await Promise.all([loadCaseTypes(form.project, false), loadTestDevices(form.project)])
      if (requestId !== loadRequestId) return
      
      if (form.module && !moduleOptions.value.some(option => option.value === form.module)) {
        moduleOptions.value.push({ label: form.module, value: form.module })
      }
      
      fetchLogs()
      fetchComments()
    } else if (form.project) {
      await Promise.all([loadCaseTypes(form.project), loadTestDevices(form.project)])
    }
  } catch (error) {
    if (requestId === loadRequestId) {
      console.error(error)
      loadError.value = [403, 404].includes(error.response?.status)
        ? '该用例已删除、不存在或你没有查看权限。'
        : '用例数据加载失败，请稍后重试。'
    }
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}

const resetForm = () => {
  typeRequestId += 1
  typeLoading.value = false
  deviceRequestId += 1
  deviceLoading.value = false
  devices.value = []
  deviceName.value = ''
  Object.assign(form, {
    project: null,
    version: null,
    module: '',
    test_item: '',
    title: '',
    priority: 'P2',
    type: '',
    execution_method: 'manual',
    status: 'pending',
    preconditions: '',
    steps: '',
    test_data: '',
    test_devices: [],
    expected: ''
  })
  attachments.value = []
  moduleOptions.value = []
  logs.value = []
  logsTotal.value = 0
  logsLoading.value = false
  comments.value = []
  caseTypes.value = []
  newComment.value = ''
  editingCommentId.value = null
  editingContent.value = ''
}

const save = async () => {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (valid) {
      loading.value = true
      try {
        if (isEdit.value) {
          await updateTestCase(props.testCaseId, form)
          ElMessage.success('更新成功')
        } else {
          const res = await createTestCase(form)
          ElMessage.success('创建成功')
        }
        emit('saved')
        handleCancel()
      } catch (error) {
        ElMessage.error(error.response?.data?.test_devices?.[0] || '保存失败')
      } finally {
        loading.value = false
      }
    }
  })
}

const handleUpload = async (options) => {
  const formData = new FormData()
  formData.append('file', options.file)
  formData.append('name', options.file.name)
  formData.append('size', options.file.size)
  formData.append('test_case', props.testCaseId)

  try {
    const res = await uploadAttachment(formData)
    attachments.value.unshift(res)
    ElMessage.success('上传成功')
  } catch (error) {
    ElMessage.error('上传失败')
  }
}

const removeAttachment = async (row) => {
  ElMessageBox.confirm('确定要删除该附件吗？', '提示', {
    type: 'warning'
  }).then(async () => {
    try {
      await deleteAttachment(row.id)
      attachments.value = attachments.value.filter(a => a.id !== row.id)
      ElMessage.success('附件已删除')
    } catch (error) {
      ElMessage.error('删除附件失败')
    }
  })
}

const switchToEditMode = () => {
  emit('update:mode', 'edit')
}

const handleCancel = () => {
  dialogVisible.value = false
}

const handleClose = () => {
  commentDrafts.clear()
  resetForm()
  if (formRef.value) {
    formRef.value.resetFields()
  }
  emit('close')
}

watch([() => props.visible, () => props.testCaseId], ([visible, caseId], [wasVisible, previousCaseId] = []) => {
  if (wasVisible && previousCaseId && String(previousCaseId) !== String(caseId)) {
    commentDrafts.set(String(previousCaseId), newComment.value)
  }
  if (visible) {
    if (dialogContentRef.value) dialogContentRef.value.scrollTop = 0
    loadData()
  } else {
    loadRequestId += 1
    commentDrafts.clear()
  }
}, { immediate: true })
</script>

<style scoped>
.detail-navigation {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
  padding: 0 10px 14px 0;
}
.detail-navigation-scope {
  margin-right: 8px;
  color: #909399;
  font-size: 12px;
}
.detail-navigation-position {
  min-width: 58px;
  color: #606266;
  font-size: 13px;
  text-align: center;
}
.dialog-content {
  max-height: 65vh;
  overflow-y: auto;
  padding-right: 10px;
}
.form-section {
  background-color: #fff;
  padding: 20px 24px;
  border-radius: 8px;
  border: 1px solid #ebeef5;
  margin-bottom: 20px;
}
.section-title {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 20px;
  padding-left: 12px;
  border-left: 4px solid #409eff;
  line-height: 1.2;
}
.basic-info-section {
  container: case-basic-info / inline-size;
}
.basic-info-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 18px 24px;
}
.basic-info-grid :deep(.el-form-item) {
  min-width: 0;
  margin-bottom: 0;
}
.basic-info-grid :deep(.el-select) {
  width: 100%;
}
.device-names {
  color: var(--el-text-color-regular);
  white-space: pre-line;
  overflow-wrap: anywhere;
}
.case-title-field {
  grid-column: span 3;
}
@container case-basic-info (max-width: 1080px) {
  .basic-info-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 16px;
  }
  .case-title-field {
    grid-column: auto;
  }
}
@container case-basic-info (max-width: 520px) {
  .basic-info-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .basic-info-grid :deep(.el-form-item) {
    flex-direction: column;
  }
  .basic-info-grid :deep(.el-form-item__label) {
    width: auto !important;
    height: auto;
    justify-content: flex-start;
    padding: 0;
    margin-bottom: 4px;
    line-height: 1.4;
  }
  .basic-info-grid :deep(.el-form-item__content) {
    margin-left: 0 !important;
  }
}
.dialog-footer {
  display: flex;
  justify-content: center;
  gap: 20px;
}
.attachments-section {
  margin-top: 20px;
}
.upload-container {
  margin-bottom: 15px;
}
.related-records-section {
  container: case-records / inline-size;
}
.related-records-section > .section-title {
  margin-bottom: 10px;
}
.records-tabs :deep(.el-tabs__header) {
  margin-bottom: 16px;
}
.records-list-header,
.comment-header,
.log-event-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 14px;
}
.records-list-header {
  margin-bottom: 10px;
}
.record-meta {
  color: var(--el-text-color-regular);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.comment-composer {
  margin-bottom: 20px;
  padding: 12px 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: var(--el-fill-color-light);
}
.comment-composer h3,
.records-list-header h3 {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 600;
}
.comment-composer h3 {
  margin-bottom: 8px;
}
.comment-form-actions,
.comment-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 8px;
}
.comment-list,
.log-timeline {
  margin: 0;
  padding: 0;
  list-style: none;
}
.comment-list {
  display: grid;
  gap: 8px;
}
.comment-item,
.log-event {
  padding: 12px 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: var(--el-bg-color);
}
.comment-author {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  overflow-wrap: anywhere;
  color: var(--el-text-color-primary);
  font-weight: 600;
}
.comment-avatar {
  flex: none;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary-dark-2);
}
.comment-content {
  margin: 6px 0 0 36px;
}
.comment-text,
.log-value-text,
.log-summary-text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.55;
}
.comment-text {
  margin: 0;
  color: var(--el-text-color-regular);
}
.records-empty {
  margin: 0;
  padding: 24px 12px;
  border: 1px dashed var(--el-border-color);
  border-radius: 8px;
  color: var(--el-text-color-secondary);
  text-align: center;
}
.log-container {
  padding: 0;
}
.log-timeline :deep(.el-timeline-item__node),
.log-timeline :deep(.el-timeline-item__tail) {
  top: 15px;
}
.log-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.log-operator {
  overflow-wrap: anywhere;
  color: var(--el-text-color-primary);
  font-weight: 600;
}
.log-action {
  padding: 1px 7px;
  border-radius: 999px;
  color: #337ecc;
  background: #ecf5ff;
  font-size: 12px;
}
.log-action--create,
.log-action--import,
.log-action--restore {
  color: #529b2e;
  background: #f0f9eb;
}
.log-action--delete {
  color: #f56c6c;
  background: #fef0f0;
}
.log-details {
  display: grid;
  gap: 8px;
  margin-top: 10px;
}
.log-change-row {
  display: grid;
  grid-template-columns: minmax(4.5em, 8em) minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: stretch;
  gap: 8px;
  color: var(--el-text-color-regular);
  font-size: 13px;
}
.log-field {
  align-self: center;
  overflow-wrap: anywhere;
  color: #475467;
  font-weight: 600;
}
.log-value {
  display: grid;
  align-content: start;
  gap: 3px;
  min-width: 0;
  padding: 6px 9px;
  border-radius: 5px;
  background: var(--el-fill-color-light);
}
.log-value-label {
  color: var(--el-text-color-regular);
  font-size: 12px;
}
.log-arrow {
  align-self: center;
  color: var(--el-text-color-secondary);
}
.log-after {
  background: var(--el-color-primary-light-9);
  color: var(--el-text-color-primary);
}
.log-after .log-value-label {
  color: var(--el-color-primary-dark-2);
}
.log-summary-text {
  grid-column: 1 / -1;
}
.log-load-more {
  padding: 4px 0 0;
  text-align: center;
}
@container case-records (max-width: 520px) {
  .comment-content {
    margin-inline-start: 0;
  }
  .log-change-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 5px;
  }
  .log-arrow {
    display: none;
  }
}
</style>
