package com.lab.booking.common;

import jakarta.validation.ConstraintViolation;
import jakarta.validation.ConstraintViolationException;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.multipart.MultipartException;
import org.springframework.web.multipart.support.MissingServletRequestPartException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.servlet.resource.NoResourceFoundException;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.HttpRequestMethodNotSupportedException;

import java.lang.annotation.Annotation;
import java.util.Collection;
import java.util.List;

/**
 * 全局异常处理器，1:1 对齐 Python 的 app/common/exceptions.py 三级结构：
 *   1. 业务错误（BusinessException）→ 状态码 = code 的 envelope
 *   2. 校验/路由类（422 参数校验失败、413 文件过大、404/405）→ envelope
 *   3. 兜底 Exception → 500 服务器内部错误（打堆栈）
 *
 * 422 的 reason 必须复刻 Pydantic 文案（前端把 message 原样展示给用户）：
 * jakarta 默认文案（"must not be blank" 等）和 Pydantic（"Field required"、
 * "String should have at least 3 characters"……）不一样，这里根据注解类型
 * 动态拼装（见 pydanticReason / pydanticViolationReason）。
 */
@RestControllerAdvice
public class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    // ---------- 第 1 级：业务错误 ----------

    @ExceptionHandler(BusinessException.class)
    public ResponseEntity<Result<Void>> handleBusiness(BusinessException e) {
        return ResponseEntity.status(e.getCode()).body(Result.error(e.getCode(), e.getMessage()));
    }

    // ---------- 第 2 级：422 参数校验（Pydantic 文案） ----------

    @ExceptionHandler(MethodArgumentNotValidException.class)
    public ResponseEntity<Result<Void>> handleBody(MethodArgumentNotValidException e) {
        FieldError f = firstFieldErrorInDeclarationOrder(e.getBindingResult());
        if (f == null) {
            return unprocessable("body", "Field required");
        }
        // Pydantic loc：body 字段 → body.<snake_field>；嵌套（messages[1].role）→ 点号索引
        String field = "body." + toSnake(f.getField());
        return unprocessable(field, pydanticReason(f));
    }

    /**
     * Pydantic 报"第一个声明字段"的错（如 {} → body.account），而 Hibernate 的
     * 违规顺序不稳定（实测 {} 有时先报 password）。按 DTO 的字段声明顺序挑第一个
     * 出错的字段：嵌套字段（messages[0].role）用第一段（messages）匹配。
     */
    private FieldError firstFieldErrorInDeclarationOrder(org.springframework.validation.BindingResult br) {
        List<FieldError> errors = br.getFieldErrors();
        if (errors.isEmpty()) {
            return null;
        }
        Object target = br.getTarget();
        if (target == null) {
            return errors.get(0);
        }
        for (java.lang.reflect.Field fld : target.getClass().getDeclaredFields()) {
            for (FieldError fe : errors) {
                String first = fe.getField().split("[\\[.]")[0];
                if (first.equals(fld.getName())) {
                    return fe;
                }
            }
        }
        return errors.get(0);
    }

    /** 查询参数校验（@Validated + @Min/@Max/@Size on @RequestParam）→ query.<param> */
    @ExceptionHandler(ConstraintViolationException.class)
    public ResponseEntity<Result<Void>> handleConstraint(ConstraintViolationException e) {
        ConstraintViolation<?> v = e.getConstraintViolations().stream().findFirst().orElse(null);
        if (v == null) {
            return unprocessable("query", "Field required");
        }
        String prop = lastSegment(v.getPropertyPath().toString());
        return unprocessable("query." + toSnake(prop), pydanticViolationReason(v));
    }

    /** 路径/查询参数类型错（lab_id=abc）→ Pydantic 的 int 解析文案 */
    @ExceptionHandler(MethodArgumentTypeMismatchException.class)
    public ResponseEntity<Result<Void>> handleMismatch(MethodArgumentTypeMismatchException e) {
        boolean isPath = e.getParameter() != null
                && e.getParameter().hasParameterAnnotation(PathVariable.class);
        String loc = (isPath ? "path." : "query.") + toSnake(e.getName());
        return unprocessable(loc, "Input should be a valid integer, unable to parse string as an integer");
    }

    /** 缺 body / JSON 语法错 / 字段类型错（近似 Pydantic 的 JSON decode / 类型错误） */
    @ExceptionHandler(HttpMessageNotReadableException.class)
    public ResponseEntity<Result<Void>> handleUnreadable(HttpMessageNotReadableException e) {
        return unprocessable("body", "请求体格式错误");
    }

    /** multipart 没带 file 字段 → body.file Field required（与 Python File(...) 缺参同款） */
    @ExceptionHandler(MissingServletRequestPartException.class)
    public ResponseEntity<Result<Void>> handleMissingPart(MissingServletRequestPartException e) {
        return unprocessable("body." + toSnake(e.getRequestPartName()), "Field required");
    }

    /**
     * 请求根本不是 multipart（Spring 6.2 起 @RequestParam MultipartFile 不再回退到
     * Servlet 参数解析，直接抛 MultipartException）→ Python 对同款请求（无 body）
     * 返回 422 body.file Field required，这里对齐。本系统只有一个 multipart 端点
     * （/api/file/upload），字段名固定 file。
     * 注意：MaxUploadSizeExceededException 是 MultipartException 的子类，但 Spring
     * 按最具体类型匹配 handler，仍会走上面的 413。
     */
    @ExceptionHandler(MultipartException.class)
    public ResponseEntity<Result<Void>> handleNotMultipart(MultipartException e) {
        return unprocessable("body.file", "Field required");
    }

    /** 必填 query 参数缺失（Python 端所有列表参数都有默认值，正常不会触发；兜底对齐 Pydantic） */
    @ExceptionHandler(MissingServletRequestParameterException.class)
    public ResponseEntity<Result<Void>> handleMissingParam(MissingServletRequestParameterException e) {
        return unprocessable("query." + toSnake(e.getParameterName()), "Field required");
    }

    // ---------- 第 2 级：其它带状态码的错误 ----------

    @ExceptionHandler(MaxUploadSizeExceededException.class)
    public ResponseEntity<Result<Void>> handleTooLarge(MaxUploadSizeExceededException e) {
        return ResponseEntity.status(413).body(Result.error(413, "文件大小超过限制（最大 50MB）"));
    }

    @ExceptionHandler(NoResourceFoundException.class)
    public ResponseEntity<Result<Void>> handleNotFound(NoResourceFoundException e) {
        return ResponseEntity.status(404).body(Result.error(404, "Not Found"));
    }

    @ExceptionHandler(HttpRequestMethodNotSupportedException.class)
    public ResponseEntity<Result<Void>> handleMethod(HttpRequestMethodNotSupportedException e) {
        return ResponseEntity.status(405).body(Result.error(405, "Method Not Allowed"));
    }

    // ---------- 第 3 级：兜底 500 ----------

    @ExceptionHandler(Exception.class)
    public ResponseEntity<Result<Void>> handleOther(Exception e) {
        log.error("未捕获异常", e);
        return ResponseEntity.status(500).body(Result.error(500, "服务器内部错误"));
    }

    // ---------- Pydantic 文案拼装 ----------

    private ResponseEntity<Result<Void>> unprocessable(String field, String reason) {
        return ResponseEntity.status(422)
                .body(Result.error(422, "参数校验失败：" + field + " " + reason));
    }

    /**
     * FieldError（请求体校验）→ Pydantic reason。约束注解的 message 为自定义文案时原样使用。
     *
     * 实测 Spring 6.2 的 getArguments() 布局（见临时 debug 日志）：
     *   [0] = 字段名的 DefaultMessageSourceResolvable（不是注解属性！），
     *   从 [1] 起才是注解属性，顺序为 Hibernate 消息参数序（≠ 注解声明序）：
     *     Size    → [max, min]
     *     Pattern → [flags, regexp]
     *     Min/Max → [value]
     */
    private String pydanticReason(FieldError f) {
        // 注意：Spring 6.2 的 FieldError 不暴露 ConstraintDescriptor（ConstraintViolation
        // 被包在 SpringValidatorAdapter 的私有字段里，unwrap 会抛 IllegalArgumentException），
        // 所以从错误码 + 校验参数拼装：codes[0] 形如 "NotNull.loginRequest.account"，
        // 第一段就是注解名
        String annotation = null;
        if (f.getCodes() != null && f.getCodes().length > 0) {
            String code = f.getCodes()[0];
            int dot = code.indexOf('.');
            annotation = dot > 0 ? code.substring(0, dot) : code;
        }
        Object[] args = f.getArguments();
        Object rejected = f.getRejectedValue();

        if ("NotNull".equals(annotation) || "NotBlank".equals(annotation) || "NotEmpty".equals(annotation)) {
            return "Field required";
        }
        if ("Size".equals(annotation)) {
            int max = args != null && args.length > 1 && args[1] instanceof Number n ? n.intValue() : 0;
            int min = args != null && args.length > 2 && args[2] instanceof Number n ? n.intValue() : 0;
            if (rejected instanceof Collection<?> c) {
                return "List should have at most " + max + " items after validation, not " + c.size();
            }
            int len = rejected instanceof CharSequence s ? s.length() : 0;
            if (len < min) {
                return "String should have at least " + min + " characters";
            }
            return "String should have at most " + max + " characters";
        }
        if ("Min".equals(annotation) && args != null && args.length > 1 && args[1] instanceof Number n) {
            return "Input should be greater than or equal to " + n.intValue();
        }
        if ("Max".equals(annotation) && args != null && args.length > 1 && args[1] instanceof Number n) {
            return "Input should be less than or equal to " + n.intValue();
        }
        if ("Pattern".equals(annotation)) {
            String regexp = args != null && args.length > 2 && args[2] != null
                    ? args[2].toString() : "";
            String msg = f.getDefaultMessage();
            // 自定义 message（后端写死的文案，如 role 的 "Input should be 'user' or 'assistant'"）
            // 不含正则本身；默认模板（含中文等本地化）一定会插值出 regexp——按这个判据原样返回
            if (msg != null && !regexp.isEmpty() && !msg.contains(regexp)) {
                return msg;
            }
            return "String should match pattern '" + regexp + "'";
        }
        return f.getDefaultMessage() == null ? "" : f.getDefaultMessage();
    }

    /** ConstraintViolation（查询参数校验）→ Pydantic reason（同 pydanticReason 的映射） */
    private String pydanticViolationReason(ConstraintViolation<?> v) {
        Annotation ann = v.getConstraintDescriptor().getAnnotation();
        if (ann != null && !isDefaultTemplate(v.getConstraintDescriptor().getMessageTemplate())) {
            return v.getConstraintDescriptor().getMessageTemplate();
        }
        if (ann != null) {
            String mapped = mapByAnnotation(ann, v.getInvalidValue());
            if (mapped != null) {
                return mapped;
            }
        }
        return v.getMessage();
    }

    private boolean isDefaultTemplate(String template) {
        return template != null && template.startsWith("{jakarta.validation.constraints.");
    }

    /** 按注解类型把 jakarta 约束翻译成 Pydantic v2 文案；不认识返回 null。 */
    private String mapByAnnotation(Annotation ann, Object rejected) {
        if (ann instanceof NotNull || ann instanceof NotBlank || ann instanceof NotEmpty) {
            return "Field required";
        }
        if (ann instanceof Size size) {
            if (rejected instanceof Collection<?> c) {
                return "List should have at most " + size.max() + " items after validation, not " + c.size();
            }
            int len = rejected instanceof CharSequence s ? s.length() : 0;
            if (len < size.min()) {
                return "String should have at least " + size.min() + " characters";
            }
            return "String should have at most " + size.max() + " characters";
        }
        if (ann instanceof Min min) {
            return "Input should be greater than or equal to " + min.value();
        }
        if (ann instanceof Max max) {
            return "Input should be less than or equal to " + max.value();
        }
        if (ann instanceof Pattern p) {
            return "String should match pattern '" + p.regexp() + "'";
        }
        return null;
    }

    /** camelCase → snake_case，并把 Jakarta 嵌套索引 messages[1].role 归一成 Pydantic 的 messages.1.role */
    private String toSnake(String name) {
        if (name == null) {
            return "";
        }
        String dotted = name.replace('[', '.').replace("]", "");
        return dotted.replaceAll("([a-z0-9])([A-Z])", "$1_$2").toLowerCase();
    }

    /** propertyPath 的末段（listUsers.page → page；去掉方法名与尖括号段） */
    private String lastSegment(String path) {
        if (path == null) {
            return "";
        }
        int dot = path.lastIndexOf('.');
        return dot >= 0 ? path.substring(dot + 1) : path;
    }
}
