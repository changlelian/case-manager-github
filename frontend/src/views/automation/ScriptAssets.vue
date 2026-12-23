<template>
  <el-card class="assets" shadow="never" v-loading="busy">
    <template #header>
      <header class="page-header">
        <h3>自动化资产</h3>
        <el-select v-model="project" :disabled="busy" filterable style="width:218px" @change="chooseProject">
          <el-option v-for="p in projects" :key="p.id" :value="p.id" :label="p.name"/>
        </el-select>
        <el-select v-model="version" :disabled="busy" placeholder="选择执行库" style="width:200px" @change="load">
          <el-option v-for="v in versions" :key="v.id" :value="v.id" :label="v.name"/>
        </el-select>
        <div class="grow"></div>
        <el-button v-if="data.configure" @click="$router.push({name:'GitRepositories',query:{project}})">Git 仓库管理</el-button>
        <el-button :disabled="!data.history?.length" @click="historyOpen=true">版本记录</el-button>
        <el-button v-if="data.manage && !data.remote" type="primary" :disabled="!data.configured" @click="sync">同步 Git 提交</el-button>
      </header>
    </template>
    <p v-if="data.source_name && data.source_name !== release?.repository">待同步仓库 · {{ data.source_name }}</p>
    <el-empty v-if="!release" :description="!version ? '请选择包含执行库的项目' : data.configured ? '当前仓库尚未同步，请先同步脚本' : '当前项目未启用仓库，请在「系统设置 → Git 仓库管理」中配置'"/>
    <template v-else>
      <div class="repo"><b>{{ release.repository }}</b><code>{{ release.commit.slice(0,8) }}</code>
        <span>{{ date(release.created_at) }} 同步 · 仅收录已提交的脚本</span>
        <router-link to="/automation/tasks">前往自动执行 →</router-link>
      </div>
      <section>
        <button v-for="(name,i) in labels" :key="name" :class="{active:filter===i}" @click="filter=i">
          {{ name }}<strong>{{ counts[i].toLocaleString() }}</strong>
        </button>
      </section>
      <header>
        <el-input v-model="search" :prefix-icon="Search" clearable placeholder="搜索脚本名称、标签或路径" style="width:300px"/>
        <el-select v-model="moduleName" clearable filterable placeholder="所有脚本目录" style="width:255px">
          <el-option v-for="m in modules" :key="m" :value="m"/>
        </el-select>
        <div class="grow"></div>
        <span>混合执行 · 脚本 {{ counts[1] }} 条，AI {{ data.cases.length-counts[1] }} 条</span>
      </header>
      <el-table :data="pageRows" border stripe style="width: 100%" @row-click="open" empty-text="没有匹配的脚本">
        <el-table-column prop="displayName" label="脚本名称" min-width="220" show-overflow-tooltip />
        <el-table-column label="脚本标识" min-width="135" show-overflow-tooltip>
          <template #default="{ row }">{{ row.key || '无唯一标签' }}</template>
        </el-table-column>
        <el-table-column prop="module" label="脚本目录" min-width="165" show-overflow-tooltip />
        <el-table-column label="执行库用例" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">{{ row.bound?.title || row.binding?.title || row.candidate?.title || '—' }}</template>
        </el-table-column>
        <el-table-column label="关联状态" width="120" align="center">
          <template #default="{ row }">
            <el-tooltip :disabled="!row.reason" :content="row.reason || ''" placement="top">
              <el-tag :type="tones[row.state]" size="small">{{ labels[row.state] }}</el-tag>
            </el-tooltip>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90" align="left" fixed="right">
          <template #default="{ row }">
            <el-button v-if="data.manage && !row.reason" link type="primary" :icon="Link"
              title="管理关联" aria-label="管理关联" @click.stop="open(row)" />
            <el-button v-else link type="primary" :icon="View"
              title="查看详情" aria-label="查看详情" @click.stop="open(row)" />
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-if="filtered.length > pageSize" v-model:current-page="page" :page-size="pageSize"
        :total="filtered.length" layout="total, prev, pager, next" />
    </template>
    <el-drawer v-model="show" title="脚本详情" size="min(510px, 96vw)">
      <article v-if="selected">
        <h3>{{ selected.displayName }}</h3>
        <p v-if="selected.name !== selected.displayName">脚本原名：{{ selected.name }}</p>
        <code>{{ selected.key }}</code><p>{{ selected.file }}</p>
        <el-tag v-for="t in selected.tags" :key="t" type="info">{{ t }}</el-tag>
        <h4>脚本步骤</h4>
        <ol><li v-for="(step,i) in selected.steps" :key="i">{{ step }}</li></ol>
        <el-divider/>
        <h4>关联执行库用例</h4>
        <p v-if="selected.binding">{{ selected.binding.title }} · {{ selected.binding.reviewer }} · {{ date(selected.binding.confirmed_at) }}</p>
        <el-alert v-if="selected.reason" :title="selected.reason+'，请在 Git 中修订后重新同步'" :closable="false" type="warning"/>
        <template v-else-if="data.manage">
          <p>标题相近仅供参考。确认前请核对脚本步骤、测试数据、设备及预期结果。重新导入后按内容匹配。</p>
          <el-select-v2 style="margin-bottom:12px" v-model="caseId" :options="options" filterable clearable placeholder="按模块或标题选择用例"/>
          <div v-if="chosen" class="detail">
            <b>{{ chosen.module }} · {{ chosen.item }}</b>
            <p>{{ chosen.title }}</p>
            <p v-for="field in ['preconditions','steps','test_data','expected']" :key="field">{{ chosen[field] }}</p>
          </div>
          <el-button type="primary" :disabled="!chosen || busy" @click="save('bind')">确认关联</el-button>
          <el-popconfirm v-if="selected.binding" title="解除当前脚本关联？" @confirm="save('unbind')">
            <template #reference><el-button>解除关联</el-button></template>
          </el-popconfirm>
        </template>
      </article>
    </el-drawer>
    <el-drawer v-model="historyOpen" title="最近同步的版本">
      <p v-for="r in data.history" :key="r.id">{{ r.repository }} · {{ date(r.created_at) }}　<code>{{ r.commit.slice(0,12) }}</code></p>
    </el-drawer>
  </el-card>
