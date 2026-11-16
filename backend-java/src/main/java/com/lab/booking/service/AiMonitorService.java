package com.lab.booking.service;

import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BusinessException;
import com.lab.booking.dto.response.AiSessionOut;
import com.lab.booking.dto.response.AiTraceOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.mapper.StatsMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.Charset;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * AI 会话 trace 下钻（轻量可观测性，不引 Langfuse）：ai_usage 一行会话 + 五层
 * trace_id 贯穿两侧日志——按 trace_id 读 Java/Python 日志尾部 grep，还原
 * "Java 代理 → Python AI → DeepSeek LLM → Java 工具接口 → 账本"完整链路。
 *
 * 设计红线（可观测性绝不能拖垮主流程）：
 * 1. 只读日志文件尾部（tailMaxBytes），不 grep 全文件；
 * 2. 日志缺失/截断/编码异常全部优雅降级为 degraded_reason，绝不 500；
 * 3. 行解析失败不丢行：time=null 排尾、layer=other、raw 原样回显；
 * 4. 本服务无任何写路径，纯只读。
 */
@Service
public class AiMonitorService {

    private static final Logger log = LoggerFactory.getLogger(AiMonitorService.class);

    /** Java logback console 行：%d{yyyy-MM-dd HH:mm:ss.SSS} %-5level [trace] %-30.30thread %-40.40logger{39} - %msg。
     *  线程/logger 两侧都有 %-N 左对齐补齐空格（实测线程名后最多 12 个空格），
     *  分隔一律用 \\s+ 而不是单空格——单空格只匹配手写的测试行，真实行全解析失败 */
    private static final Pattern JAVA_LINE = Pattern.compile(
            "^(\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}\\.\\d{3}) \\S+\\s+\\[([^\\]]*)\\] \\S+\\s+(\\S+)\\s+- (.*)$");

    /** Python logging 行：2026-11-14 16:50:48 INFO app.services.chat [trace=xxx]: 消息 */
    private static final Pattern PY_LINE = Pattern.compile(
            "^(\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}) (\\S+) (\\S+) \\[trace=([^\\]]+)\\]:? ?(.*)$");

    /** ⑨ 账本行：UsageAcc.summary() 的精确格式（按真实格式解析而非计划初稿——
     *  实际含 calls/rounds/hits/tool_ok/tool_fail）。尾部 q/a 取证字段不进正则：
     *  `(?: q=(.*))?` 贪婪匹配整体成功后不回溯，q 会把 " a=" 一起吞掉（实测踩坑），
     *  故只捕获尾部原文，用 lastIndexOf(" a=") 确定性切分——q 含 " a=" 时切在
     *  最后一个（正确），仅 a 含 " a=" 的极端场景会截断 a（best-effort 可接受）。 */
    private static final Pattern LEDGER = Pattern.compile(
            "usage 汇总 prompt=(\\d+) completion=(\\d+) calls=(\\d+) rounds=(\\d+) hits=(\\d+) "
                    + "tool_ok=(\\d+) tool_fail=(\\d+) ms=(\\d+) rag_ms=(\\d+) tool_ms=(\\d+) llm_ms=(\\d+)(.*)$");

    private static final String LAYER_JAVA = "java";
    private static final String LAYER_PYTHON = "python";
    private static final String LAYER_LLM = "llm";
    private static final String LAYER_TOOL = "tool";
    private static final String LAYER_LEDGER = "ledger";
    private static final String LAYER_OTHER = "other";

    /** 日志尾部读取上限：会话行几百字节，2MB 足够覆盖一场会话且秒级返回 */
    private static final long DEFAULT_TAIL_MAX_BYTES = 2L * 1024 * 1024;

    private final StatsMapper statsMapper;
    private final Path pythonLog;
    private final Path javaLog;
    private final long tailMaxBytes;

    public AiMonitorService(StatsMapper statsMapper,
                            @Value("${app.ai.python-log}") String pythonLogPath,
                            @Value("${app.ai.java-log}") String javaLogPath,
                            @Value("${app.ai.log-tail-max-bytes:2097152}") long tailMaxBytes) {
        this.statsMapper = statsMapper;
        this.pythonLog = Path.of(pythonLogPath);
        this.javaLog = Path.of(javaLogPath);
        this.tailMaxBytes = tailMaxBytes > 0 ? tailMaxBytes : DEFAULT_TAIL_MAX_BYTES;
    }

