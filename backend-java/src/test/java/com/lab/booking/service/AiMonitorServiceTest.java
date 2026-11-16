package com.lab.booking.service;

import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BusinessException;
import com.lab.booking.dto.response.AiSessionOut;
import com.lab.booking.dto.response.AiTraceOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.mapper.StatsMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.nio.charset.Charset;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * AI trace 下钻服务白盒单测：@TempDir 真实日志文件 + 直接构造（绕开 @Value），
 * 覆盖解析/分类/排序/降级/编码/尾部截取的七个最容易写错的点。
 * 日志行格式取自两侧线上真实样本（ai-8001.log / java-run.log）。
 */
@ExtendWith(MockitoExtension.class)
class AiMonitorServiceTest {

    private static final String TID = "abc123def456";

    @Mock
    private StatsMapper statsMapper;

    @TempDir
    Path tempDir;

    private Path pythonLog;
    private Path javaLog;
    private AiMonitorService service;

    @BeforeEach
    void setUp() {
        pythonLog = tempDir.resolve("ai-8001.log");
        javaLog = tempDir.resolve("java-run.log");
        service = new AiMonitorService(statsMapper, pythonLog.toString(), javaLog.toString(),
                2L * 1024 * 1024);
    }

    @Test
    @DisplayName("会话列表：IPage → PageData，costUsd 与看板同款定价（1M prompt + 2M completion = 0.22 + 2×0.66）")
    void sessionsMapsPageAndFillsCost() {
        Page<AiSessionOut> page = new Page<>(1, 10);
        AiSessionOut row = new AiSessionOut();
        row.setId(42L);
        row.setPromptTokens(1_000_000L);
        row.setCompletionTokens(2_000_000L);
        page.setRecords(List.of(row));
        page.setTotal(1);
        when(statsMapper.aiSessions(any())).thenReturn(page);

        PageData<AiSessionOut> out = service.sessions(1, 10);

        assertThat(out.total()).isEqualTo(1);
        assertThat(out.items()).hasSize(1);
        assertThat(out.items().get(0).getCostUsd()).isEqualTo(0.22 + 2 * 0.66);
    }

    @Test
    @DisplayName("trace 解析：五层分类 + 中文 q/a + 分段指标 + 时间升序（python 无毫秒行排在同时刻 java 行前）")
    void traceParsesAndClassifiesFiveLayers() throws Exception {
        Files.writeString(pythonLog, String.join("\n",
                "2026-11-14 16:50:47 INFO httpx [trace=" + TID + "]: HTTP Request: GET http://127.0.0.1:8000/api/lab/student?page=1 \"HTTP/1.1 200 \"",
                "2026-11-14 16:50:48 INFO app.services.chat [trace=" + TID + "]: usage 调用 用途=工具轮1 prompt=3352 completion=58",
                "2026-11-14 16:50:53 INFO httpx [trace=" + TID + "]: HTTP Request: POST https://api.deepseek.com/v1/chat/completions \"HTTP/1.1 200 OK\"",
                "2026-11-14 16:50:53 INFO app.services.chat [trace=" + TID + "]: usage 汇总 prompt=13373 completion=293 calls=4 rounds=3 hits=8 tool_ok=2 tool_fail=0 ms=8358 rag_ms=2094 tool_ms=2028 llm_ms=4701 q=数字示波器明天上午9点到10点还有剩余吗 a=需要的话请告诉我，我可以直接帮你生成草稿。") + "\n");
        Files.writeString(javaLog,
                "2026-11-14 16:50:50.123 INFO  [" + TID + "] http-nio-8000-exec-1           com.lab.booking.controller.StatsController - 代理 AI 请求\n"
                        + "2026-11-14 16:50:47.999 INFO  [othertrace99] http-nio-8000-exec-1 com.lab.booking.x.Y - 无关行不该出现\n");
        AiSessionOut session = sessionWith(TID);
        when(statsMapper.findAiSessionById(7L)).thenReturn(session);

        AiTraceOut out = service.trace(7L);

        assertThat(out.degradedReason()).isNull();
        assertThat(out.session()).isSameAs(session);
        // 时间升序：47 tool → 48 python → 50.123 java → 53 ledger；无关 trace 行被过滤
        assertThat(out.logs()).extracting(AiTraceOut.AiTraceLogOut::layer)
                .containsExactly("tool", "python", "java", "llm", "ledger");
        assertThat(out.logs()).extracting(AiTraceOut.AiTraceLogOut::source)
                .containsExactly("python", "python", "java", "python", "python");
        assertThat(out.logs().get(2).text()).contains("代理 AI 请求");
        // 账本行指标 + 中文 q/a 取证字段
        AiTraceOut.AiTraceMetricsOut m = out.metrics();
        assertThat(m).isNotNull();
        assertThat(m.promptTokens()).isEqualTo(13373);
        assertThat(m.completionTokens()).isEqualTo(293);
        assertThat(m.calls()).isEqualTo(4);
        assertThat(m.rounds()).isEqualTo(3);
        assertThat(m.hits()).isEqualTo(8);
        assertThat(m.toolOk()).isEqualTo(2);
        assertThat(m.toolFail()).isEqualTo(0);
        assertThat(m.ms()).isEqualTo(8358);
        assertThat(m.ragMs()).isEqualTo(2094);
        assertThat(m.toolMs()).isEqualTo(2028);
        assertThat(m.llmMs()).isEqualTo(4701);
        assertThat(m.question()).contains("数字示波器");
        assertThat(m.answer()).contains("草稿");
    }

