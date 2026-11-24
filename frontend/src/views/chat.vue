<template>
  <!-- 聊天页整体：占满 el-main 的高度（flex column），白底卡片样式和其他页面统一 -->
  <div class="chat-page">
    <!-- 顶部栏：标题 + 清空对话（没消息时禁用，避免点了个寂寞） -->
    <div class="chat-header">
      <div class="chat-title">
        <span class="title-bar"></span>
        <span>AI 助手</span>
      </div>
      <el-button :disabled="messages.length === 0 || streaming" @click="clearHistory">
        清空对话
      </el-button>
    </div>

    <!-- 消息区：占满剩余高度，超出滚动；空态用 el-empty 引导提问 -->
    <div ref="bodyRef" class="chat-body">
      <el-empty v-if="messages.length === 0" description="我是智能实验室预约助手，可以问我预约流程等问题" />
      <div v-for="(msg, i) in messages" :key="i" class="msg-row" :class="msg.role === 'user' ? 'is-user' : 'is-assistant'">
        <!-- ④ 系统记录（确认框的操作结果回传）：不渲染成对话气泡，
             居中灰字一行带过——它不是模型说的话，是流程状态 -->
        <div v-if="msg.systemNote" class="sys-note">{{ msg.content }}</div>
        <template v-else>
          <!-- 头像在 DOM 里统一放气泡前面，视觉位置由 CSS 决定：
               助手行正常排列 → 头像在气泡左边；
               用户行 row-reverse 倒序 → 头像被推到最右边（提问者头像在提问的右边）。
               用户绿色 UserFilled、助手蓝色 ChatDotRound，一眼分清谁在说话 -->
          <el-avatar :size="32" :icon="msg.role === 'user' ? UserFilled : ChatDotRound" class="msg-avatar" :class="msg.role" />
          <!-- msg-main 包住气泡 + 来源行：来源必须贴在气泡下方而不是旁边，
               所以包一列；宽度约束从气泡挪到这里，气泡自然占满这一列 -->
          <div class="msg-main">
            <!-- 气泡：用户整块靠右蓝底白字，助手靠左白底深字；
                 pre-line 保留换行（回答里常有多行）；错误消息加红色左边框提示 -->
            <div class="bubble" :class="{ 'is-error': msg.error }">{{ msg.content }}<span v-if="msg.streaming" class="cursor">▍</span></div>
            <!-- ㉗ RAG 来源：sources 事件带下来的命中文档标题，让回答有依据可查。
                 默认折叠成一行"参考来源 · N"，点击展开完整标题（不占版面） -->
            <div v-if="msg.sources && msg.sources.length" class="msg-sources">
              <button class="sources-toggle" @click="msg.sourcesOpen = !msg.sourcesOpen">
                {{ msg.sourcesOpen ? '收起来源' : `参考来源 · ${msg.sources.length}` }}
              </button>
              <div v-if="msg.sourcesOpen" class="sources-list">{{ msg.sources.join(' · ') }}</div>
            </div>
          </div>
        </template>
      </div>
    </div>

    <!-- ⑤ 工具调用状态行：收到 SSE tool 事件时显示，done/error/stop 后清除 -->
    <div v-if="toolStatus" class="tool-status">
      <el-icon class="is-loading"><Loading /></el-icon>
      <span>{{ toolStatus }}</span>
    </div>

    <!-- 底部输入区：多行输入 + 发送按钮；生成中按钮变"停止"，输入框禁用防乱序 -->
    <div class="chat-input">
      <el-input
        v-model="input"
        type="textarea"
        :rows="3"
        resize="none"
        maxlength="1000"
        :disabled="streaming"
        placeholder="问我预约流程等问题，Enter 发送，Shift+Enter 换行"
        @keydown.enter.exact.prevent="send"
      />
      <el-button
        v-if="!streaming"
        type="primary"
        :disabled="!input.trim()"
        style="height: 100%"
        @click="send"
      >
        发送
      </el-button>
      <el-button v-else type="danger" style="height: 100%" @click="stop">停止</el-button>
    </div>
  </div>
</template>

<script setup>
import { h, nextTick, onMounted, ref, watch } from 'vue'
import { ChatDotRound, Loading, UserFilled } from '@element-plus/icons-vue'
import { ElMessageBox } from 'element-plus'
import { streamChat } from '@/api/chat'
import { createBooking } from '@/api/booking'
import { getUserInfo } from '@/utils/auth'

// ============ 状态 ============

// 消息列表：{ role: 'user'|'assistant', content, streaming?, error? }
// streaming = 正在逐字生成中（气泡尾部画一个闪烁光标）；error = 这条回答出错了（红框提示）
const messages = ref([])
const input = ref('')
const streaming = ref(false)
const bodyRef = ref() // 消息区 DOM：用来"自动滚到底"