</template>
<script setup>
import { computed, ref, shallowRef, watch, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Link, Search, View } from '@element-plus/icons-vue'
import { getProjects } from '@/api/projects'
import { getScriptAssets, manageScriptAssets } from '@/api/automationTasks'
const projects=ref([]), project=ref(), version=ref(), data=shallowRef({}), busy=ref(false)
const filter=ref(0), search=ref(''), moduleName=ref(''), page=ref(1)
const show=ref(false), historyOpen=ref(false), selected=shallowRef(), caseId=ref()
const labels=['全部脚本','已关联','待确认','待复核','未关联','不可关联']
const tones=['info','success','primary','warning','info','danger']
const date=t=>new Date(t).toLocaleString('zh-CN',{hour12:false})
const versions=computed(()=>projects.value.find(p=>p.id===project.value)?.versions?.filter(v=>v.category==='dev_library') || [])
const release=computed(()=>data.value.release)
const norm=t=>t.toLowerCase().replace(/^\[[^\]]+\]/,'').replace(/[\s“”「」]/g,'')
const rows=computed(()=>{
  const bindings=new Map(data.value.bindings?.map(b=>[b.key,b]))
  const cases=data.value.cases || []
  const titles=cases.map(c=>[norm(c.title),c]).filter(([title])=>title.length>=4)
  return (data.value.rows || []).map(r=>{
    const binding=bindings.get(r.key)
    const matches=binding ? cases.filter(c=>c.fingerprint===binding.fingerprint) : []
    const bound=matches.length===1 ? matches[0] : null
    const name=norm(r.name)
    const candidates=binding || r.reason ? [] : titles.filter(([t])=>name===t ||
      (name.includes(t) && !/没有|禁止|不应|未能|不能|失败|异常|错误|无法/.test(name.replace(t,''))))
    const candidate=candidates.length===1 ? candidates[0][1] : null
    // Keep the YAML name intact for matching and report verification.
    const displayName = bound?.title || r.name
    return {...r,displayName,binding,bound,candidate,state:r.reason?5:bound?1:binding?3:candidate?2:4}
  }).sort((a,b)=>[0,3,1,2,4,5][a.state]-[0,3,1,2,4,5][b.state])
})
const counts=computed(()=>rows.value.reduce((n,r)=>{n[r.state]++;return n},[rows.value.length,0,0,0,0,0]))
const modules=computed(()=>[...new Set(rows.value.map(r=>r.module))].sort())
const filtered=computed(()=>rows.value.filter(r=>(!filter.value || r.state===filter.value) &&
  (!moduleName.value || r.module===moduleName.value) &&
  [r.displayName,r.name,r.key,r.file,...r.tags].join(' ').toLowerCase().includes(search.value.trim().toLowerCase())))