    /** 会话明细分页：口径与 /api/stats/ai 聚合一致（user_id 非空 + 近 7 天），
     *  total 恒等于聚合的 sessions。costUsd 用 StatsService 同款定价逐行算好。 */
    public PageData<AiSessionOut> sessions(long page, long pageSize) {
        IPage<AiSessionOut> result = statsMapper.aiSessions(new Page<>(page, pageSize));
        result.getRecords().forEach(this::fillCost);
        return new PageData<>(result.getTotal(), result.getRecords());
    }

    /** 会话 trace 详情：查会话 → 按 trace_id grep 两侧日志尾部 → 解析分类排序。
     *  降级三态见 AiTraceOut 注释；会话 id 不存在 → 404。 */
    public AiTraceOut trace(Long sessionId) {
        AiSessionOut session = statsMapper.findAiSessionById(sessionId);
        if (session == null) {
            throw new BusinessException(404, "AI 会话不存在");
        }
        fillCost(session);
        String traceId = session.getTraceId();
        if (traceId == null || traceId.isBlank()) {
            // 改造前存量会话：DB 里有指标但没有 trace_id，无法关联日志——只回 session
            return new AiTraceOut(session, null, List.of(), "no_trace_id");
        }

        List<ParsedLine> javaLines = readTraceLines(javaLog, traceId, LAYER_JAVA, false);
        List<ParsedLine> pythonLines = readTraceLines(pythonLog, traceId, LAYER_PYTHON, true);
        if (javaLines.isEmpty() && pythonLines.isEmpty()) {
            // 重启截断/日志轮转/文件缺失：链路丢了但指标仍在，降级而不是报错
            return new AiTraceOut(session, null, List.of(), "log_not_found");
        }

        List<ParsedLine> merged = new ArrayList<>(javaLines.size() + pythonLines.size());
        merged.addAll(javaLines);
        merged.addAll(pythonLines);
        // 时间字符串按字典序升序：两种格式同前缀 "yyyy-MM-dd HH:mm:ss"，
        // 无毫秒（Python）天然排在同时刻毫秒行之前，语义正确；null（解析失败）排尾
        merged.sort(Comparator.comparing(ParsedLine::time, Comparator.nullsLast(String::compareTo)));

        AiTraceOut.AiTraceMetricsOut metrics = merged.stream()
                .filter(l -> LAYER_LEDGER.equals(l.layer()))
                .findFirst()
                .map(AiMonitorService::parseLedger)
                .orElse(null);

        List<AiTraceOut.AiTraceLogOut> logs = merged.stream()
                .map(l -> new AiTraceOut.AiTraceLogOut(l.time(), l.source(), l.layer(), l.message(), l.raw()))
                .toList();
        return new AiTraceOut(session, metrics, logs, null);
    }

    /** 读一个日志的尾部并过滤出含 traceId 的行，逐行解析（解析失败按 other 层保留） */
    private List<ParsedLine> readTraceLines(Path path, String traceId, String source, boolean python) {
        if (!Files.isReadable(path)) {
            log.info("AI trace 下钻：日志文件不可读 {}，降级", path);
            return List.of();
        }
        List<String> lines;
        try {
            lines = decodeLines(readTail(path, tailMaxBytes));
        } catch (Exception e) {
            log.warn("AI trace 下钻：读日志尾部失败 {}：{}", path, e.toString());
            return List.of();
        }
        List<ParsedLine> out = new ArrayList<>();
        for (String line : lines) {
            if (!line.contains(traceId)) {
                continue;
            }
            out.add(parseLine(line, source, python));
        }
        return out;
    }

    private ParsedLine parseLine(String line, String source, boolean python) {
        Matcher m = (python ? PY_LINE : JAVA_LINE).matcher(line);
        if (!m.matches()) {
            return new ParsedLine(null, source, LAYER_OTHER, line, line);
        }
        String time = m.group(1);
        String message = m.group(m.groupCount());
        String layer = python ? classifyPython(m.group(3), message) : LAYER_JAVA;
        return new ParsedLine(time, source, layer, message, line);
    }