// 停止生成的开关：每次发送新建一个，点"停止"时 abort 掉本次请求
let abortController = null

// ⑤ 工具调用状态：SSE tool 事件期间在输入框上方显示一行进度提示，
// 让用户看到"AI 正在查实时预约数据"而不是干等
const toolStatus = ref('')
const TOOL_LABELS = {
  check_availability: '正在查询实时预约情况…',
  list_labs: '正在查询实验室列表…',
  list_equipment: '正在查询设备信息…',
  draft_booking: '正在准备预约信息…',
}

// ============ 历史记录（localStorage） ============

// 键名按用户 id 区分（用户隔离）：同一浏览器换账号登录时各看各的历史，
// B 登录不会读到 A 的聊天记录、更不会把 A 的记录当上下文发给后端。
// 键名独立于 auth.js 的 token/user，只管聊天历史；最多存 30 条（15 轮）
const HISTORY_KEY = () => `chat_history_${getUserInfo()?.id ?? 'guest'}`
const HISTORY_MAX = 30
// 发给后端的历史条数：比后端 schema 的 20 条上限少 1，留位置给本次新问题
const SEND_HISTORY = 19

/** 把消息列表里"值得留"的挑出来存盘：正在生成中 / 出错的消息都不落盘。
 *  systemNote 标记一起存：刷新后系统记录仍渲染成居中灰字，不会变回气泡 */
function saveHistory() {
  const clean = messages.value
    .filter((m) => !m.streaming && !m.error && m.content)
    .map(({ role, content, systemNote }) => ({ role, content, systemNote }))
  // 超了上限裁掉最旧的：聊得越长越不能无限占 localStorage
  localStorage.setItem(HISTORY_KEY(), JSON.stringify(clean.slice(-HISTORY_MAX)))
}

onMounted(() => {
  // 刷新页面后还原上次的对话；解析失败（脏数据）就当作没有历史
  try {
    const raw = localStorage.getItem(HISTORY_KEY())
    if (raw) messages.value = JSON.parse(raw)
  } catch {
    localStorage.removeItem(HISTORY_KEY())
  }
})

// deep 监听：每次消息变化（发问、流式增量、停止）都自动存盘，不用每个地方手动调
watch(messages, saveHistory, { deep: true })

// ============ 发送 / 停止 ============

/** 滚动到底：收到每一块增量后都滚一次，让新内容始终在视野里 */
function scrollToBottom() {
  nextTick(() => {
    if (bodyRef.value) bodyRef.value.scrollTop = bodyRef.value.scrollHeight
  })
}

/** 发送：把新问题追进列表，再带上最近的历史一起发给后端 */
async function send() {
  const text = input.value.trim()
  if (!text || streaming.value) return
  input.value = ''

  // 历史只取"干净"的最近 19 条（正在生成中/出错的、空的都剔除），
  // 加上本条新问题正好 20 条，和后端 schema 上限对齐，不会触发 422
  const history = messages.value
    .filter((m) => !m.streaming && !m.error && m.content)
    .slice(-SEND_HISTORY)
    .map(({ role, content }) => ({ role, content }))

  messages.value.push({ role: 'user', content: text })
  scrollToBottom()
  await runStream([...history, { role: 'user', content: text }])
}

/** 一次流式请求的公共逻辑：占位气泡 → streamChat → 各回调更新界面。
 *  send（用户提问）和 followUp（确认框结果回传）共用。 */
async function runStream(history) {
  // 界面先放一个空的助手占位（回答逐字填进去）
  messages.value.push({ role: 'assistant', content: '', streaming: true })
  streaming.value = true
  scrollToBottom()

  const placeholder = messages.value[messages.value.length - 1]
  abortController = new AbortController()
  await streamChat(history, {
    signal: abortController.signal,
    onDelta: (delta) => {
      placeholder.content += delta
      scrollToBottom()
    },
    // ⑤ 工具调用进度：start 显示"正在查询…"，done 清掉状态行
    onTool: (evt) => {
      toolStatus.value = evt.status === 'start'
        ? (TOOL_LABELS[evt.name] || '正在查询实时数据…')
        : ''
    },
    // ④ 预约草稿：弹确认框（用户确认才真正提交，写库不经过模型）
    onConfirmBooking: (payload) => handleConfirmBooking(payload),
    // ㉗ RAG 来源：挂到当前这条助手消息上，气泡下方渲染"参考：…"
    onSources: (titles) => {
      placeholder.sources = titles
    },
    onDone: () => {
      placeholder.streaming = false
      streaming.value = false
      toolStatus.value = ''
    },
    onError: (message) => {
      // 已有部分内容时把错误提示追加成一行（保留半截回答）；否则整条就是提示
      placeholder.content = placeholder.content
        ? `${placeholder.content}\n\n⚠ ${message}`
        : `⚠ ${message}`
      placeholder.streaming = false
      placeholder.error = true
      streaming.value = false
      toolStatus.value = ''
    },
  })
}

