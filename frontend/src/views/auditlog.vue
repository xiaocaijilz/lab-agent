<template>
  <!-- 整页白卡片：和用户管理页同一套样式（白底 + 灰边框 + 淡阴影）。
       操作日志是只读页：没有"新增/编辑/删除"任何写按钮——
       数据只能由后端 AuditLogAspect 切面异步写入，管理端只能查 -->
  <div
    style="
      box-sizing: border-box;
      padding: 24px 32px 32px;
      background-color: #fff;
      border: 1px solid #e4e7ed;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
    "
  >
    <!-- 标题行：和用户管理页同款（灰竖条 + 加粗标题 + 底部横线） -->
    <div
      style="
        display: flex;
        align-items: center;
        padding-bottom: 16px;
        border-bottom: 1px solid #e4e7ed;
        margin-bottom: 24px;
      "
    >
      <span
        style="
          width: 4px;
          height: 18px;
          background-color: #c0c4cc;
          border-radius: 2px;
          margin-right: 8px;
        "
      ></span>
      <span style="font-size: 20px; font-weight: bold; color: #303133">操作日志</span>
      <!-- 灰色小字说明：这是审计留痕，管理员敏感操作（审核预约/改实验室/改设备/改用户）
           会在这里留下记录；详情里的密码等敏感字段已被后端脱敏成 *** -->
      <span style="margin-left: 12px; font-size: 12px; color: #909399">
        管理员敏感操作留痕：审核预约 / 实验室、设备、用户的新增、编辑、删除
      </span>
    </div>

    <!-- 过滤栏：关键词模糊匹配操作人/模块/动作（后端三字段 LIKE 处理）；
         "结果"下拉筛选 success 字段：1=成功 0=失败。
         回车 = 点"搜索"（和用户管理页同款交互） -->
    <div style="display: flex; align-items: center; margin-bottom: 16px">
      <el-input
        v-model="keyword"
        placeholder="输入操作人/模块/动作搜索"
        clearable
        style="width: 320px; margin-right: 12px"
        @keyup.enter="handleSearch"
      />
      <!-- successFilter 用 null 表示"全部"（不发参数）；换成 1/0 时才发给后端。
           前端值是数字（和后端 TINYINT 对应），选项标签是中文 -->
      <el-select
        v-model="successFilter"
        placeholder="结果"
        clearable
        style="width: 110px; margin-right: 12px"
      >
        <el-option label="成功" :value="1" />
        <el-option label="失败" :value="0" />
      </el-select>
      <el-button type="primary" :icon="Search" @click="handleSearch">搜索</el-button>
      <el-button :icon="RefreshLeft" @click="handleReset">重置</el-button>
    </div>

    <!-- 日志表格：v-loading 在请求期间盖转圈遮罩；
         空数据时 Element Plus 自动显示"暂无数据"占位（zh-cn 语言包） -->
    <el-table v-loading="loading" :data="list" style="width: 100%">
      <!-- 操作时间：后端给的是 "2026-11-05T12:34:56" 这种 ISO 串，
           用字符串切一刀换成 "2026-11-05 12:34:56"（和用户管理页同一个 formatTime 写法） -->
      <el-table-column label="操作时间" width="170">
        <template #default="{ row }">
          {{ formatTime(row.create_time) }}
        </template>
      </el-table-column>
      <!-- 操作人：后端存的是姓名快照（user_name）——用户之后被删除/改名，
           日志仍保留操作那一刻的姓名，可追责到人 -->
      <el-table-column prop="user_name" label="操作人" width="110" />
      <el-table-column prop="module" label="模块" width="110" />
      <el-table-column prop="action" label="操作" width="90" />
      <!-- 详情：参数 JSON 串（name=value 格式，密码已脱敏为 ***），可能很长——
           超宽省略 + 悬停 tooltip 看全文（show-overflow-tooltip） -->
      <el-table-column prop="detail" label="详情" min-width="300" show-overflow-tooltip />
      <!-- 结果：1=成功 0=失败，绿/红 tag 一目了然 -->
      <el-table-column label="结果" width="80" align="center">
        <template #default="{ row }">
          <el-tag :type="row.success === 1 ? 'success' : 'danger'">
            {{ row.success === 1 ? '成功' : '失败' }}
          </el-tag>
        </template>
      </el-table-column>
      <!-- 失败原因：只有失败行才有（成功行 error_msg 为 null，显示"——"）。
           超宽省略 + tooltip 看全文——BusinessException 的中文文案可能不短 -->
      <el-table-column label="失败原因" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.error_msg || '——' }}
        </template>
      </el-table-column>
      <!-- IP：操作来源（后端取 request.getRemoteAddr()，本机部署就是 127.0.0.1） -->
      <el-table-column prop="ip" label="IP" width="130" />
    </el-table>

    <!-- 分页：和用户管理页同一套（v-model 双向绑定 + size-change/current-change 事件，
         触发时机已避开"重复请求"坑，见 handleSizeChange 注释） -->
    <div style="display: flex; justify-content: flex-end; margin-top: 16px">
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :page-sizes="[10, 20, 50]"
        :total="total"
        layout="total, sizes, prev, pager, next"
        background
        @size-change="handleSizeChange"
        @current-change="handleCurrentChange"
      />
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { RefreshLeft, Search } from '@element-plus/icons-vue'
import { getAuditLogList } from '@/api/audit'