    @Test
    @DisplayName("降级 log_not_found：两日志都没有该 trace 的行（重启截断/文件缺失），回 session + 空 logs 不报错")
    void traceDegradesWhenLogsMissing() throws Exception {
        Files.writeString(pythonLog, "2026-11-14 16:50:48 INFO app.services.chat [trace=deadbeef0000]: usage 调用 无关行\n");
        Files.writeString(javaLog, "2026-11-14 16:50:48.001 INFO  [deadbeef0000] http-nio-8000-exec-1 com.lab.booking.x.Y - 无关行\n");
        AiSessionOut session = sessionWith(TID);
        when(statsMapper.findAiSessionById(7L)).thenReturn(session);

        AiTraceOut out = service.trace(7L);

        assertThat(out.degradedReason()).isEqualTo("log_not_found");
        assertThat(out.logs()).isEmpty();
        assertThat(out.metrics()).isNull();
        assertThat(out.session()).isSameAs(session);
    }

    @Test
    @DisplayName("降级 no_trace_id：改造前存量会话不触盘（文件路径不存在也不炸），只回 session")
    void traceDegradesWhenNoTraceId() {
        AiSessionOut session = sessionWith(null);
        when(statsMapper.findAiSessionById(7L)).thenReturn(session);
        // 两个日志路径都不存在——no_trace_id 分支先返回，根本不读文件
        service = new AiMonitorService(statsMapper,
                tempDir.resolve("nope-py.log").toString(),
                tempDir.resolve("nope-java.log").toString(), 2L * 1024 * 1024);

        AiTraceOut out = service.trace(7L);

        assertThat(out.degradedReason()).isEqualTo("no_trace_id");
        assertThat(out.logs()).isEmpty();
        assertThat(out.metrics()).isNull();
        assertThat(out.session()).isSameAs(session);
    }

    @Test
    @DisplayName("会话不存在：404 业务异常（对齐其它详情接口的错误契约）")
    void traceThrows404WhenSessionAbsent() {
        when(statsMapper.findAiSessionById(99L)).thenReturn(null);

        assertThatThrownBy(() -> service.trace(99L))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("AI 会话不存在");
        verify(statsMapper, never()).aiSessions(any());
    }

    @Test
    @DisplayName("尾部截取：文件远超上限时只读尾部，尾部 trace 行命中、头部行不命中")
    void tailReadsOnlyLastBytes() throws Exception {
        // tailMaxBytes=512：头部 3KB 无关行 + 行首半行碎片都读不到，只有尾部 trace 行可见
        String head = "2026-11-14 16:00:00 INFO httpx [trace=111111111111]: 头部无关行\n".repeat(100);
        Files.writeString(pythonLog, head
                + "2026-11-14 16:50:48 INFO app.services.chat [trace=" + TID + "]: usage 调用 用途=工具轮1 prompt=1 completion=1\n");
        service = new AiMonitorService(statsMapper, pythonLog.toString(), javaLog.toString(), 512);
        when(statsMapper.findAiSessionById(7L)).thenReturn(sessionWith(TID));

        AiTraceOut out = service.trace(7L);

        assertThat(out.logs()).hasSize(1);
        assertThat(out.logs().get(0).text()).contains("usage 调用");
        assertThat(out.logs().get(0).raw()).contains(TID);
    }

