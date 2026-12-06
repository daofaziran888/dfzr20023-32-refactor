<template>
  <section class="page" data-module="field_handover">
    <header class="page-head">
      <div>
        <h2>现场处置交接</h2>
        <p class="page-desc">
          巡塘处置与设备维护共用一张交接回执：接续派单、撤回、完工与现场签认在此统一核验，
          同一回执不结两份，完工结论同步到巡塘处置待办。
        </p>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">交接回执总数</span>
        <strong class="stat-value">{{ receipts.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待现场办理/复核</span>
        <strong class="stat-value">{{ pendingCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">现场已结</span>
        <strong class="stat-value">{{ closedCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已撤回待补完工</span>
        <strong class="stat-value">{{ withdrawnCount }}</strong>
      </article>
    </div>

    <form class="filter-bar analysis-form" @submit.prevent="reload">
      <label class="filter-item">
        <span>巡塘单ID</span>
        <input v-model.number="queryPatrolId" data-testid="filter-patrol" placeholder="如 6" />
      </label>
      <label class="filter-item">
        <span>设备维护单ID</span>
        <input v-model.number="queryEquipId" data-testid="filter-equip" placeholder="如 9" />
      </label>
      <label class="filter-item check-item">
        <input v-model="onlyPending" type="checkbox" data-testid="filter-pending" />
        <span>只看待办</span>
      </label>
      <button class="btn" data-testid="query" type="submit">查询回执</button>
      <button class="btn ghost" type="button" @click="resetQuery">重置条件</button>
    </form>

    <section class="dispatch-panel">
      <h3>接续办理：巡塘异常交接设备维修</h3>
      <form class="filter-bar" @submit.prevent="submitDispatch">
        <label class="filter-item">
          <span>巡塘单ID</span>
          <input v-model.number="dispatchPatrolId" data-testid="dispatch-patrol" required />
        </label>
        <label class="filter-item">
          <span>设备维护单ID</span>
          <input v-model.number="dispatchEquipId" data-testid="dispatch-equip" required />
        </label>
        <button class="btn primary" data-testid="submit-dispatch" type="submit" :disabled="busy">
          {{ busy ? '提交中…' : '交接派单' }}
        </button>
        <span class="hint">跨区同名设备按区域分别建单，已派维修不会因撤单再派。</span>
      </form>
    </section>

    <section v-if="todos.length" class="todo-panel">
      <h3>巡塘处置待办（{{ todos.length }}）</h3>
      <ul class="todo-list">
        <li v-for="item in todos" :key="`todo-${item.id}`" class="todo-item">
          <span class="todo-code">{{ item.回执编号 }}</span>
          <span>巡塘单 {{ item.巡塘单 }} / 设备单 {{ item.设备维护单 }}（{{ item.设备名称 }}）</span>
          <span :class="['status-tag', statusClass(item.现场状态)]">{{ item.现场状态 }}</span>
          <span class="todo-owner">经办：{{ item.待办经办 ?? '—' }}</span>
        </li>
      </ul>
    </section>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>回执编号</th>
            <th>巡塘单</th>
            <th>设备维护单</th>
            <th>设备/区域</th>
            <th>现场状态</th>
            <th>待办经办</th>
            <th>派单/完结时刻</th>
            <th>现场动作核验</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="row in receipts" :key="String(row.id)">
            <tr :data-testid="`row-${row.id}`" :data-status="row.现场状态">
              <td>{{ row.回执编号 }}</td>
              <td>{{ row.巡塘单 }}</td>
              <td>{{ row.设备维护单 }}</td>
              <td>{{ row.设备名称 }}<br /><small>{{ row.所在区域 }} · {{ row.安装位置 }}</small></td>
              <td><span :class="['status-tag', statusClass(row.现场状态)]">{{ row.现场状态 }}</span></td>
              <td>{{ row.待办经办 ?? '—' }}</td>
              <td>
                <small>派单 {{ formatTime(row.派单时间) }}</small><br />
                <small>完结 {{ row.完结时间 ? formatTime(row.完结时间) : '—' }}</small>
              </td>
              <td class="row-actions">
                <button
                  class="link"
                  type="button"
                  :data-testid="`action-${row.id}-巡塘撤回`"
                  @click="submitAction('巡塘撤回', row)"
                >
                  巡塘撤回
                </button>
                <button
                  class="link"
                  type="button"
                  :data-testid="`action-${row.id}-设备完工`"
                  @click="submitAction('设备完工', row)"
                >
                  设备完工
                </button>
                <button
                  class="link"
                  type="button"
                  :data-testid="`action-${row.id}-现场签认`"
                  @click="submitAction('现场签认', row)"
                >
                  现场签认
                </button>
              </td>
            </tr>
            <tr class="event-row" :data-testid="`events-${row.id}`">
              <td colspan="8">
                <ul class="event-list">
                  <li v-for="(event, index) in row.现场动作" :key="index" class="event-item">
                    <span class="event-name">{{ event.动作 }}</span>
                    <span>经办：{{ event.经办 }}</span>
                    <span>确认时刻：{{ formatTime(event.确认时刻) }}</span>
                    <span v-if="event.备注">备注：{{ event.备注 }}</span>
                  </li>
                </ul>
              </td>
            </tr>
          </template>
          <tr v-if="!receipts.length">
            <td colspan="8" class="empty-state">暂无交接回执，可先在上方接续派单</td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer class="page-foot">
      <span>共 {{ receipts.length }}{{ onlyPending ? ' 条待办' : ' 条' }}回执</span>
      <span v-if="message" :class="messageOk ? 'good' : 'error-text'">{{ message }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  dispatchHandover,
  listFieldTodos,
  listHandoverReceipts,
  submitFieldAction,
} from '@/api/backend-service'
import type { HandoverReceipt } from '@/data/types'

const receipts = ref<HandoverReceipt[]>([])
const todos = ref<HandoverReceipt[]>([])
const queryPatrolId = ref<number | null>(null)
const queryEquipId = ref<number | null>(null)
const onlyPending = ref(false)
const dispatchPatrolId = ref<number | null>(null)
const dispatchEquipId = ref<number | null>(null)
const busy = ref(false)
const message = ref('')
const messageOk = ref(true)

const pendingCount = computed(
  () => receipts.value.filter((row) => row.现场状态 === '待现场处置' || row.现场状态 === '待现场复核').length,
)
const closedCount = computed(() => receipts.value.filter((row) => row.现场状态 === '现场已结').length)
const withdrawnCount = computed(() => receipts.value.filter((row) => row.现场状态 === '已撤回').length)

function statusClass(status: string): string {
  if (status === '现场已结') return 'status-closed'
  if (status === '已撤回') return 'status-withdrawn'
  if (status === '待现场复核') return 'status-review'
  return 'status-pending'
}

function formatTime(value: string): string {
  if (!value) return '—'
  return value.replace('T', ' ').replace('+00:00', ' UTC')
}

function notify(ok: boolean, text: string) {
  messageOk.value = ok
  message.value = text
}

async function reload() {
  message.value = ''
  try {
    receipts.value = await listHandoverReceipts({
      patrolId: queryPatrolId.value ?? undefined,
      equipId: queryEquipId.value ?? undefined,
      onlyPending: onlyPending.value,
    })
    todos.value = await listFieldTodos()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '交接回执读取失败')
  }
}

function resetQuery() {
  queryPatrolId.value = null
  queryEquipId.value = null
  onlyPending.value = false
  void reload()
}

async function submitDispatch() {
  if (!dispatchPatrolId.value || !dispatchEquipId.value) return
  busy.value = true
  try {
    const result = await dispatchHandover(dispatchPatrolId.value, dispatchEquipId.value)
    notify(result.ok, result.message)
    if (result.ok) {
      dispatchPatrolId.value = null
      dispatchEquipId.value = null
    }
    await reload()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '交接派单失败')
  } finally {
    busy.value = false
  }
}

async function submitAction(action: string, row: HandoverReceipt) {
  try {
    const result = await submitFieldAction(
      action,
      { patrolId: row.巡塘单, equipId: row.设备维护单 },
    )
    notify(result.ok, result.message)
    await reload()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '现场动作提交失败')
  }
}

onMounted(reload)
</script>

<style scoped>
.dispatch-panel,
.todo-panel {
  background: var(--panel-bg, #f7fafc);
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px 16px;
  margin: 14px 0;
}

.dispatch-panel h3,
.todo-panel h3 {
  margin: 0 0 10px;
  font-size: 15px;
}

.check-item {
  display: flex;
  align-items: center;
  gap: 6px;
}

.check-item input {
  width: auto;
}

.hint {
  color: #64748b;
  font-size: 13px;
  align-self: center;
}

.todo-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 8px;
}

.todo-item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  font-size: 14px;
}

.todo-code {
  font-weight: 600;
}

.todo-owner {
  color: #b45309;
}

.status-tag {
  display: inline-block;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.status-pending {
  background: #fef3c7;
  color: #b45309;
}

.status-review {
  background: #dbeafe;
  color: #1d4ed8;
}

.status-closed {
  background: #dcfce7;
  color: #15803d;
}

.status-withdrawn {
  background: #fee2e2;
  color: #b91c1c;
}

.event-row td {
  background: #f8fafc;
  padding: 8px 16px;
}

.event-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 4px;
}

.event-item {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  font-size: 13px;
  color: #475569;
}

.event-name {
  font-weight: 600;
  color: #0f172a;
}
</style>
