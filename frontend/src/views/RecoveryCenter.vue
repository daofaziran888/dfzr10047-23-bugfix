<template>
  <section class="recovery-center" data-testid="recovery-center">
    <header class="page-head">
      <div>
        <h2>恢复核验中心 · 解析资格回执</h2>
        <p class="page-desc">
          申请恢复只做服务端资格核验：合格探测或绑定当前字节的人工确认才能签发解析资格回执；
          解析路由凭回执取得获准字节与解析器，未过闸不写字段、不产生送达回执。
        </p>
      </div>
    </header>

    <div class="recovery-setup bar-panel">
      <label class="setup-item">
        <span>同号编号</span>
        <input v-model="fileNo" data-testid="input-file-no" placeholder="如 TONG-20260926-01" />
      </label>
      <label class="setup-item grow">
        <span>同一目标位置</span>
        <input v-model="targetPath" data-testid="input-target" />
      </label>
      <label class="setup-item">
        <span>操作者</span>
        <input v-model="operator" data-testid="input-operator" />
      </label>
      <label class="setup-item select-version">
        <span>继续处理的版本（选择会保留）</span>
        <select v-model="selectedRole" data-testid="select-version">
          <option value="original">原件</option>
          <option value="corrected">同号修正版</option>
        </select>
      </label>
      <button class="btn primary" data-testid="apply-recovery" type="button" @click="submitRecoveryApply">
        申请恢复
      </button>
    </div>

    <p v-if="banner" class="banner" :class="bannerOk ? 'ok' : 'blocked'" data-testid="recovery-banner">
      {{ banner }}
    </p>

    <div class="version-grid">
      <article
        v-for="version in versions"
        :key="version.role"
        class="version-card bar-panel"
        :data-testid="`version-card-${version.role}`"
        :data-batch="version.batchId"
        :data-eligible="String(!!version.receipt?.eligible)"
      >
        <header class="version-head">
          <h3>{{ version.title }}</h3>
          <span class="role-tag">{{ version.role === 'original' ? '原件' : '同号修正版' }}</span>
        </header>

        <div class="form-grid">
          <label><span>批次编号</span>
            <input v-model="version.batchId" :data-testid="`batch-${version.role}`" />
          </label>
          <label><span>魔数特征(HEX)</span>
            <input v-model="version.magicHex" :data-testid="`magic-${version.role}`" />
          </label>
          <label><span>声明格式</span>
            <input v-model="version.declaredFormat" placeholder="csv" />
          </label>
          <label><span>确认格式</span>
            <input v-model="version.confirmFormat" :data-testid="`confirm-format-${version.role}`" placeholder="csv-utf8" />
          </label>
        </div>

        <label class="full-line"><span>文件内容/字节标识（确认与出件都绑定这份字节）</span>
          <textarea v-model="version.content" rows="2" :data-testid="`content-${version.role}`"></textarea>
        </label>
        <p class="hash-line" :data-testid="`hash-${version.role}`">字节指纹：{{ version.byteHash || '（操作后计算）' }}</p>

        <div class="btn-row">
          <button class="btn" type="button" :data-testid="`probe-${version.role}`" @click="probe(version)">
            发起探测
          </button>
          <button class="btn" type="button" :data-testid="`confirm-${version.role}`" @click="confirmBytes(version)">
            人工确认并绑定当前字节
          </button>
          <button class="btn ghost" type="button" :data-testid="`check-${version.role}`" @click="check(version)">
            核验解析资格
          </button>
        </div>

        <div
          class="receipt"
          :class="version.receipt?.eligible ? 'receipt-ok' : 'receipt-blocked'"
          :data-testid="`receipt-${version.role}`"
        >
          <template v-if="version.receipt">
            <strong>
              解析资格回执 {{ version.receipt.回执编号 || version.receipt.receipt_no || '' }}：
              {{ version.receipt.eligible ? '具备解析资格，可继续处理' : '资格不足，页面阻断继续出件' }}
            </strong>
            <p>确认依据/资格依据：{{ version.receipt.资格依据 || '—' }}</p>
            <p>认定格式：{{ version.receipt.认定格式 || '—' }}　解析器：{{ version.receipt.命中解析器 || '—' }}</p>
            <p>获准字节：{{ version.receipt.获准字节 || '—' }}</p>
            <p v-if="!version.receipt.eligible" class="missing" data-testid="missing-evidence">
              还缺证据：{{ version.receipt.缺失证据 || '缺少合格探测或绑定当前字节的人工确认' }}
            </p>
          </template>
          <template v-else>
            <strong>尚未核验解析资格</strong>
            <p>请先探测或进行绑定字节的人工确认，再核验资格。</p>
          </template>
        </div>

        <label class="full-line"><span>待解析数据行（JSON 数组，真实解析输入）</span>
          <textarea v-model="version.rowsText" rows="4" :data-testid="`rows-${version.role}`"></textarea>
        </label>
        <label class="full-line"><span>投递记录编号</span>
          <input v-model="version.deliverNo" :data-testid="`deliver-no-${version.role}`" />
        </label>

        <div class="btn-row">
          <button
            class="btn primary"
            type="button"
            :disabled="!version.receipt?.eligible || version.busy"
            :data-testid="`dispatch-${version.role}`"
            @click="dispatch(version)"
          >
            {{ version.busy ? '处理中…' : '回到该版本继续：解析并出件' }}
          </button>
        </div>

        <div v-if="version.result" class="dispatch-result" :data-testid="`result-${version.role}`">
          <p :class="version.result.ok ? 'ok-text' : 'blocked-text'">{{ version.result.message }}</p>
          <template v-if="version.result.ok && version.result.deliver">
            <p>投递状态：{{ String((version.result.deliver as JsonRecord).status ?? '') }}
              编号 {{ String((version.result.deliver as JsonRecord).投递记录编号 ?? '') }}</p>
            <p>送达回执保存的当次真实输入：
              {{ String((version.result.deliver as JsonRecord).真实输入指纹 ?? version.result.input_hash ?? '') }}
            </p>
            <p>解析成功行数：{{ String(version.result.success_rows ?? '') }}
              <template v-if="version.result.duplicate">（同内容重复提交，只记一次有效解析）</template>
              <template v-if="version.result.skipped">（同一目标已有有效出件，跳过覆盖）</template>
            </p>
          </template>
        </div>
      </article>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  applyRecovery,
  checkEligibility,
  confirmFormatBytes,
  dispatchRecovery,
  probeVersion,
  type EligibilityReceipt,
  type JsonRecord,
} from '@/api/backend-service'