// 列表三件套：当前页数据 / 总条数（分页组件靠它算页码）/ 加载状态
const list = ref([])
const total = ref(0)
const loading = ref(false)

// 查询条件：页码 / 每页条数 / 关键词 / 结果筛选。
// 本页变量保持 camelCase（前端约定），发送时手动转成后端的 snake_case
const page = ref(1)
const pageSize = ref(10)
const keyword = ref('')
// null = 全部（clearable 清空后也是 null）：不发 success 参数，后端按"不筛选"处理；
// 1 = 只看成功、0 = 只看失败
const successFilter = ref(null)

/** 后端时间格式 "2026-11-05T12:34:56" → 页面显示 "2026-11-05 12:34:56"
 *  前 19 位正好到秒，把中间的 T 换成空格即可（和用户管理页同款，不引入 dayjs） */
function formatTime(value) {
  return String(value || '').slice(0, 19).replace('T', ' ')
}

/** 拉列表：把当前查询条件发给后端。
 *  success 为 null 时显式传 undefined——axios 序列化 params 时会跳过 undefined 的
 *  键（传 null 会发出 success= 空串，撞后端的 @Min(0) 校验） */
async function loadList() {
  loading.value = true
  try {
    const res = await getAuditLogList({
      page: page.value,
      page_size: pageSize.value, // 字段名转 snake_case，和后端 Query(page_size) 对齐
      keyword: keyword.value,
      success: successFilter.value ?? undefined
    })
    list.value = res.data.items
    total.value = res.data.total
  } catch {
    // 失败（401/403/网络错误等）：响应拦截器已经统一弹过提示，这里只接住错误
  } finally {
    loading.value = false
  }
}

/** 搜索：回到第一页再查（否则停在旧页码，可能查出来的是一页空白） */
function handleSearch() {
  page.value = 1
  loadList()
}

/** 重置：清空关键词和结果筛选 + 回到第一页，等价于"查全部" */
function handleReset() {
  keyword.value = ''
  successFilter.value = null
  page.value = 1
  loadList()
}

/** 每页条数变化：回到第一页再查。
 *  必须显式把 page 置 1：Element Plus 只保证"当前页超过新页数时自动改小"，
 *  不会自动回到第一页。这里置 1 发生在 size-change 事件处理过程中（Vue 事件
 *  同步执行，props 立刻更新），组件随后的"页码纠偏"看到的就是 1，不会再触发
 *  current-change——因此整个操作只发一次请求，不会重复拉取 */
function handleSizeChange() {
  page.value = 1
  loadList()
}

/** 页码变化：v-model 已把 page 更新成新页码，直接按它拉数据即可 */
function handleCurrentChange() {
  loadList()
}

// 进页面先拉第一页
onMounted(loadList)
</script>
