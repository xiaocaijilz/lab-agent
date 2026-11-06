package com.lab.booking.audit;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import jakarta.validation.ConstraintViolationException;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.reflect.MethodSignature;
import org.springframework.web.bind.MethodArgumentNotValidException;

import java.util.ArrayList;
import java.util.List;

/**
 * 审计 detail / error_msg 的构建工具（纯静态函数，ObjectMapper 作参数传入，可脱离
 * Spring 上下文单测）。两个职责：
 *
 * ① detail：把方法参数拼成 {@code name=value} 空格连接的可读串（value 是 JSON，
 *    ObjectMapper 带全局 SNAKE_CASE，valueToTree 尊重命名策略）。
 * ② 脱敏：字段名含 password（不区分大小写）一律替换成 "***"——先改 JsonNode 树
 *    再序列化，绝不做"序列化后正则替换"（那既脆又容易漏嵌套字段）。
 */
public final class AuditDetailUtil {

    /** detail 落库上限：VARCHAR(2000)，超长截断 */
    static final int DETAIL_MAX = 2000;
    /** error_msg 落库上限：VARCHAR(500) */
    static final int ERROR_MAX = 500;

    private AuditDetailUtil() {
    }

    /** 参数拼成 detail：如 {@code userId=12 data={"account":"a","password":"***"}} */
    public static String buildDetail(ProceedingJoinPoint pjp, ObjectMapper objectMapper) {
        MethodSignature sig = (MethodSignature) pjp.getSignature();
        // Boot 父 POM 默认 -parameters 编译，能拿到真实参数名；拿不到回退 argN
        String[] names = sig.getParameterNames();
        Object[] args = pjp.getArgs();
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < args.length; i++) {
            if (i > 0) {
                sb.append(' ');
            }
            String name = (names != null && i < names.length && names[i] != null) ? names[i] : "arg" + i;
            sb.append(name).append('=').append(toSafeJson(args[i], objectMapper));
        }
        return truncate(sb.toString(), DETAIL_MAX);
    }

    /** 单个参数 → 脱敏 JSON。序列化失败退化 String.valueOf，审计构建绝不抛异常 */
    private static String toSafeJson(Object arg, ObjectMapper objectMapper) {
        try {
            JsonNode node = objectMapper.valueToTree(arg);
            redactPasswords(node);
            return node.toString();
        } catch (Exception e) {
            return String.valueOf(arg);
        }
    }

    /** 树遍历脱敏：字段名含 password → "***"。ObjectNode 边遍历边删改会 ConcurrentModification，先收集再改 */
    private static void redactPasswords(JsonNode node) {
        if (node instanceof ObjectNode obj) {
            List<String> keys = new ArrayList<>();
            obj.fieldNames().forEachRemaining(keys::add);
            for (String k : keys) {
                if (k.toLowerCase().contains("password")) {
                    obj.put(k, "***");
                } else {
                    redactPasswords(obj.get(k));
                }
            }
        } else if (node instanceof ArrayNode arr) {
            arr.forEach(AuditDetailUtil::redactPasswords);
        }
    }

    /**
     * 失败原因：BusinessException 自带中文文案，直接用 getMessage()；其余取类名兜底。截断 500。
     * 参数校验异常（@Valid 体/约束校验）映射成固定文案——原始 message 是 "Validation failed
     * for argument [0]..."，没有信息量。
     *
     * 注意：controller 层的 @RequestBody 绑定校验失败发生在参数解析阶段（AOP 代理调用之前），
     * 切面根本不会执行、不留审计行——语义上是"操作从未进入业务执行"，可接受；
     * 这里的映射是防御性的（万一将来 service 层也抛校验异常）。实测确认：422 请求无审计行。
     */
    public static String errorMessage(Throwable t) {
        if (t instanceof MethodArgumentNotValidException || t instanceof ConstraintViolationException) {
            return "参数校验失败";
        }
        String msg = t.getMessage();
        return truncate(msg == null ? t.getClass().getSimpleName() : msg, ERROR_MAX);
    }

    static String truncate(String s, int max) {
        if (s == null || s.length() <= max) {
            return s;
        }
        return s.substring(0, max);
    }
}
