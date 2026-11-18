# ⑰ 部署工程化：前端镜像（nginx 静态服务 + API 反代）
#
# 为什么不在容器里跑 node 构建：容器内 npm ci 实测踩了两个坑——慢代理下
# npm 报 "Exit handler never called" 且静默丢包（vite 没装上还 exit 0）；
# 宿主机 npm ci/build 秒级完成。dist 由宿主机/CI 产出（前置：npm run build），
# 与 java 的"COPY jar"同一取舍：构建环境网络受限时的务实选择。
FROM nginx:1.27-alpine
# 前置条件：宿主机先 npm run build（dist 不存在时 docker build 会明确报错）
COPY dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
