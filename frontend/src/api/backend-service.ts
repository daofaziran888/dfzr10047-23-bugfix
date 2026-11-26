import { fetchJson, request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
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

// ---------------------------------------------------------------------------
// 恢复资格链路：恢复申请、字节绑定确认、资格回执、资格闸出件
// ---------------------------------------------------------------------------

export type JsonRecord = Record<string, unknown>

async function postJson<T = JsonRecord>(path: string, body: JsonRecord): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as T
}

export interface EligibilityReceipt extends JsonRecord {
  ok?: boolean
  eligible?: boolean
  can_continue?: boolean
  blocked?: boolean
  回执编号?: string
  关联批次?: string
  当前字节指纹?: string
  获准字节?: string
  认定格式?: string
  命中解析器?: string
  资格依据?: string
  缺失证据?: string
  可继续处理?: string
  missing_evidence?: string[]
  message?: string
}

export interface RecoveryView extends JsonRecord {
  ok: boolean
  message?: string
  eligible?: boolean
  receipt?: EligibilityReceipt
  versions?: JsonRecord[]
  恢复单号?: string
  status?: string
}

export function applyRecovery(body: JsonRecord): Promise<RecoveryView> {
  return postJson<RecoveryView>('/api/recovery/apply', body)
}

export function checkEligibility(body: JsonRecord): Promise<EligibilityReceipt> {
  return postJson<EligibilityReceipt>('/api/recovery/eligibility', body)
}

export function confirmFormatBytes(body: JsonRecord): Promise<JsonRecord> {
  return postJson('/api/recovery/confirm', body)
}

export function probeVersion(body: JsonRecord): Promise<JsonRecord> {
  return postJson('/api/recovery/probe', body)
}

export function registerVersion(body: JsonRecord): Promise<JsonRecord> {
  return postJson('/api/recovery/register-version', body)
}

export function dispatchRecovery(body: JsonRecord): Promise<JsonRecord & { ok: boolean; message?: string }> {
  return postJson('/api/recovery/dispatch', body)
}

export function recoveryOverview(fileNo: string, batchId = ''): Promise<JsonRecord> {
  const query = new URLSearchParams({ file_no: fileNo, batch_id: batchId }).toString()
  return fetchJson<JsonRecord>(`/api/recovery/overview?${query}`)
}