    /** Python 行按 logger + 内容分四层（顺序命中）：账本行 → DeepSeek LLM →
     *  Java 工具接口 → 其余 python。httpx 是 Python 侧所有 HTTP 出流的 logger。 */
    private String classifyPython(String logger, String message) {
        if ("app.services.chat".equals(logger) && message.startsWith("usage 汇总")) {
            return LAYER_LEDGER;
        }
        if ("httpx".equals(logger) && message.contains("api.deepseek.com")) {
            return LAYER_LLM;
        }
        if ("httpx".equals(logger) && message.contains("127.0.0.1:8000")) {
            return LAYER_TOOL;
        }
        return LAYER_PYTHON;
    }

    /** 账本行 → 分段指标（q/a 可缺省为 null；格式不吻合=null，前端隐藏指标卡） */
    private static AiTraceOut.AiTraceMetricsOut parseLedger(ParsedLine line) {
        Matcher m = LEDGER.matcher(line.message());
        if (!m.matches()) {
            return null;
        }
        String tail = m.group(12);
        String q = null;
        String a = null;
        if (tail.startsWith(" q=")) {
            String rest = tail.substring(3);
            int sep = rest.lastIndexOf(" a=");
            if (sep >= 0) {
                q = rest.substring(0, sep);
                a = rest.substring(sep + 3);
            } else {
                q = rest;
            }
        } else if (tail.startsWith(" a=")) {
            a = tail.substring(3);
        }
        return new AiTraceOut.AiTraceMetricsOut(
                Long.parseLong(m.group(1)), Long.parseLong(m.group(2)), Long.parseLong(m.group(3)),
                Long.parseLong(m.group(4)), Long.parseLong(m.group(5)), Long.parseLong(m.group(6)),
                Long.parseLong(m.group(7)), Long.parseLong(m.group(8)), Long.parseLong(m.group(9)),
                Long.parseLong(m.group(10)), Long.parseLong(m.group(11)),
                q == null || q.isBlank() ? null : q, a == null || a.isBlank() ? null : a);
    }

    /** 读文件尾部最多 maxBytes 字节；seek 后跳过首个半行（从行中截断的碎片不解析） */
    private static byte[] readTail(Path path, long maxBytes) throws Exception {
        try (RandomAccessFile raf = new RandomAccessFile(path.toFile(), "r")) {
            long len = raf.length();
            if (len <= maxBytes) {
                byte[] buf = new byte[(int) len];
                raf.readFully(buf);
                return buf;
            }
            raf.seek(len - maxBytes);
            raf.readLine(); // 丢弃第一个不完整行，返回指针是下一行行首（字节级准确）
            long from = raf.getFilePointer();
            byte[] buf = new byte[(int) (len - from)];
            raf.readFully(buf);
            return buf;
        }
    }

    /** 尾部字节块 → 行列表，逐行解码（UTF-8 严格 → GBK 回退）。
     *  为什么逐行而不是整块：UTF-8/GBK 的多字节序列都不含 0x0A，按 0x0A 字节切行
     *  安全；混合编码文件（历史事故行混入）整块解码只能二选一，另一编码的行全乱
     *  ——逐行解码保证每种行都按自己的编码还原（本服务 2026-11-15 上线当天
     *  真被一根误配编码实例写的 GBK 行坑到，此设计是实测教训不是过度防御） */
    private static List<String> decodeLines(byte[] buf) {
        List<String> out = new ArrayList<>();
        // ISO-8859-1：字节与字符 1:1 无损映射，切行只在 0x0A 处发生
        for (String iso : new String(buf, StandardCharsets.ISO_8859_1).split("\n")) {
            if (iso.endsWith("\r")) {
                iso = iso.substring(0, iso.length() - 1);
            }
            out.add(decodeLine(iso.getBytes(StandardCharsets.ISO_8859_1)));
        }
        return out;
    }

    /** 单行解码：UTF-8 严格（REPORT 不替换字符）；失败回退 GBK（Windows 老编码兜底） */
    private static String decodeLine(byte[] buf) {
        try {
            return StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(buf)).toString();
        } catch (CharacterCodingException e) {
            return new String(buf, Charset.forName("GBK"));
        }
    }

    private void fillCost(AiSessionOut s) {
        long prompt = s.getPromptTokens() == null ? 0 : s.getPromptTokens();
        long completion = s.getCompletionTokens() == null ? 0 : s.getCompletionTokens();
        s.setCostUsd(StatsService.costUsd(prompt, completion));
    }

    /** 解析后的日志行：time=null 表示格式解析失败（前端显示"—"，raw 仍可见） */
    private record ParsedLine(String time, String source, String layer, String message, String raw) {
    }
}
