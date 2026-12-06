/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type HandoverEvent = {
  动作: string
  经办: string
  确认时刻: string
  备注: string
}

export type HandoverReceipt = {
  id: number
  回执编号: string
  巡塘单: number
  设备维护单: number
  设备名称: string
  所在区域: string
  安装位置: string
  现场状态: string
  待办经办: string | null
  派单时间: string
  完结时间: string | null
  现场动作: HandoverEvent[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
