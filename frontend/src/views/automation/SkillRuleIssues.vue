<template>
  <section v-if="groups.length" class="rule-report" aria-label="用例前置条件与 Skill 规则检查">
    <article v-for="{ event, title } in groups" :key="event.id">
      <header>
        <strong>{{ event.rule_issues.every(item => item.field === 'preconditions') ? '用例前置条件检查' : '执行规则检查' }}</strong>
        <span>#{{ event.case_id }} · {{ title }}</span>
        <el-button v-if="event.has_screenshot" link type="primary" size="small" @click="$emit('evidence', event)">
          查看截图
        </el-button>
      </header>
      <div v-for="(issue, i) in event.rule_issues" :key="i" class="rule-item">
        <div class="rule-source">
          <el-tag size="small" :type="states[issue.status].type">{{ states[issue.status].label }}</el-tag>
          <b>{{ fields[issue.field] }}</b>
          <span v-if="issue.skill && issue.field !== 'preconditions'">{{ issue.skill.name }} · R{{ issue.skill.number }}</span>
          <span v-if="issue.step_number">第 {{ issue.step_number }} 步</span>
        </div>
        <dl>
          <dt>{{ issue.field === 'preconditions' ? '用例原文' : '规则原文' }}</dt><dd>{{ issue.quote || issue.rule }}</dd>
          <template v-if="issue.action"><dt>关联操作</dt><dd>{{ issue.action }}</dd></template>
          <dt>{{ issue.status === 'legacy' ? '记录说明' : '判定依据' }}</dt>
          <dd>{{ issue.reason }}</dd>
        </dl>
        <details v-if="issue.quote && issue.rule !== issue.quote">
          <summary>{{ issue.field === 'preconditions' ? '查看全部前置条件' : '查看完整规则' }}</summary>
          <p>{{ issue.rule }}</p>
        </details>
      </div>
    </article>
  </section>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({ events: { type: Array, required: true }, cases: { type: Array, required: true } })
defineEmits(['evidence'])
const fields = {
  ready_condition: '执行前条件', preconditions: '用例前置条件',
  forbidden_actions: '禁止操作', completion_condition: '结束条件',
}
const states = {
  violation: { label: '规则不符合', type: 'danger' },
  uncertain: { label: '无法确认', type: 'warning' },
  legacy: { label: '历史检查范围', type: 'info' },
}
const groups = computed(() => {
  const titles = new Map(props.cases.map(item => [item.id, item.title]))
  return props.events.filter(event => event.rule_issues?.length)
    .map(event => ({ event, title: titles.get(event.case_id) }))
})
</script>

<style scoped>
.rule-report {
  margin: 10px 0 14px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 4px;
  font-size: 13px;
  line-height: 1.6;
  max-height: 42vh;
  overflow: auto;
  overflow-wrap: anywhere;
}
header, .rule-source { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 12px; }
header { padding: 8px 14px; background: var(--el-fill-color-light); }
header span { flex: 1; min-width: 140px; }
header span, .rule-source span:not(.el-tag), dt { color: var(--el-text-color-secondary); }
.rule-item { padding: 12px 14px; }
.rule-item + .rule-item { border-top: 1px solid var(--el-border-color-lighter); }
dl { margin: 8px 0 0; display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 4px 8px; }
dd, details p { margin: 0; white-space: pre-wrap; }
details { margin-top: 6px; }
summary { color: var(--el-color-primary); cursor: pointer; }
</style>
