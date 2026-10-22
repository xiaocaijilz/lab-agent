/**
 * 文件相关的"接口封装"：后端 /api/file/* 的接口 = 这里一个函数
 *
 * 本轮只用到上传（个人信息页换头像）；
 * 删除接口 DELETE /api/file/{id} 等以后做"文件管理"功能时再补。
 */

import request from '@/utils/request'

/** 上传文件：POST /api/file/upload。file 是浏览器 File 对象
 *  （el-upload 的自定义上传直接把 options.file 传进来即可）
 *
 * 两个必须注意的点：
 *   1. FormData 的字段名必须叫 file —— 要和后端接口参数 file: UploadFile 对上，
 *      名字不对后端接不到文件，直接 422
 *   2. 不要手动设置 Content-Type：axios 发现请求体是 FormData 时，
 *      会自动带上 multipart/form-data 和它生成的 boundary 分隔符；
 *      手设的话反而会把 boundary 弄丢，后端解析不出文件
 */
export function uploadFile(file) {
  const formData = new FormData()
  formData.append('file', file)
  return request.post('/api/file/upload', formData)
}
