<template>
  <div class="test-case-list">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <div class="list-toolbar-title">
            <h3>{{ currentVersionName ? currentVersionName + ' ' : '' }}用例列表</h3>
          </div>
          <div class="filter-toolbar-left">
            <el-checkbox v-model="filters.myTasks" @change="handleSearch" label="只看我的" />
            <el-button link type="primary" :aria-expanded="filtersExpanded" @click="filtersExpanded = !filtersExpanded">
              {{ filtersExpanded ? '收起筛选' : '展开筛选' }}
              <el-icon class="filter-toggle-icon" :class="{ expanded: filtersExpanded }"><ArrowDown /></el-icon>
            </el-button>
            <el-tag v-if="activeFilterCount" type="info" size="small">已选 {{ activeFilterCount }} 项</el-tag>
          </div>
          <div class="filter-toolbar-actions">
            <el-button type="primary" :icon="Search" @click="handleSearch">查询</el-button>
            <el-button :icon="Refresh" @click="resetFilters">重置</el-button>
          </div>
          <div class="list-toolbar-actions">
            <el-button v-if="canAssign && selectedProjectId && isExecutionLibrary" type="warning" icon="User" @click="goToAssignment">
              任务分配
            </el-button>
            <el-button v-if="canEdit && selectedProjectId && filters.version && isExecutionLibrary" :icon="VideoPlay" @click="openAutomation">
              自动执行
            </el-button>
            <el-button v-if="canEdit" type="primary" icon="Plus" @click="openCreateDialog">
              新建用例
            </el-button>
            
            <template v-if="canImport">
              <el-dropdown @command="handleImportCommand">
                <el-button icon="Upload">
                  导入用例 <el-icon class="el-icon--right"><arrow-down /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="excel">Excel 导入</el-dropdown-item>
                    <el-dropdown-item v-if="canImportHistory" command="history" :disabled="!selectedProjectId">从历史版本导入</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <input 
                type="file" 
                ref="fileInput" 
                style="display: none" 
                accept=".csv, .xlsx" 
                @change="handleImportFile"
              />
            </template>

            <el-dropdown @command="handleExport">
              <el-button icon="Download">
                导出用例 <el-icon class="el-icon--right"><arrow-down /></el-icon>
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="xlsx">导出为 Excel</el-dropdown-item>
                  <el-dropdown-item command="csv">导出为 CSV</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>

            <!-- Column Settings -->
            <el-popover placement="bottom-end" title="显示列设置" :width="200" trigger="click">
              <template #reference>
                 <el-button icon="Setting" circle title="自定义显示列" />
              </template>
              <div class="column-settings-list">
                <el-checkbox v-model="columnSettings.id" value="ID" style="display: block">ID</el-checkbox>
                <el-checkbox v-model="columnSettings.module" value="模块名称" style="display: block">模块名称</el-checkbox>
                <el-checkbox v-model="columnSettings.test_item" value="测试项" style="display: block">测试项</el-checkbox>
                <el-checkbox v-model="columnSettings.title" value="用例标题" style="display: block">用例标题</el-checkbox>
                <el-checkbox v-model="columnSettings.preconditions" value="前置条件" style="display: block">前置条件</el-checkbox>
                <el-checkbox v-model="columnSettings.steps" value="测试步骤" style="display: block">测试步骤</el-checkbox>
                <el-checkbox v-model="columnSettings.test_data" value="测试数据" style="display: block">测试数据</el-checkbox>
                <el-checkbox v-model="columnSettings.test_device" value="测试设备" style="display: block">测试设备</el-checkbox>
                <el-checkbox v-model="columnSettings.expected" value="预期结果" style="display: block">预期结果</el-checkbox>
                <el-checkbox v-model="columnSettings.priority" value="优先级" style="display: block">优先级</el-checkbox>
                <el-checkbox v-model="columnSettings.type" value="测试类型" style="display: block">测试类型</el-checkbox>
                <el-checkbox v-model="columnSettings.execution_method" value="执行方式" style="display: block">执行方式</el-checkbox>
                <el-checkbox v-model="columnSettings.version_name" value="版本" style="display: block">版本</el-checkbox>
                <el-checkbox v-model="columnSettings.assigned_to_name" value="指派给" style="display: block">指派给</el-checkbox>
                <el-checkbox v-model="columnSettings.status" value="状态" style="display: block">状态</el-checkbox>
                <el-checkbox v-model="columnSettings.operation" value="操作" style="display: block">操作</el-checkbox>
              </div>
            </el-popover>
          </div>
        </div>
      </template>

        <!-- 筛选栏 -->
        <el-form :model="filters" class="filters" :class="{ 'filters-expanded': filtersExpanded }" label-width="76px">
          <el-collapse-transition>
          <el-row v-show="filtersExpanded" :gutter="20" class="advanced-filters">
            <template v-if="!props.projectId">
              <el-col :xs="24" :sm="12" :md="12" :lg="6">
                <el-form-item label="项目" style="width: 100%">
                  <el-select v-model="filters.project" placeholder="选择项目" filterable clearable style="width: 100%" @change="handleProjectChange">
                    <el-option v-for="project in availableProjects" :key="project.id" :label="project.name" :value="String(project.id)" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="12" :lg="6">
                <el-form-item label="用例库" style="width: 100%">
                  <el-select v-model="filters.library" placeholder="全部用例库" clearable :disabled="!filters.project" style="width: 100%" @change="handleLibraryChange">
                    <el-option label="执行库" value="dev_library" />
                    <el-option label="基线库" value="case_library" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="12" :lg="6">
                <el-form-item label="版本" style="width: 100%">
                  <el-select v-model="filters.version" placeholder="全部版本" filterable clearable :disabled="!filters.project" style="width: 100%" @change="handleVersionChange">
                    <el-option v-for="version in availableVersions" :key="version.id" :label="version.name" :value="String(version.id)" />
                  </el-select>
                </el-form-item>
              </el-col>
            </template>
            <el-col :xs="24" :sm="12" :md="12" :lg="6">
            <el-form-item label="标题" style="width: 100%">
              <el-input v-model="filters.title" placeholder="输入标题搜索" clearable />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="12" :lg="6">
            <el-form-item label="模块" style="width: 100%">
              <el-select 
                v-model="filters.module" 
                placeholder="选择模块" 
                clearable 
                filterable 
                style="width: 100%"
                @visible-change="handleModuleDropdownVisible"
              >
                <el-option 
                  v-for="mod in modules" 
                  :key="mod" 
                  :label="mod || 'Uncategorized'" 
                  :value="mod" 
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="12" :lg="6">
            <el-form-item label="优先级" style="width: 100%">
              <el-select v-model="filters.priority" placeholder="选择优先级" clearable style="width: 100%">
                <el-option label="P0 - 紧急" value="P0" />
                <el-option label="P1 - 高" value="P1" />
                <el-option label="P2 - 中" value="P2" />
                <el-option label="P3 - 低" value="P3" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="12" :lg="6">
             <el-form-item label="测试类型" style="width: 100%">
              <el-select v-model="filters.type" placeholder="选择类型" clearable :disabled="!selectedProjectId" style="width: 100%">
                <el-option v-for="type in filterTypeOptions" :key="type.value" :label="type.label" :value="type.value" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="12" :lg="6">
            <el-form-item label="执行方式" style="width: 100%">
              <el-select v-model="filters.execution_method" placeholder="全部方式" clearable style="width: 100%">
                <el-option label="人工" value="manual" />
                <el-option label="自动化" value="automated" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12" :md="12" :lg="6">
             <el-form-item label="状态" style="width: 100%">
              <el-select v-model="filters.status" placeholder="选择状态" clearable style="width: 100%">
                <el-option label="PASS-通过" value="pass" />
                <el-option label="FAIL-失败" value="fail" />
                <el-option label="N/A-待确定" value="na" />
                <el-option label="PEND-待执行" value="pending" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
          </el-collapse-transition>
      </el-form>

      <!-- 批量操作 -->
      <transition name="el-fade-in">
        <div class="batch-ops" v-if="selectedIds.length > 0 && canEdit">
          <div class="batch-left">
            <el-icon class="info-icon"><InfoFilled /></el-icon>
            <span>已选择 {{ selectedIds.length }} 项</span>
          </div>
          <div class="batch-right">
            <el-button v-if="canDelete" type="danger" plain icon="Delete"
              :disabled="batchDeleting || batchUpdating" @click="handleBatchDelete">批量删除</el-button>
            <el-popover v-model:visible="batchUpdateVisible" placement="bottom-end" :width="390" trigger="click">
              <template #reference>
                <el-button type="primary" plain :loading="batchUpdating" :disabled="batchDeleting">
                  批量更新 <el-icon class="el-icon--right"><arrow-down /></el-icon>
                </el-button>
              </template>
              <div class="batch-update-menu">
                <div class="batch-update-hint">将选中的 {{ selectedIds.length }} 条用例更新为</div>
                <section class="batch-update-group batch-devices">
                  <div class="batch-update-group-title">测试设备（可多选）</div>
                  <div v-if="!batchProject" class="device-hint">请选择同一项目下的用例</div>
                  <div v-else-if="deviceLoading" class="device-hint">正在加载测试设备…</div>
                  <div v-else-if="deviceError" class="device-hint">加载测试设备失败，请重新打开批量更新</div>
                  <template v-else>
                    <el-checkbox-group v-if="batchDevices.length" v-model="checkedDevices" class="batch-update-options" aria-label="测试设备">
                      <el-checkbox v-for="device in batchDevices" :key="device.id" :value="device.id" :title="device.name">
                        {{ device.name }}
                      </el-checkbox>
                    </el-checkbox-group>
                    <div v-else class="device-hint">该项目暂无启用的测试设备</div>
                    <div class="device-actions">
                      <span class="device-hint">应用后替换原有设备</span>
                      <el-button link type="danger" size="small" :disabled="batchUpdating || !hasDevices" @click="clearBatchDevices">清空设备</el-button>
                      <el-button type="primary" size="small" :disabled="batchUpdating || !checkedDevices.length"
                        @click="handleBatchUpdate({ test_devices: [...checkedDevices] })">应用设备</el-button>
                    </div>
                  </template>
                </section>
                <section v-for="group in batchUpdateGroups" :key="group.field" class="batch-update-group">
                  <div class="batch-update-group-title">{{ group.label }}</div>
                  <div class="batch-update-options">
                    <button
                      v-for="option in group.options"
                      :key="option.value"
                      type="button"
                      class="batch-update-option"
                      :disabled="batchUpdating"
                      @click="handleBatchUpdate({ [group.field]: option.value })"
                    >
                      <strong>{{ option.label }}</strong><span v-if="option.hint">{{ option.hint }}</span>
                    </button>
                  </div>
                </section>
              </div>
            </el-popover>
          </div>
        </div>
      </transition>

      <!-- 表格 -->
      <el-table
        :data="testCases"
        style="width: 100%"
        @selection-change="handleSelectionChange"
        @sort-change="handleSortChange"
        v-loading="loading"
        border
        scrollbar-always-on
        stripe
      >
        <el-table-column v-if="canEdit" type="selection" width="55" align="center" />
        <el-table-column v-if="columnSettings.id" prop="id" label="ID" width="80" align="center" sortable="custom" />
        <el-table-column v-if="columnSettings.module" prop="module" label="模块名称" width="120" show-overflow-tooltip sortable="custom" />
        <el-table-column v-if="columnSettings.test_item" prop="test_item" label="测试项" width="150" show-overflow-tooltip sortable="custom" />
        <el-table-column v-if="columnSettings.title" prop="title" label="用例标题" min-width="200" show-overflow-tooltip sortable="custom" />
        <el-table-column v-if="columnSettings.preconditions" prop="preconditions" label="前置条件" min-width="150">
          <template #default="{ row }">
            <div class="preconditions-cell" :title="row.preconditions">{{ row.preconditions }}</div>
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.steps" prop="steps" label="测试步骤" min-width="200">
          <template #default="{ row }">
            <div class="steps-cell" :title="row.steps">{{ row.steps }}</div>
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.test_data" prop="test_data" label="测试数据" min-width="150" show-overflow-tooltip sortable="custom" />
        <el-table-column v-if="columnSettings.test_device" prop="test_device_name" label="测试设备" min-width="150">
          <template #default="{ row }">
            <div class="devices-cell" :title="formatTestDevices(row)">{{ formatTestDevices(row) }}</div>
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.expected" prop="expected" label="预期结果" min-width="200" sortable="custom">
          <template #default="{ row }">
            <div class="expected-cell" :title="formatTestCaseText(row.expected)">{{ formatTestCaseText(row.expected) }}</div>
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.priority" prop="priority" label="优先级" width="100" align="center" sortable="custom">
          <template #default="scope">
            <el-tag :type="getPriorityType(scope.row.priority)">{{ getPriorityLabel(scope.row.priority) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.type" prop="type" label="测试类型" width="110" align="center" sortable="custom">
           <template #default="scope">
            {{ scope.row.type_name || scope.row.type }}
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.execution_method" prop="execution_method" label="执行方式" width="100" align="center" sortable="custom">
          <template #default="{ row }">
            {{ row.execution_method === 'automated' ? '自动化' : '人工' }}
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.version_name" prop="version_name" label="版本" width="100" show-overflow-tooltip sortable="custom">
          <template #default="{ row }">
            <el-tag v-if="row.version_name" type="info" size="small">{{ row.version_name }}</el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.assigned_to_name" prop="assigned_to_name" label="执行人" width="100" show-overflow-tooltip sortable="custom">
          <template #default="{ row }">
            <el-tag v-if="row.assigned_to_name" type="warning" size="small">{{ row.assigned_to_name }}</el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.status" prop="status" label="状态" width="130" align="center" sortable="custom">
           <template #default="{ row }">
             <el-select 
               v-if="(canEdit || row.assigned_to === currentUserId) && editingStatusRowId === row.id"
               v-model="row.status" 
               size="small" 
               @change="handleStatusChange(row)"
               @visible-change="(visible) => handleStatusVisibleChange(visible, row)"
               :class="`status-select status-${row.status}`"
               ref="statusSelectRef"
               automatic-dropdown
             >
                <el-option label="PASS-通过" value="pass" />
                <el-option label="FAIL-失败" value="fail" />
                <el-option label="N/A-待确定" value="na" />
                <el-option label="PEND-待执行" value="pending" />
             </el-select>
            <div v-else @click="enableStatusEdit(row)" style="cursor: pointer">
              <el-tag :type="getStatusType(row.status)">{{ getStatusLabel(row.status) }}</el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column v-if="columnSettings.operation" label="操作" width="150" align="center" fixed="right">
          <template #default="{ row }">
            <button type="button" class="case-row-action" title="查看" aria-label="查看" @click="openViewDialog(row.id)">
              <View aria-hidden="true" />
            </button>
            <button v-if="canEdit || row.assigned_to === currentUserId" type="button" class="case-row-action" title="编辑" aria-label="编辑" @click="openEditDialog(row.id)">
              <Edit aria-hidden="true" />
            </button>
            <button v-if="canDelete" type="button" class="case-row-action case-row-action-danger" title="删除" aria-label="删除" @click="handleDelete(row)">
              <Delete aria-hidden="true" />
            </button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-container">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.pageSize"
          :page-sizes="pageSizes"
          layout="total, sizes, prev, pager, next, jumper"
          :total="pagination.total"
          @size-change="handleSizeChange"
          @current-change="fetchTestCases"
        />
      </div>
      <!-- 历史版本导入弹窗 -->
      <el-dialog
        v-model="importHistoryVisible"
        title="从历史版本导入"
        width="680px"
        :close-on-click-modal="false"
      >
        <el-form :model="importHistoryForm" label-width="100px">
          <el-form-item label="来源项目" required>
            <el-select
              v-model="importHistoryForm.sourceProject"
              placeholder="请选择来源项目"
              filterable
              style="width: 100%"
              @change="handleSourceProjectChange"
            >
              <el-option
                v-for="project in availableProjects"
                :key="project.id"
                :label="project.name"
                :value="String(project.id)"
              />
            </el-select>
          </el-form-item>

          <el-form-item label="导入类型" required>
            <el-radio-group v-model="importHistoryForm.sourceLibrary" @change="handleSourceLibraryChange">
              <el-radio value="case_library">基线库</el-radio>
              <el-radio value="dev_library">执行库</el-radio>
            </el-radio-group>
          </el-form-item>

          <el-form-item label="版本来源" required>
            <el-select
              v-model="importHistoryForm.sourceVersion"
              placeholder="请选择来源版本"
              filterable
              :loading="historyVersionsLoading"
              :disabled="!importHistoryForm.sourceProject"
              no-data-text="该项目暂无匹配版本"
              style="width: 100%"
              @change="handleSourceVersionChange"
            >
              <el-option
                v-for="version in historyVersions"
                :key="version.id"
                :label="version.name"
                :value="version.id"
              >
                <span>{{ version.name }}</span>
                <span class="import-version-option-meta">{{ version.release_date || '未发布' }}</span>
              </el-option>
            </el-select>
          </el-form-item>

          <div v-if="selectedHistoryVersion" class="import-source-summary">
            来源：{{ selectedHistoryVersion.project_name }} / {{ selectedHistoryVersion.name }}
          </div>
          
          <template v-if="importHistoryForm.sourceVersion">
            <el-form-item label="导入方式" required>
              <el-radio-group v-model="importHistoryForm.importMode" @change="handleImportModeChange">
                <el-radio value="all">导入所有</el-radio>
                <el-radio value="filtered">按条件导入</el-radio>
              </el-radio-group>
            </el-form-item>

            <template v-if="importHistoryForm.importMode === 'filtered'">
              <el-form-item label="筛选条件" required>
                <el-checkbox-group v-model="importHistoryForm.selectedImportTypes">
                  <el-checkbox value="priority">按优先级导入</el-checkbox>
                  <el-checkbox value="case_type">按用例类型导入</el-checkbox>
                  <el-checkbox value="module">按模块导入</el-checkbox>
                </el-checkbox-group>
              </el-form-item>

            <el-form-item v-if="importHistoryForm.selectedImportTypes.includes('priority')" label="选择优先级" required>
              <el-checkbox-group v-model="importHistoryForm.priorities">
                <el-checkbox value="P0">P0</el-checkbox>
                <el-checkbox value="P1">P1</el-checkbox>
                <el-checkbox value="P2">P2</el-checkbox>
                <el-checkbox value="P3">P3</el-checkbox>
              </el-checkbox-group>
            </el-form-item>

            <el-form-item v-if="importHistoryForm.selectedImportTypes.includes('case_type')" label="用例类型" required>
              <el-checkbox-group v-model="importHistoryForm.caseTypes">
                <el-checkbox v-for="type in sourceTypeOptions" :key="type.value" :value="type.value">
                  {{ type.label }}
                </el-checkbox>
              </el-checkbox-group>
            </el-form-item>

            <el-form-item
              v-if="importHistoryForm.selectedImportTypes.includes('module')"
              label="选择模块" 
              required
            >
              <el-select 
                v-model="importHistoryForm.selectedModules" 
                multiple 
                collapse-tags 
                placeholder="请选择模块" 
                style="width: 100%"
              >
                <el-option 
                  v-for="mod in sourceVersionModules" 
                  :key="mod.name"
                  :label="getModuleLabel(mod)"
                  :value="mod.name"
                />
              </el-select>
            </el-form-item>
            </template>
          </template>

          <div class="dialog-tip" style="color: #909399; font-size: 12px; margin-left: 100px;">
            注：按条件导入时，符合任一已选条件的用例将被导入；重复用例会自动跳过，状态重置为 PEND。
          </div>
        </el-form>
        <template #footer>
          <span class="dialog-footer">
            <el-button @click="importHistoryVisible = false">取消</el-button>
            <el-button type="primary" @click="handleImportHistory" :loading="importLoading">
              确定导入
            </el-button>
          </span>
        </template>
      </el-dialog>

      <TestCaseImportResult
        v-if="importResult"
        :result="importResult"
        @closed="importResult = null"
      />

      <!-- 测试用例表单弹窗 -->
      <TestCaseForm
        v-model:visible="formDialogVisible"
        :mode="formDialogMode"
        :test-case-id="formTestCaseId"
        :default-project="selectedProjectId"
        :default-version="filters.version"
        :version-name="currentVersionName"
        :navigation="caseNavigation"
        @saved="handleFormSaved"
        @close="handleFormClose"
        @update:mode="handleModeUpdate"
        @navigate="navigateDetail"
      />
    </el-card>
  </div>
</template>

<script setup>
import { formatTestCaseText, formatTestDevices } from '@/composables/formatTestCaseText'
import { ref, reactive, onMounted, watch, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Search, Refresh, Delete, InfoFilled, ArrowDown, Upload, Download, User, View, Edit, Setting, VideoPlay } from '@element-plus/icons-vue'
import { getTestCases, deleteTestCase, batchDeleteTestCases, batchUpdateTestCases, importTestCases, exportTestCases, copyTestCasesFromVersion, updateTestCase, getModules, getVersionModules } from '@/api/testcases'
import { getProjects, getVersions } from '@/api/projects'
import TestCaseForm from './TestCaseForm.vue'
import TestCaseImportResult from './TestCaseImportResult.vue'
import { getAdjacentCase, getCasePosition } from './testCaseListNavigation'
import { getPageSizePreference, setPageSizePreference } from '@/composables/pageSizePreferences'
import { getProjectVersions } from '@/composables/projectVersionFilters'
import { buildHistoryVersionParams } from '@/composables/historyImportOptions'
import { caseTypeOptions } from '@/composables/testCaseTypes'
import { confirmBatchDelete } from '@/composables/confirmBatchDelete'
import { getCaseTypes } from '@/api/caseTypes'
import { getTestDevices } from '@/api/testDevices'

const route = useRoute()
const router = useRouter()
const currentVersionName = computed(() => route.query.versionName || '')
const isExecutionLibrary = computed(() => route.query.library === 'dev_library')
const loading = ref(false)
const testCases = ref([])
const modules = ref([])
const availableProjects = ref([])
const projectCaseTypes = ref([])
const sourceCaseTypes = ref([])

// 弹窗相关状态
const formDialogVisible = ref(false)
const formDialogMode = ref('create')
const formTestCaseId = ref(null)
const navigationScope = ref(null)
const navigationLoading = ref(false)
const lastListParams = ref(null)
let navigationRequestId = 0

// Column settings
const defaultColumns = {
  id: true,
  module: true,
  test_item: true,
  title: true,
  preconditions: true,
  steps: true,
  test_data: true,
  test_device: true,
  expected: true,
  priority: true,
  type: true,
  execution_method: true,
  version_name: true,
  assigned_to_name: true,
  status: true,
  operation: true
}

const columnSettings = ref({ ...defaultColumns })

// Load settings from localStorage
const loadColumnSettings = () => {
  const saved = localStorage.getItem('testCaseListColumns')
  if (saved) {
    try {
      const parsed = JSON.parse(saved)
      // Merge with default to ensure new columns are handled if added later
      columnSettings.value = { ...defaultColumns, ...parsed }
    } catch (e) {
      console.error('Failed to load column settings', e)
    }
  }
}

watch(columnSettings, (newVal) => {
  localStorage.setItem('testCaseListColumns', JSON.stringify(newVal))
}, { deep: true })

onMounted(() => {
  loadColumnSettings()
  fetchSelectableProjects()
})

// Check user role for permissions
const userRole = localStorage.getItem('user_role') || ''
const currentUserId = parseInt(localStorage.getItem('user_id') || '0')
const canEdit = computed(() => ['admin', 'manager', 'tester'].includes(userRole))
const canDelete = computed(() => ['admin', 'manager', 'tester'].includes(userRole))
// Update: Only Admin and Manager can assign
const canAssign = computed(() => ['admin', 'manager'].includes(userRole))
const canImportHistory = computed(() => ['admin', 'manager'].includes(userRole))
const canImport = computed(() => ['admin', 'manager'].includes(userRole))

// Props definition to receive projectId from router
const props = defineProps({
  projectId: {
    type: String,
    default: ''
  }
})

const pageSizes = [10, 20, 50, 100]
const pageSizeStorageKey = 'testcases'
const pagination = reactive({
  page: 1,
  pageSize: getPageSizePreference(localStorage, pageSizeStorageKey, pageSizes, 50),
  total: 0
})

const caseNavigation = computed(() => {
  if (formDialogMode.value !== 'view' || !navigationScope.value) return null
  const position = getCasePosition(navigationScope.value, formTestCaseId.value)
  if (position === null) return null
  return {
    position,
    total: navigationScope.value.total,
    hasPrevious: position > 1,
    hasNext: position < navigationScope.value.total,
    loading: navigationLoading.value,
  }
})

const filters = reactive({
  title: '',
  module: '',
  priority: '',
  type: '',
  execution_method: '',
  status: '',
  project: '',
  library: '',
  version: '',
  myTasks: false,
  ordering: ''
})

const filtersExpanded = ref(false)
const activeFilterCount = computed(() => [
  filters.title,
  filters.module,
  filters.priority,
  filters.type,
  filters.execution_method,
  filters.status,
  !props.projectId && filters.project,
  !props.projectId && filters.library,
  !route.query.version && filters.version
].filter(Boolean).length)

const selectedProjectId = computed(() => props.projectId || filters.project)
const editableTypeOptions = computed(() => caseTypeOptions(projectCaseTypes.value))
const batchUpdateGroups = computed(() => {
  const groups = [
    {
      field: 'priority', label: '优先级', options: [
        { value: 'P0', label: 'P0', hint: '紧急' },
        { value: 'P1', label: 'P1', hint: '高' },
        { value: 'P2', label: 'P2', hint: '中' },
        { value: 'P3', label: 'P3', hint: '低' },
      ],
    },
    {
      field: 'execution_method', label: '执行方式', options: [
        { value: 'manual', label: '人工' },
        { value: 'automated', label: '自动化' },
      ],
    },
    {
      field: 'status', label: '执行状态', options: [
        { value: 'pass', label: 'PASS', hint: '通过' },
        { value: 'fail', label: 'FAIL', hint: '失败' },
        { value: 'na', label: 'N/A', hint: '待确定' },
        { value: 'pending', label: 'PEND', hint: '待执行' },
      ],
    },
  ]
  if (editableTypeOptions.value.length) {
    groups.splice(1, 0, {
      field: 'type', label: '测试类型',
      options: editableTypeOptions.value.map(type => ({ value: type.value, label: type.label })),
    })
  }
  return groups
})
const filterTypeOptions = computed(() => caseTypeOptions(projectCaseTypes.value))
const sourceTypeOptions = computed(() => sourceCaseTypes.value.map(type => ({
  label: type.is_enabled ? type.name : `${type.name}（已停用）`, value: type.code
})))
const selectedIds = ref([])

function openAutomation() {
  const cases = testCases.value.filter(item => selectedIds.value.includes(item.id) && item.execution_method === 'automated')
  if (cases.length > 30) {
    ElMessage.warning('单次最多选择 30 条自动化用例')
    return
  }
  router.push({ name: 'AutomationTaskList', query: {
    create: '1', project: selectedProjectId.value, version: filters.version, cases: cases.map(item => item.id),
  } })
}
const batchUpdateVisible = ref(false)
const batchUpdating = ref(false)
const batchDeleting = ref(false)
const batchDevices = ref([])
const checkedDevices = ref([])
const deviceLoading = ref(false)
const deviceError = ref(false)
const selectedCases = computed(() => {
  const ids = new Set(selectedIds.value)
  return testCases.value.filter(row => ids.has(row.id))
})
const batchProject = computed(() => {
  const projects = new Set(selectedCases.value.map(row => row.project))
  return projects.size === 1 ? selectedCases.value[0].project : null
})
const hasDevices = computed(() => selectedCases.value.some(row => row.test_devices?.length || row.test_device))

watch([batchUpdateVisible, batchProject, selectedIds], async ([visible, project], _, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  checkedDevices.value = []
  batchDevices.value = []
  deviceLoading.value = false
  deviceError.value = false
  if (!visible || !project) return
  deviceLoading.value = true
  try {
    const devices = await getTestDevices(project)
    if (!stale) batchDevices.value = devices.filter(device => device.is_enabled)
  } catch {
    if (!stale) deviceError.value = true
  } finally {
    if (!stale) deviceLoading.value = false
  }
})

watch(selectedProjectId, async (projectId) => {
  projectCaseTypes.value = []
  filters.type = ''
  selectedIds.value = []
  if (!projectId) return
  try {
    const response = await getCaseTypes(projectId)
    if (String(projectId) === String(selectedProjectId.value)) projectCaseTypes.value = response.results || response
  } catch (error) {
    ElMessage.error('加载用例类型失败')
  }
}, { immediate: true })
const availableVersions = computed(() => (
  getProjectVersions(availableProjects.value, selectedProjectId.value, filters.library)
))

const editingStatusRowId = ref(null)

const enableStatusEdit = (row) => {
  if (canEdit.value || row.assigned_to === currentUserId) {
    editingStatusRowId.value = row.id
  }
}

const handleStatusVisibleChange = (visible, row) => {
  if (!visible) {
    editingStatusRowId.value = null
  }
}

const goToAssignment = () => {
  router.push({
    name: 'TestCaseExecutionCenter',
    params: { projectId: selectedProjectId.value },
    query: { 
      version: filters.version,
      library: 'dev_library',
      versionName: currentVersionName.value
    }
  })
}

const fileInput = ref(null)

const fetchSelectableProjects = async () => {
  try {
    const res = await getProjects({ page_size: 100 })
    availableProjects.value = res.results || res || []
  } catch (error) {
    console.error('Failed to fetch projects for testcase filters', error)
  }
}

const handleProjectChange = () => {
  filters.type = ''
  filters.library = ''
  filters.version = ''
  filters.module = ''
  modules.value = []
  handleSearch()
}

const handleLibraryChange = () => {
  filters.version = ''
  filters.module = ''
  modules.value = []
  handleSearch()
}

const handleVersionChange = () => {
  filters.module = ''
  fetchModules()
  handleSearch()
}

// History import state
const importHistoryVisible = ref(false)
const importLoading = ref(false)
const historyVersions = ref([])
const historyVersionsLoading = ref(false)
const sourceVersionModules = ref([])
let sourceTypeRequestId = 0
let historyVersionRequestId = 0
let sourceModulesRequestId = 0
const importHistoryForm = reactive({
  sourceProject: '',
  sourceLibrary: 'case_library',
  sourceVersion: '',
  importMode: 'all',
  selectedImportTypes: [],
  selectedModules: [],
  priorities: [],
  caseTypes: []
})
const selectedHistoryVersion = computed(() => (
  historyVersions.value.find(version => String(version.id) === String(importHistoryForm.sourceVersion))
))

const handleImportCommand = (command) => {
  if (command === 'excel') {
    fileInput.value.click()
  } else if (command === 'history') {
    openHistoryImport()
  }
}

const resetSourceVersion = () => {
  historyVersionRequestId += 1
  sourceModulesRequestId += 1
  importHistoryForm.sourceVersion = ''
  importHistoryForm.selectedModules = []
  sourceVersionModules.value = []
  historyVersions.value = []
  historyVersionsLoading.value = false
}

const fetchHistoryVersions = async () => {
  const requestId = ++historyVersionRequestId
  if (!importHistoryForm.sourceProject) {
    historyVersions.value = []
    historyVersionsLoading.value = false
    return
  }

  historyVersionsLoading.value = true
  try {
    const res = await getVersions(buildHistoryVersionParams(
      importHistoryForm.sourceProject,
      importHistoryForm.sourceLibrary
    ))
    const currentVersionId = String(filters.version || '')
    if (requestId === historyVersionRequestId) {
      historyVersions.value = (res.results || res || []).filter(
        version => String(version.id) !== currentVersionId
      )
    }
  } catch (error) {
    if (requestId === historyVersionRequestId) {
      console.error(error)
      ElMessage.error('获取版本列表失败')
    }
  } finally {
    if (requestId === historyVersionRequestId) historyVersionsLoading.value = false
  }
}

const handleSourceLibraryChange = async () => {
  resetSourceVersion()
  handleImportModeChange('all')
  await fetchHistoryVersions()
}

const handleSourceProjectChange = async () => {
  const requestId = ++sourceTypeRequestId
  const projectId = importHistoryForm.sourceProject
  resetSourceVersion()
  handleImportModeChange('all')
  sourceCaseTypes.value = []
  if (projectId) {
    try {
      const response = await getCaseTypes(projectId)
      if (requestId !== sourceTypeRequestId) return
      sourceCaseTypes.value = response.results || response
    } catch (error) {
      if (requestId !== sourceTypeRequestId) return
      ElMessage.error('加载来源项目用例类型失败')
    }
  }
  await fetchHistoryVersions()
}

const handleSourceVersionChange = async (val) => {
  const requestId = ++sourceModulesRequestId
  importHistoryForm.selectedModules = []
  if (!val) {
    sourceVersionModules.value = []
    return
  }
  try {
    const res = await getVersionModules({ 
      version_id: val,
      target_version_id: filters.version 
    })
    if (requestId === sourceModulesRequestId) sourceVersionModules.value = res
  } catch (error) {
    if (requestId === sourceModulesRequestId) {
      console.error(error)
      ElMessage.error('获取模块列表失败')
    }
  }
}

const handleImportModeChange = (mode) => {
  if (mode === 'all') {
    importHistoryForm.selectedImportTypes = []
    importHistoryForm.selectedModules = []
    importHistoryForm.priorities = []
    importHistoryForm.caseTypes = []
  }
}

const openHistoryImport = async () => {
  if (!selectedProjectId.value || !filters.version) {
    ElMessage.warning('请先选择当前项目和目标版本')
    return
  }
  
  importHistoryForm.sourceLibrary = 'case_library'
  importHistoryForm.sourceProject = ''
  importHistoryForm.importMode = 'all'
  importHistoryForm.selectedImportTypes = []
  importHistoryForm.priorities = []
  importHistoryForm.caseTypes = []
  sourceTypeRequestId += 1
  historyVersionRequestId += 1
  sourceCaseTypes.value = []
  resetSourceVersion()
  
  importHistoryVisible.value = true
  await fetchHistoryVersions()
}

const handleImportHistory = async () => {
  if (!importHistoryForm.sourceVersion) {
    ElMessage.warning('请选择来源版本')
    return
  }
  
  if (!filters.version) {
    ElMessage.warning('当前未选择目标版本，无法导入')
    return
  }

  const selectedImportTypes = importHistoryForm.selectedImportTypes
  if (importHistoryForm.importMode === 'filtered' && selectedImportTypes.length === 0) {
    ElMessage.warning('请至少选择一种筛选条件')
    return
  }

  if (selectedImportTypes.includes('priority') && importHistoryForm.priorities.length === 0) {
    ElMessage.warning('请至少选择一个优先级')
    return
  }

  if (selectedImportTypes.includes('case_type') && importHistoryForm.caseTypes.length === 0) {
    ElMessage.warning('请至少选择一种用例类型')
    return
  }

  if (selectedImportTypes.includes('module') && importHistoryForm.selectedModules.length === 0) {
    ElMessage.warning('请选择要导入的模块')
    return
  }

  importLoading.value = true
  try {
    const res = await copyTestCasesFromVersion({
      source_version: importHistoryForm.sourceVersion,
      target_version: filters.version,
      source_library: importHistoryForm.sourceLibrary,
      import_types: importHistoryForm.importMode === 'all' ? ['all'] : selectedImportTypes,
      modules: selectedImportTypes.includes('module') ? importHistoryForm.selectedModules : [],
      priorities: selectedImportTypes.includes('priority') ? importHistoryForm.priorities : [],
      case_types: selectedImportTypes.includes('case_type') ? importHistoryForm.caseTypes : []
    })
    ElMessage.success(res.message || '导入成功')
    importHistoryVisible.value = false
    fetchTestCases()
  } catch (error) {
    console.error(error)
    ElMessage.error(error.response?.data?.error || '导入失败')
  } finally {
    importLoading.value = false
  }
}

const getModuleLabel = (mod) => {
  let label = mod.name || 'Uncategorized'
  if (mod.target_priorities && mod.target_priorities.length > 0) {
    label += ` (已导入: ${mod.target_priorities.join(', ')})`
  }
  return label
}

const handleSortChange = ({ prop, order }) => {
  if (!order) {
    filters.ordering = ''
  } else {
    // Map frontend props to backend ordering fields if necessary
    let field = prop
    if (prop === 'version_name') field = 'version__name'
    if (prop === 'assigned_to_name') field = 'assigned_to__username'
    
    filters.ordering = order === 'ascending' ? field : `-${field}`
  }
  fetchTestCases()
}

const handleSizeChange = (val) => {
  pagination.pageSize = val
  pagination.page = 1
  setPageSizePreference(localStorage, pageSizeStorageKey, val)
  fetchTestCases()
}

const handleSearch = () => {
  pagination.page = 1
  fetchTestCases()
}

const fetchTestCases = async () => {
  loading.value = true
  try {
    const params = {
      page: pagination.page,
      page_size: pagination.pageSize,
      title: filters.title || undefined,
      module: filters.module || undefined,
      priority: filters.priority || undefined,
      type: filters.type || undefined,
      execution_method: filters.execution_method || undefined,
      status: filters.status || undefined,
      project: filters.project || undefined,
      version: filters.version || undefined,
      assigned_to: filters.myTasks ? localStorage.getItem('user_id') : undefined,
      ordering: filters.ordering || undefined
    }
    const res = await getTestCases(params)
    testCases.value = res.results
    pagination.total = res.count
    lastListParams.value = { ...params }
  } catch (error) {
    // If page is out of range (e.g. 404), reset to page 1
    if (error.response && error.response.status === 404 && pagination.page > 1) {
      pagination.page = 1
      await fetchTestCases()
      return
    }
    console.error(error)
    ElMessage.error('获取用例列表失败')
  } finally {
    loading.value = false
  }
}

const fetchModules = async () => {
  if (!filters.project) return
  
  try {
    const res = await getModules({
      project: filters.project,
      version: filters.version
    })
    modules.value = res
  } catch (error) {
    console.error('Failed to fetch modules', error)
  }
}

const handleModuleDropdownVisible = (visible) => {
  if (visible) {
    fetchModules()
  }
}

// 合并监听 projectId, version 和 module 变化，避免竞态条件
watch(
  [() => props.projectId, () => route.query.version, () => route.query.module, () => route.query.caseId],
  ([newProjectId, newVersion, newModule, rawCaseId]) => {
    if (String(filters.project) !== String(newProjectId || '')) filters.type = ''
    filters.project = newProjectId || ''
    filters.version = newVersion || ''
    filters.module = newModule || ''
    
  // Ensure filters are updated even if immediate is false or if the watcher doesn't trigger initially
  if (props.projectId) filters.project = props.projectId
  if (route.query.version) filters.version = route.query.version
  if (route.query.module) filters.module = route.query.module
  
  // Reset pagination when context changes
  pagination.page = 1
  
  fetchTestCases()
  fetchModules()

  const caseId = Array.isArray(rawCaseId) ? rawCaseId[0] : rawCaseId
  if (caseId) {
    navigationScope.value = null
    formDialogMode.value = 'view'
    formTestCaseId.value = caseId
    formDialogVisible.value = true
  }
}, { immediate: true })

const resetFilters = () => {
  filters.title = ''
  filters.module = ''
  filters.priority = ''
  filters.type = ''
  filters.execution_method = ''
  filters.status = ''
  filters.myTasks = false
  
  pagination.page = 1
  
  // Keep project filter if it's set by route
  if (!props.projectId) {
    filters.project = ''
    filters.library = ''
  }
  // Keep version filter if it's set by route
  if (route.query.version) {
    filters.version = route.query.version
  } else {
    filters.version = ''
  }
  fetchTestCases()
}

const handleStatusChange = async (row) => {
  try {
    await updateTestCase(row.id, { status: row.status })
    ElMessage.success('状态更新成功')
    editingStatusRowId.value = null // Exit edit mode
  } catch (error) {
    console.error(error)
    if (error.response && error.response.status === 403) {
      const detail = error.response.data && error.response.data.detail
      ElMessage.error(detail || '无权变更他人需要执行的测试用例')
    } else {
      ElMessage.error('状态更新失败')
    }
    // Revert change locally if failed? 
    // Ideally we should reload data, but for UX let's keep it simple.
    // If we want strict consistency, we fetchTestCases()
    fetchTestCases()
  }
}

const handleSelectionChange = (selection) => {
  selectedIds.value = selection.map(item => item.id)
}

const handleDelete = (row) => {
  ElMessageBox.confirm(
    '确定要删除该测试用例吗？此操作不可恢复。',
    '警告',
    {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    }
  ).then(async () => {
    try {
      await deleteTestCase(row.id)
      ElMessage.success('删除成功')
      fetchTestCases()
    } catch (error) {
      ElMessage.error('删除失败')
    }
  })
}

const handleBatchDelete = async () => {
  if (batchDeleting.value || batchUpdating.value || !selectedIds.value.length) return
  const ids = [...selectedIds.value]
  batchDeleting.value = true
  try {
    const { deleted } = await confirmBatchDelete({
      label: '测试用例',
      count: ids.length,
      message: `确定要删除选中的 ${ids.length} 个测试用例吗？`,
      remove: () => batchDeleteTestCases(ids),
    })
    ElMessage.success(`已删除 ${deleted} 条测试用例`)
    selectedIds.value = []
    await fetchTestCases()
  } catch (error) {
    if (error === 'cancel' || error === 'close') return
    ElMessage.error(error.response?.data?.error || '批量删除失败')
  } finally {
    batchDeleting.value = false
  }
}

const clearBatchDevices = async () => {
  const ids = [...selectedIds.value]
  batchUpdateVisible.value = false
  await ElMessageBox.confirm(`确定清空选中 ${ids.length} 条用例关联的全部测试设备吗？`, '清空测试设备', {
    type: 'warning', confirmButtonText: '清空设备', cancelButtonText: '取消',
  }).then(() => handleBatchUpdate({ test_devices: [] }, ids)).catch(() => {})
}

const handleBatchUpdate = async (data, ids = selectedIds.value) => {
  if (batchDeleting.value || batchUpdating.value || !ids.length) return
  batchUpdateVisible.value = false
  batchUpdating.value = true
  try {
    const { updated } = await batchUpdateTestCases(ids, data)
    if (updated < ids.length) ElMessage.warning(`已更新 ${updated} 条，其余用例无权限或已不可用`)
    else ElMessage.success('批量更新成功')
    await fetchTestCases()
  } catch (error) {
    ElMessage.error(error.response?.data?.error || '批量更新失败')
  } finally {
    batchUpdating.value = false
  }
}

const triggerImport = () => {
    fileInput.value.click()
}

const importResult = ref(null)

const handleImportFile = async (event) => {
    const file = event.target.files[0]
    if (!file) return
    
    // Clear input so same file can be selected again
    event.target.value = ''

    const projectId = selectedProjectId.value
    if (!projectId) {
      ElMessage.error('请先选择项目')
      return
    }

    const formData = new FormData()
    formData.append('file', file)
    formData.append('project_id', projectId)
    if (filters.version) {
        formData.append('version_id', filters.version)
    } else if (route.query.version) {
        formData.append('version_id', route.query.version)
    }

    loading.value = true
    try {
        const res = await importTestCases(formData)
        if (res.errors?.length) {
            importResult.value = { fileName: file.name, imported: res.imported, errors: res.errors }
        } else {
            ElMessage.success(`导入成功: ${res.imported} 条用例`)
        }
        fetchTestCases()
    } catch (error) {
        console.error(error)
        const data = error.response?.data
        importResult.value = {
          fileName: file.name,
          imported: data?.imported ?? 0,
          errors: Array.isArray(data?.errors) ? data.errors : [],
          message: data?.error || data?.detail || '未收到导入结果，请检查用例列表。',
        }
    } finally {
        loading.value = false
    }
}

const handleExport = async (format) => {
    const params = {
      export_format: format
    }
    
    if (selectedIds.value && selectedIds.value.length > 0) {
        params.ids = selectedIds.value.join(',')
    } else {
        params.title = filters.title || undefined
        params.module = filters.module || undefined
        params.priority = filters.priority || undefined
        params.type = filters.type || undefined
        params.execution_method = filters.execution_method || undefined
        params.status = filters.status || undefined
        params.project = filters.project || undefined
        params.version = filters.version || undefined
        
        if (props.projectId) params.project = props.projectId
        if (route.query.version && !params.version) params.version = route.query.version
    }
    
    try {
        const res = await exportTestCases(params)
        const url = window.URL.createObjectURL(new Blob([res]))
        const link = document.createElement('a')
        link.href = url
        const ext = format === 'csv' ? 'csv' : 'xlsx'
        link.setAttribute('download', `testcases.${ext}`)
        document.body.appendChild(link)
        link.click()
        document.body.removeChild(link)
        window.URL.revokeObjectURL(url)
    } catch (error) {
        console.error(error)
        ElMessage.error('导出失败')
    }
}

const getPriorityType = (priority) => {
  const map = { P0: 'danger', P1: 'warning', P2: 'primary', P3: 'info' }
  return map[priority] || 'info'
}

const getPriorityLabel = (priority) => {
  const map = { P0: 'P0 紧急', P1: 'P1 高', P2: 'P2 中', P3: 'P3 低' }
  return map[priority] || priority
}

const getStatusType = (status) => {
   const map = { 
     pass: 'success', 
     na: 'info', 
     fail: 'danger',
     pending: 'warning',
     // Legacy support
     active: 'success',
     draft: 'info',
     reviewed: 'warning',
     archived: 'info'
   }
  return map[status] || 'info'
}

const getStatusLabel = (status) => {
   const map = { 
     pass: 'PASS-通过', 
     na: 'N/A-待确定', 
     fail: 'FAIL-失败',
     pending: 'PEND-待执行',
     // Legacy support
     active: '激活',
     draft: '草稿',
     reviewed: '已评审',
     archived: '归档'
   }
  return map[status] || status
}

// 弹窗相关方法
const openCreateDialog = () => {
  navigationScope.value = null
  formDialogMode.value = 'create'
  formTestCaseId.value = null
  formDialogVisible.value = true
}

const openViewDialog = (id) => {
  navigationScope.value = lastListParams.value && testCases.value.some(row => String(row.id) === String(id))
    ? {
        params: { ...lastListParams.value },
        page: pagination.page,
        pageSize: pagination.pageSize,
        total: pagination.total,
        rows: [...testCases.value],
      }
    : null
  formDialogMode.value = 'view'
  formTestCaseId.value = id
  formDialogVisible.value = true
}

const openEditDialog = (id) => {
  navigationScope.value = null
  formDialogMode.value = 'edit'
  formTestCaseId.value = id
  formDialogVisible.value = true
}

const handleFormSaved = () => {
  fetchTestCases()
}

const handleFormClose = () => {
  navigationRequestId += 1
  navigationScope.value = null
  navigationLoading.value = false
  formDialogVisible.value = false
  const { caseId, ...query } = route.query
  if (caseId) {
    router.replace({ query })
  }
}

const handleModeUpdate = (newMode) => {
  formDialogMode.value = newMode
}

const navigateDetail = async (direction) => {
  const scope = navigationScope.value
  if (!scope || navigationLoading.value || formDialogMode.value !== 'view') return
  const requestId = ++navigationRequestId
  navigationLoading.value = true
  try {
    const result = await getAdjacentCase(scope, formTestCaseId.value, direction, getTestCases)
    if (requestId !== navigationRequestId || !formDialogVisible.value || formDialogMode.value !== 'view') return
    if (!result) {
      ElMessage.warning('当前列表已变化，请刷新后重新打开用例')
      return
    }
    navigationScope.value = result.scope
    formTestCaseId.value = result.caseId
  } catch (error) {
    if (requestId === navigationRequestId) ElMessage.error('切换用例失败，请重试')
  } finally {
    if (requestId === navigationRequestId) navigationLoading.value = false
  }
}
</script>

<style scoped>
.test-case-list {
  padding-bottom: 20px;
}
.card-header,
.filter-toolbar-left,
.filter-toolbar-actions,
.list-toolbar-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.card-header {
  column-gap: 16px;
}
.list-toolbar-actions {
  position: relative;
  padding-inline-start: 16px;
}
.list-toolbar-actions::before {
  position: absolute;
  inset-inline-start: 0;
  top: 50%;
  width: 1px;
  height: 24px;
  transform: translateY(-50%);
  background: var(--el-border-color);
  content: '';
}
.list-toolbar-title {
  flex: 1 1 180px;
  min-width: 0;
}
.list-toolbar-title h3 {
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.filter-toolbar-left :deep(.el-checkbox),
.filter-toolbar-actions :deep(.el-button),
.list-toolbar-actions :deep(.el-button) {
  margin: 0;
}
@media (min-width: 1280px) {
  .card-header,
  .filter-toolbar-left,
  .filter-toolbar-actions,
  .list-toolbar-actions {
    flex-wrap: nowrap;
  }
  .filter-toolbar-left,
  .filter-toolbar-actions,
  .list-toolbar-actions {
    flex-shrink: 0;
  }
}
.filters-expanded {
  margin-bottom: 16px;
}
.filter-toggle-icon {
  margin-left: 4px;
  transition: transform .2s;
}
.filter-toggle-icon.expanded {
  transform: rotate(180deg);
}
.advanced-filters {
  width: 100%;
  padding-top: 12px;
}
.advanced-filters :deep(.el-form-item) {
  margin-bottom: 14px;
}
.advanced-filters :deep(.el-form-item__content) {
  min-width: 0;
}
.advanced-filters :deep(.el-select),
.advanced-filters :deep(.el-input) {
  width: 100%;
}
.batch-ops {
  margin-bottom: 15px;
  padding: 10px;
  background-color: #f0f9eb;
  border: 1px solid #e1f3d8;
  border-radius: 4px;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.batch-left {
  display: flex;
  align-items: center;
  color: #67c23a;
}
.info-icon {
  margin-right: 5px;
}
.batch-update-menu {
  max-height: min(65vh, 490px);
  overflow-y: auto;
}
.batch-update-hint {
  padding: 2px 2px 8px;
  color: #909399;
  font-size: 12px;
}
.batch-update-group {
  padding: 11px 2px;
  border-top: 1px solid #ebeef5;
}
.batch-update-group-title {
  margin-bottom: 8px;
  color: #606266;
  font-size: 12px;
  font-weight: 600;
}
.batch-devices .batch-update-options {
  max-height: 126px;
  overflow-y: auto;
}
.batch-devices .el-checkbox {
  margin-right: 0;
  min-width: 0;
  height: 26px;
}
.batch-devices :deep(.el-checkbox__label) {
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.device-hint { font-size: 12px; color: var(--el-text-color-secondary); }
.device-actions { margin-top: 10px; display: flex; align-items: center; }
.device-actions span { margin-right: auto; }
.batch-update-options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.batch-update-option {
  min-height: 32px;
  padding: 5px 9px;
  border: 1px solid transparent;
  border-radius: 3px;
  background: #f7f8fa;
  color: #606266;
  text-align: left;
  cursor: pointer;
}
.batch-update-option:hover:not(:disabled),
.batch-update-option:focus-visible {
  border-color: #b3d8ff;
  background: #ecf5ff;
  color: #409eff;
}
.batch-update-option:disabled { cursor: not-allowed; opacity: .5; }
.batch-update-option strong { font-weight: 600; }
.batch-update-option span { margin-left: 5px; color: #909399; font-size: 12px; }
.pagination-container {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}
.import-source-summary {
  margin: -8px 0 16px 100px;
  padding: 8px 10px;
  color: #606266;
  font-size: 12px;
  line-height: 20px;
  background: #f5f7fa;
  border-radius: 4px;
}
.import-version-option-meta {
  float: right;
  margin-left: 24px;
  color: #909399;
  font-size: 12px;
}
/* Status colors for Select */
:deep(.status-pass .el-input__inner) {
  color: #67C23A;
  font-weight: bold;
}
:deep(.status-fail .el-input__inner) {
  color: #F56C6C;
  font-weight: bold;
}
:deep(.status-na .el-input__inner) {
  color: #909399;
}
:deep(.status-pending .el-input__inner) {
  color: #E6A23C;
  font-weight: bold;
}
.preconditions-cell,
.steps-cell,
.devices-cell,
.expected-cell {
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 100px;
  overflow-y: auto;
  line-height: 1.5;
}
.case-row-action {
  --case-action-color: var(--el-color-primary);
  --case-action-hover: var(--el-color-primary-light-3);
  display: inline-grid;
  place-items: center;
  vertical-align: middle;
  min-inline-size: 28px;
  min-block-size: 28px;
  padding: 4px;
  border: 0;
  border-radius: var(--el-border-radius-base);
  background: transparent;
  color: var(--case-action-color);
  cursor: pointer;
}
.case-row-action + .case-row-action {
  margin-inline-start: 6px;
}
.case-row-action-danger {
  --case-action-color: var(--el-color-danger);
  --case-action-hover: var(--el-color-danger-light-3);
}
.case-row-action:hover {
  color: var(--case-action-hover);
}
.case-row-action:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: -2px;
}
.case-row-action svg {
  inline-size: 14px;
  block-size: 14px;
}
</style>
