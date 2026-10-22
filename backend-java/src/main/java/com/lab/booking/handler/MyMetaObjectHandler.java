package com.lab.booking.handler;

import com.baomidou.mybatisplus.core.handlers.MetaObjectHandler;
import org.apache.ibatis.reflection.MetaObject;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;

/**
 * 插入/更新时的公共时间字段填充（对齐 SQLAlchemy Base 的 default=datetime.now /
 * onupdate=datetime.now）。表结构里 create_time / update_time 没有数据库级默认值
 * 且 NOT NULL，insert 必须填。
 *
 * 注意：updateFill 只在 updateById / update(entity, wrapper) 时触发；
 * update(null, wrapper) 不会触发——服务层用 LambdaUpdateWrapper 的部分更新
 * 必须手动 .set(updateTime, now)。
 */
@Component
public class MyMetaObjectHandler implements MetaObjectHandler {

    @Override
    public void insertFill(MetaObject metaObject) {
        LocalDateTime now = LocalDateTime.now();
        this.strictInsertFill(metaObject, "createTime", LocalDateTime.class, now);
        this.strictInsertFill(metaObject, "updateTime", LocalDateTime.class, now);
    }

    @Override
    public void updateFill(MetaObject metaObject) {
        this.strictUpdateFill(metaObject, "updateTime", LocalDateTime.class, LocalDateTime.now());
    }
}