interface VersionState {
  role: 'original' | 'corrected'
  title: string
  batchId: string
  magicHex: string
  declaredFormat: string
  confirmFormat: string
  content: string
  byteHash: string
  rowsText: string
  deliverNo: string
  receipt: EligibilityReceipt | null
  result: (JsonRecord & { ok: boolean; message?: string }) | null
  busy: boolean
}

const fileNo = ref('TONG-20260926-01')
const targetPath = ref('/data/cooked/tong-20260926/')
const operator = ref('ops-on-duty')
const selectedRole = ref<'original' | 'corrected'>('original')
const banner = ref('')
const bannerOk = ref(false)

async function hashText(text: string): Promise<string> {
  try {
    const buffer = new TextEncoder().encode(text)
    if (globalThis.crypto?.subtle) {
      const digest = await globalThis.crypto.subtle.digest('SHA-256', buffer)
      return 'sha256:' + Array.from(new Uint8Array(digest))
        .map((b) => b.toString(16).padStart(2, '0')).join('')
    }
  } catch {
    // 非安全上下文下降级为页内一致指纹；后端把指纹令牌按同一字符串比对。
  }
  let h = 5381
  for (let i = 0; i < text.length; i += 1) h = ((h << 5) + h + text.charCodeAt(i)) | 0
  return `uihash:${(h >>> 0).toString(16)}`
}

