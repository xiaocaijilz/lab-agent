import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    vue(),
    vueDevTools(),
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  // 开发代理：前端 5173、后端 8000 端口不同，本来算跨域，要么后端配 CORS、
  // 要么前端把请求转过去。这里用后一种：vite 把下面两个前缀的请求
  // 原样转发给 8000 的后端，浏览器看到的始终是"同源"，跨域问题根本不会出现。
  //   /api     → 所有接口请求（axios 里 baseURL 就不写 8000 了，见 utils/request.js）
  //   /uploads → 上传的文件（头像 src 直接写 /uploads/xxx 就能显示图片，
  //              不用在代码里拼后端地址）
  //   /ws      → ⑲ WebSocket 通知通道（审核结果实时推送）。ws: true 是必须的：
  //              http-proxy 只在显式声明时监听 upgrade 事件，不写的话 WS 握手
  //              会打不穿代理（浏览器表现为连接建立失败）。
  // 注意：改这个文件 vite 会自动重启 dev server（改业务代码才是热更新），
  // 重启要几秒，这期间页面会短暂打不开
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        // changeOrigin：把转发请求的 Host 头改成目标地址，后端按域名判断时不会认错
        changeOrigin: true,
      },
      '/uploads': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        ws: true,
      },
    },
  },
})