watch(filtered,()=>page.value=1)
const pageSize = 20
const pageRows = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const options=computed(()=>data.value.cases?.map(c=>({value:c.id,label:c.module+' · '+c.title+' #'+c.id})) || [])
const chosen=computed(()=>data.value.cases?.find(c=>c.id===caseId.value))
function open(row){
  selected.value=row
  caseId.value=row.bound?.id || row.candidate?.id
  show.value=true
}
function error(e){
  const d=e.response?.data
  ElMessage.error(d?.detail || d?.[0] || '操作失败，请检查连接及项目权限')
}
let requestId = 0
async function load(change){
  const id = ++requestId
  if (!change?.operation) {
    data.value = {}
    selected.value = null
    show.value = historyOpen.value = false
  }
  busy.value=true
  const scope={project:project.value,version:version.value}
  try{
    if(change?.operation){
      await manageScriptAssets({...scope,...change})
      ElMessage.success('已更新自动化资产')
      show.value=false
    }
    const result = scope.version ? await getScriptAssets(scope) : {}
    if (id === requestId) data.value = result
  }catch(e){
    if (id !== requestId) return
    if(!change?.operation) data.value={}
    error(e)
  } finally{if(id === requestId) busy.value=false}
}
function save(operation){
  const row=selected.value
  return load({operation,release:release.value.id,key:row.key,previous:row.binding?.fingerprint,
    case:caseId.value,fingerprint:chosen.value?.fingerprint})
}
async function sync(){
  if(release.value && !await ElMessageBox.confirm('若提交有变化，新版脚本需要重新确认关联。已创建的任务保留原版本。','同步仓库').catch(()=>false)) return
  await load({operation:'sync'})
}
function chooseProject(){
  version.value=versions.value[0]?.id
  moduleName.value=search.value=''
  filter.value=0
  return load()
}
onMounted(async()=>{
  try{
    for(let i=1;;i++){
      const list=await getProjects({page:i,page_size:100})
      projects.value.push(...list.results)
      if(!list.next) break
    }
    const requested=Number(new URLSearchParams(location.search).get('project'))
    project.value=projects.value.find(p=>p.id===requested)?.id || projects.value.find(p=>p.versions?.some(v=>v.category==='dev_library'))?.id
    await chooseProject()
  }catch(e){error(e)}
})
</script>
<style scoped>
.assets :deep(.el-card__header) { padding: 14px 18px; }
.assets :deep(.el-table__body tr) { cursor: pointer; }
.page-header { margin-bottom: 0; gap: 12px 20px; }
.page-header h3 { margin: 0; font-size: 18px; }
header,.repo,section{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:18px}
.grow{flex:1}.repo,header span,p{color:var(--el-text-color-secondary);font-size:13px}
.repo{padding:12px;background:var(--el-fill-color-light);border-radius:5px}.repo b{color:var(--el-text-color-primary)}
a{margin-left:auto;color:var(--el-color-primary);text-decoration:none}code{color:var(--el-color-primary);background:var(--el-color-primary-light-9);padding:3px 6px;border-radius:4px}
section button{flex:1;min-width:100px;background:transparent;border:1px solid var(--el-border-color);border-radius:7px;padding:12px 16px;text-align:left;color:var(--el-text-color-regular);cursor:pointer}
button.active,section button:hover{border-color:var(--el-color-primary);color:var(--el-color-primary);background:var(--el-color-primary-light-9)}
strong{display:block;font-size:23px;margin-top:6px}
.el-pagination{justify-content:flex-end;margin-top:14px}article .el-tag{margin:3px}article{overflow-wrap:anywhere}li,p{line-height:1.65}.detail{background:var(--el-fill-color-light);padding:14px;margin:14px 0;white-space:pre-wrap}
</style>
