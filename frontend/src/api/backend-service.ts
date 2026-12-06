import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, HandoverReceipt, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ==================== 现场处置交接回执 ====================

type HandoverListResponse = { ok: boolean; total: number; items: HandoverReceipt[] }
type HandoverActionResponse = { ok: boolean; message: string; entry: HandoverReceipt | null }

export async function listHandoverReceipts(params: {
  status?: string
  patrolId?: number
  equipId?: number
  onlyPending?: boolean
} = {}): Promise<HandoverReceipt[]> {
  const query = new URLSearchParams()
  if (params.status) query.set('status', params.status)
  if (params.patrolId) query.set('patrol_id', String(params.patrolId))
  if (params.equipId) query.set('equip_id', String(params.equipId))
  if (params.onlyPending) query.set('only_pending', 'true')
  const response = await request(`/api/field-handover/receipts?${query}`)
  if (!response.ok) throw new Error('交接回执读取失败')
  const result: HandoverListResponse = await response.json()
  return result.items
}

export async function listFieldTodos(): Promise<HandoverReceipt[]> {
  const response = await request('/api/field-handover/todos')
  if (!response.ok) throw new Error('现场处置待办读取失败')
  const result: HandoverListResponse = await response.json()
  return result.items
}

export async function dispatchHandover(patrolId: number, equipId: number): Promise<HandoverActionResponse> {
  const response = await request('/api/field-handover/dispatch', {
    method: 'POST',
    body: JSON.stringify({ patrol_id: patrolId, equip_id: equipId }),
  })
  return await response.json()
}

export async function submitFieldAction(
  action: string,
  locator: { patrolId?: number; equipId?: number },
  operator = '',
  remark = '',
): Promise<HandoverActionResponse> {
  const body: Record<string, string | number> = { action }
  if (locator.patrolId) body.patrol_id = locator.patrolId
  if (locator.equipId) body.equip_id = locator.equipId
  if (operator) body.operator = operator
  if (remark) body.remark = remark
  const response = await request('/api/field-handover/field-actions', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return await response.json()
}