    @Test
    @DisplayName("GBK 解码兜底：日志文件是 GBK 编码（Windows 老控制台）也能解析出中文消息")
    void decodesGbkFallback() throws Exception {
        String line = "2026-11-14 16:50:48 INFO app.services.chat [trace=" + TID + "]: usage 调用 用途=工具轮1 提示=正常\n";
        Files.write(pythonLog, line.getBytes(Charset.forName("GBK")));
        when(statsMapper.findAiSessionById(7L)).thenReturn(sessionWith(TID));

        AiTraceOut out = service.trace(7L);

        assertThat(out.logs()).hasSize(1);
        assertThat(out.logs().get(0).text()).contains("用途=工具轮1");
        assertThat(out.logs().get(0).raw()).contains(TID);
    }

    @Test
    @DisplayName("解析失败不丢行：格式不认识的 trace 行按 other 层原样回显（time=null 排尾）")
    void unparsableLinesKeptAsOther() throws Exception {
        Files.writeString(pythonLog, "完全看不懂的一行但含 " + TID + " 的内容\n"
                + "2026-11-14 16:50:48 INFO app.services.chat [trace=" + TID + "]: usage 调用 用途=工具轮1 prompt=1 completion=1\n");
        when(statsMapper.findAiSessionById(7L)).thenReturn(sessionWith(TID));

        AiTraceOut out = service.trace(7L);

        assertThat(out.logs()).hasSize(2);
        assertThat(out.logs().get(0).layer()).isEqualTo("python");   // 可解析行在前
        assertThat(out.logs().get(1).layer()).isEqualTo("other");    // 失败行排尾不丢
        assertThat(out.logs().get(1).time()).isNull();
        assertThat(out.logs().get(1).text()).contains("完全看不懂");
    }

    @Test
    @DisplayName("混合编码逐行解码：GBK 行与 UTF-8 行共存时各行按自己的编码还原（整块解码二选一必乱一边，上线当天实测踩坑）")
    void decodesMixedEncodingPerLine() throws Exception {
        // 一根 GBK 历史行（误配编码实例所写）+ 两根 UTF-8 行（含账本中文）
        String gbkLine = "2026-11-15 10:37:43 INFO app.knowledge.sync [trace=111111111111]: RAG: 索引无变化，跳过重建\n";
        String utf8Lines = "2026-11-15 10:48:24 INFO app.services.chat [trace=" + TID + "]: usage 调用 用途=工具轮1 prompt=1 completion=1\n"
                + "2026-11-15 10:48:25 INFO app.services.chat [trace=" + TID + "]: usage 汇总 prompt=2 completion=2 calls=1 rounds=0 hits=1 tool_ok=0 tool_fail=0 ms=100 rag_ms=50 tool_ms=0 llm_ms=60 q=明天能约实验室吗 a=可以\n";
        Files.write(pythonLog, gbkLine.getBytes(Charset.forName("GBK")));
        Files.write(pythonLog, utf8Lines.getBytes(java.nio.charset.StandardCharsets.UTF_8),
                java.nio.file.StandardOpenOption.APPEND);
        when(statsMapper.findAiSessionById(7L)).thenReturn(sessionWith(TID));

        AiTraceOut out = service.trace(7L);

        // 账本行按 UTF-8 正确还原（整块 GBK 回退会把它弄成乱码导致分类失效、metrics 为 null）
        assertThat(out.metrics()).isNotNull();
        assertThat(out.metrics().question()).isEqualTo("明天能约实验室吗");
        assertThat(out.metrics().answer()).isEqualTo("可以");
        assertThat(out.logs()).extracting(AiTraceOut.AiTraceLogOut::layer)
                .containsExactly("python", "ledger");
    }

    /** 构造带 traceId 的会话行（其余字段留给其它用例关注） */
    private AiSessionOut sessionWith(String traceId) {
        AiSessionOut s = new AiSessionOut();
        s.setId(7L);
        s.setTraceId(traceId);
        return s;
    }
}