function makeVersion(role: 'original' | 'corrected'): VersionState {
  const corrected = role === 'corrected'
  return reactive<VersionState>({
    role,
    title: corrected ? '同号修正版（探测置信足够）' : '原文件（未知魔数，确认迟到）',
    batchId: corrected ? 'FI-WEB-C' : 'FI-WEB-O',
    magicHex: corrected ? 'EFBBBF2C' : 'DEADBEEF',
    declaredFormat: corrected ? 'csv' : '',
    confirmFormat: 'csv-utf8',
    content: corrected ? 'CORRECTED-BYTES-VALUE-9920' : 'ORIGINAL-BYTES-VALUE-7781',
    byteHash: '',
    rowsText: corrected
      ? JSON.stringify([{ rec_id: 'FIX-1', data_value: '42.5', payload_bytes: '2048' }], null, 2)
      : JSON.stringify([{ rec_id: 'ORIG-1', data_value: '11.1', payload_bytes: '1024' }], null, 2),
    deliverNo: corrected ? 'RD-WEB-C' : 'RD-WEB-O',
    receipt: null,
    result: null,
    busy: false,
  }) as VersionState
}

const versions = ref<VersionState[]>([makeVersion('original'), makeVersion('corrected')])

async function refreshHash(version: VersionState): Promise<string> {
  version.byteHash = await hashText(`${version.role}:${version.content}`)
  return version.byteHash
}

function baseBody(version: VersionState): JsonRecord {
  return {
    batch_id: version.batchId,
    file_no: fileNo.value,
    role: version.role === 'original' ? '原件' : '同号修正版',
    operator: operator.value,
    byte_hash: version.byteHash,
  }
}

async function probe(version: VersionState): Promise<void> {
  banner.value = ''
  await refreshHash(version)
  const body: JsonRecord = {
    ...baseBody(version),
    probe_no: `FP-${version.batchId}`,
    magic_hex: version.magicHex,
    declared_format: version.declaredFormat,
    elapsed_ms: 30,
  }
  const result = await probeVersion(body)
  bannerOk.value = Boolean(result.ok)
  banner.value = String(result.message ?? (result.ok ? '探测完成' : '探测未达确认条件'))
  await check(version)
}

async function confirmBytes(version: VersionState): Promise<void> {
  banner.value = ''
  await refreshHash(version)
  const result = await confirmFormatBytes({
    ...baseBody(version),
    confirmation_no: `FC-${version.batchId}`,
    confirmed_format: version.confirmFormat,
    confirm_time: new Date().toISOString(),
    decision: '人工确认',
  })
  bannerOk.value = Boolean(result.ok)
  banner.value = String(result.message ?? '')
  await check(version)
}

async function check(version: VersionState): Promise<void> {
  await refreshHash(version)
  version.receipt = await checkEligibility({ ...baseBody(version) })
}

async function submitRecoveryApply(): Promise<void> {
  banner.value = ''
  const version = versions.value.find((item) => item.role === selectedRole.value) ?? versions.value[0]
  await refreshHash(version)
  const result = await applyRecovery({
    recovery_no: `RC-${fileNo.value}-${selectedRole.value}`,
    ...baseBody(version),
    target_path: targetPath.value,
    apply_time: new Date().toISOString(),
    selected_version: version.role === 'original' ? '原件' : '同号修正版',
  })
  bannerOk.value = Boolean(result.ok)
  banner.value = String(result.message ?? '')
  version.receipt = (result.receipt as EligibilityReceipt) ?? version.receipt
  // 失败时保留原选择（selectedRole 不变），并展开对应版本回执指出缺失证据。
  if (!result.ok && !version.receipt) await check(version)
}