/** ④ 确认框：模型起草的预约在这里人工确认——写库只发生在点"确认"之后。
 *  结果无论成功/失败/取消都以"（系统：…）"消息回传给模型收尾。 */
function handleConfirmBooking(payload) {
  const desc = []
  desc.push(`实验室：${payload.lab_name || payload.lab_id}`)
  // 容量最大/最小类诉求的核对依据：确认框直接显示容纳人数（tools.py
  // draft_booking 会从实验室列表补查 capacity 带进 payload）
  if (payload.lab_capacity != null) desc.push(`容纳人数：${payload.lab_capacity} 人`)
  if (payload.equipment_name) desc.push(`设备：${payload.equipment_name}`)
  desc.push(`日期：${payload.book_date}`)
  desc.push(`时段：${payload.start_time} - ${payload.end_time}`)
  if (payload.remark) desc.push(`备注：${payload.remark}`)

  const message = h('div', { style: 'line-height: 1.8' }, [
    h('div', 'AI 已为你起草以下预约，确认后才会真正提交：'),
    h('div', { style: 'margin-top: 8px; color: #606266' }, desc.map((d) => h('div', d))),
    // ⑩·续7 A05 加固：模型丢弃用户提到的其他对象时，假设说明醒目展示
    // （"你提到了 A 和 B，本草稿只包含 A"）——静默丢失变可见披露
    payload.assumption_note
      ? h('div', { style: 'margin-top: 8px; color: #e6a23c; font-weight: 600' },
          `注意：${payload.assumption_note}`)
      : null,
    payload.precheck?.available
      ? h('div', { style: 'margin-top: 8px; color: #67c23a' }, '预检：当前可预约 ✓')
      : null,
  ])
  ElMessageBox.confirm(message, '确认预约', {
    confirmButtonText: '确认提交',
    cancelButtonText: '再想想',
    type: 'info',
  })
    .then(async () => {
      const body = {
        lab_id: payload.lab_id,
        equipment_id: payload.equipment_id ?? null,
        book_date: payload.book_date,
        start_time: payload.start_time,
        end_time: payload.end_time,
        remark: payload.remark || null,
      }
      try {
        const res = await createBooking(body)
        await followUp(`（系统：用户已在确认框点击确认，预约创建成功，ID ${res?.data?.id ?? '未知'}）`)
      } catch (e) {
        // request.js 拦截器已弹过具体失败原因，这里只把原因回传给模型收尾
        const msg = e?.response?.data?.message || '提交失败'
        await followUp(`（系统：用户已在确认框点击确认，但预约提交失败：${msg}）`)
      }
    })
    .catch(() => {
      // 点"取消"或关闭弹窗：什么都不提交，把结果告诉模型让它换方案
      followUp('（系统：用户在确认框点击了取消，未提交任何预约）')
    })
}

/** 确认框结果回传：结果作为系统记录追加进对话，再发一次对话让模型收尾。
 *  后端保持无状态——确认框停多久都不占服务端连接，结果以新消息回来。 */
async function followUp(note) {
  if (streaming.value) return
  messages.value.push({ role: 'assistant', content: note, systemNote: true })
  const history = messages.value
    .filter((m) => !m.streaming && !m.error && m.content)
    .slice(-SEND_HISTORY)
    .map(({ role, content }) => ({ role, content }))
  scrollToBottom()
  await runStream(history)
}

/** 停止生成：abort 掉本次请求；半截回答保留，一个字都没收到就删掉占位 */
function stop() {
  abortController?.abort()
  const last = messages.value[messages.value.length - 1]
  if (last?.streaming) {
    last.streaming = false
    if (!last.content) messages.value.pop()
  }
  streaming.value = false
  toolStatus.value = ''
}

/** 清空对话：确认框防误点（和历史删除一样不可恢复） */
function clearHistory() {
  ElMessageBox.confirm('确定清空所有对话记录吗？', '提示', { type: 'warning' })
    .then(() => {
      messages.value = []
      localStorage.removeItem(HISTORY_KEY)
      toolStatus.value = ''
    })
    .catch(() => {}) // 点"取消"什么都不做（confirm 拒绝会进这里，必须接住）
}
</script>

<style scoped>
/* 整页卡片：高度撑满 el-main（100%），内部 flex column 把消息区撑到占满剩余空间；
   背景是实验室照片 + 半透明白蓝蒙层（两层背景叠加）——
   照片提供"实验室氛围"，蒙层把文字对比度拉回来，不抢对话内容 */
