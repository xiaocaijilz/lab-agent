package com.lab.booking.config;

import com.fasterxml.jackson.datatype.jsr310.ser.LocalDateTimeSerializer;
import org.springframework.boot.autoconfigure.jackson.Jackson2ObjectMapperBuilderCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;

/**
 * Jackson 日期格式，1:1 对齐 Python 的 datetime ISO 输出：
 *   LocalDateTime → "yyyy-MM-dd'T'HH:mm:ss"（naive，无时区、无 Z、无小数秒，
 *   与 Pydantic model_dump 线上字节一致，如 "2026-10-14T19:59:06"）；
 *   LocalDate 用 Jackson 默认 ISO（yyyy-MM-dd），与 Pydantic date 一致。
 */
@Configuration
public class JacksonConfig {

    @Bean
    public Jackson2ObjectMapperBuilderCustomizer jacksonCustomizer() {
        return builder -> builder.serializerByType(
                LocalDateTime.class,
                new LocalDateTimeSerializer(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss")));
    }
}
