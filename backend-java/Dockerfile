# ⑰ 部署工程化：Java 后端镜像
#
# 为什么不用"maven 多阶段构建"：国内网络下构建容器里的 Maven Central 实测
# 只有 14-21 kB/s（宿主机 1.6 MB/s），依赖树几百 MB 会拖到小时级——jar 改为
# 宿主机/CI 构建（mvn package 已跑 JUnit 114/114）后直接 COPY 进镜像。
# 面试讲"多阶段构建"时这本身就是取舍案例：构建环境网络受限时的务实选择。
FROM eclipse-temurin:21-jre
# curl 供 compose healthcheck（GET /api/health）
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# 前置条件：宿主机先 mvn package（jar 不存在时 docker build 会明确报错）
COPY target/backend-java-0.1.0.jar app.jar
EXPOSE 8000
# 日志 tee 到 /logs/java-run.log：trace 下钻（㉙）读的就是这个文件，
# 同时 stdout 进 docker logs（tee 透传，两条观测路径都在）
ENTRYPOINT ["sh", "-c", "exec java -jar app.jar 2>&1 | tee -a /logs/java-run.log"]