.chat-page {
  box-sizing: border-box;
  height: 100%;
  display: flex;
  flex-direction: column;
  padding: 16px 24px 24px;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
  background:
    linear-gradient(rgba(242, 247, 252, 0.88), rgba(242, 247, 252, 0.88)),
    url('@/assets/chat-bg.jpg') center / cover no-repeat;
}

/* 顶部栏：标题（小竖条 + 文字，同 profile.vue 标题样式）+ 右侧清空按钮 */
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 12px;
  border-bottom: 1px solid #e4e7ed;
  margin-bottom: 12px;
}
.chat-title {
  display: flex;
  align-items: center;
}
.title-bar {
  width: 4px;
  height: 18px;
  background-color: #c0c4cc;
  border-radius: 2px;
  margin-right: 8px;
}
.chat-title span:last-child {
  font-size: 20px;
  font-weight: bold;
  color: #303133;
}

/* 消息区：flex:1 占满剩余高度，超高滚动（滚动条细一点更像聊天窗口） */
.chat-body {
  flex: 1;
  overflow-y: auto;
  padding: 8px 4px;
  min-height: 0;
}
.chat-body::-webkit-scrollbar {
  width: 6px;
}
.chat-body::-webkit-scrollbar-thumb {
  background-color: #dcdfe6;
  border-radius: 3px;
}

/* 单条消息：DOM 顺序是 [头像, 气泡]。
   助手行正常排列 → 头像在气泡左边；
   用户行 row-reverse → 头像被推到行最右、气泡在它左边（提问者头像在提问的右边）。
   两种情况下头像和气泡之间的间距，都是头像朝向气泡的那一侧 */
.msg-row {
  display: flex;
  align-items: flex-start;
  margin-bottom: 16px;
}
.msg-row.is-user {
  flex-direction: row-reverse;
}
.msg-avatar {
  flex-shrink: 0;
}
.msg-row.is-assistant .msg-avatar {
  margin-right: 6px;
}
.msg-row.is-user .msg-avatar {
  margin-left: 6px;
}
/* 头像配色：用户绿色（UserFilled 人形）、助手蓝色（ChatDotRound 对话气泡），一眼分清谁在说话 */
.msg-avatar.user {
  background-color: #67c23a;
}
.msg-avatar.assistant {
  background-color: #409eff;
}

/* 气泡所在列：宽度约束（70%）在这里，气泡与来源行共享这一列 */
.msg-main {
  max-width: 70%;
  display: flex;
  flex-direction: column;
}
/* 气泡：文字换行保留；用户蓝底白字、助手白底深字。
   助手气泡用白底 + 细边框：背景已经不是纯白，纯灰底会发闷，白底带点阴影更透气 */
.bubble {
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 14px;
  line-height: 1.6;
  word-break: break-word;
  white-space: pre-line;
}
.msg-row.is-assistant .bubble {
  background-color: #fff;
  color: #303133;
  border: 1px solid #e4e7ed;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
}
.msg-row.is-user .bubble {
  background-color: #409eff;
  color: #fff;
  box-shadow: 0 1px 4px rgba(64, 158, 255, 0.35);
}
/* 出错的回答：红字 + 红色左边框，一眼看出这条没成功 */
.bubble.is-error {
  color: #f56c6c;
  border-left: 3px solid #f56c6c;
}

/* 生成中的闪烁光标：跟在当前文字尾部 */
.cursor {
  animation: blink 1s step-start infinite;
}
@keyframes blink {
  50% {
    opacity: 0;
  }
}

/* 底部输入区：输入框占满，按钮贴右，行高一致 */
.chat-input {
  display: flex;
  gap: 12px;
  align-items: stretch;
  margin-top: 8px;
}
.chat-input .el-textarea {
  flex: 1;
}

/* ⑤ 工具调用状态行：输入框上方的灰色小字 + 旋转加载图标，不抢对话内容 */
.tool-status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #909399;
  padding: 0 4px 8px;
}

/* ㉗ RAG 来源行：气泡下方的灰色小字，回答依据可查；默认折叠一行，点击展开 */
.msg-sources {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
  padding: 0 2px;
  word-break: break-word;
}

.sources-toggle {
  border: none;
  background: none;
  color: #909399;
  font-size: 12px;
  padding: 0;
  cursor: pointer;
  line-height: 1.6;
}

.sources-toggle:hover {
  color: #409eff;
}

.sources-list {
  margin-top: 2px;
}

/* ④ 系统记录（确认框操作结果）：整行居中灰色小字，明显区别于对话气泡 */
.sys-note {
  width: 100%;
  text-align: center;
  font-size: 12px;
  color: #909399;
  padding: 2px 0;
}
</style>