function parseRows(version: VersionState): Record<string, unknown>[] {
  try {
    const parsed = JSON.parse(version.rowsText) as unknown
    if (Array.isArray(parsed)) return parsed as Record<string, unknown>[]
    return [parsed as Record<string, unknown>]
  } catch {
    return []
  }
}

async function dispatch(version: VersionState): Promise<void> {
  version.busy = true
  version.result = null
  try {
    await refreshHash(version)
    const rawLines = parseRows(version)
    const result = await dispatchRecovery({
      ...baseBody(version),
      receipt_no: version.receipt?.回执编号 ?? version.receipt?.receipt_no ?? '',
      raw_lines: rawLines,
      field_defs: [
        { name: 'rec_id', type: 'str' },
        { name: 'data_value', type: 'float' },
        { name: 'payload_bytes', type: 'int' },
      ],
      deliver_no: version.deliverNo,
      decision_id: `PR-${version.batchId}`,
      target_path: targetPath.value,
      output_format: 'parquet',
      deliver_time: new Date().toISOString(),
      decide_time: new Date().toISOString(),
    })
    version.result = result
    bannerOk.value = Boolean(result.ok)
    banner.value = String(result.message ?? '')
    await check(version)
  } finally {
    version.busy = false
  }
}

onMounted(() => {
  void Promise.all(versions.value.map((v) => refreshHash(v).then(() => check(v))))
})
</script>

<style scoped>
.recovery-center { display: flex; flex-direction: column; gap: 16px; }
.bar-panel { background: var(--panel-bg, #fff); border: 1px solid var(--border, #e3e6eb); border-radius: 12px; padding: 16px; }
.recovery-setup { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }
.setup-item { display: flex; flex-direction: column; gap: 6px; font-size: 13px; color: #4b5563; min-width: 180px; }
.setup-item.grow { flex: 1; }
.setup-item input, .setup-item select, .form-grid input, .full-line textarea, .full-line input {
  border: 1px solid #d4d8df; border-radius: 8px; padding: 8px 10px; font-size: 14px; width: 100%;
  box-sizing: border-box; font-family: inherit;
}
.banner { margin: 0; padding: 12px 14px; border-radius: 10px; font-size: 14px; }
.banner.ok { background: #ecfdf3; border: 1px solid #86efac; color: #166534; }
.banner.blocked { background: #fef2f2; border: 1px solid #fca5a5; color: #991b1b; }
.version-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 16px; }
.version-card { display: flex; flex-direction: column; gap: 12px; }
.version-head { display: flex; align-items: center; justify-content: space-between; }
.version-head h3 { margin: 0; font-size: 16px; }
.role-tag { font-size: 12px; background: #eef2ff; color: #3730a3; border-radius: 999px; padding: 3px 10px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.form-grid label, .full-line { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: #6b7280; }
.hash-line { margin: 0; font-size: 12px; color: #6b7280; word-break: break-all; }
.btn-row { display: flex; flex-wrap: wrap; gap: 8px; }
.btn { border: 1px solid #c9ced8; background: #fff; border-radius: 8px; padding: 8px 12px; cursor: pointer; font-size: 13px; }
.btn.primary { background: #2563eb; border-color: #2563eb; color: #fff; }
.btn.primary:disabled { background: #9db8f0; border-color: #9db8f0; cursor: not-allowed; }
.btn.ghost { background: #f8fafc; }
.receipt { border-radius: 10px; padding: 12px; font-size: 13px; line-height: 1.7; }
.receipt p { margin: 4px 0 0; word-break: break-all; }
.receipt-ok { background: #f0fdf4; border: 1px solid #86efac; }
.receipt-blocked { background: #fffbeb; border: 1px solid #fcd34d; }
.missing { color: #b45309; font-weight: 600; }
.dispatch-result { border-top: 1px dashed #d8dde6; padding-top: 10px; font-size: 13px; line-height: 1.7; }
.ok-text { color: #15803d; font-weight: 600; }
.blocked-text { color: #b91c1c; font-weight: 600; }
</style>
