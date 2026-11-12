package com.lab.booking.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.lab.booking.dto.response.BookingAdminOut;
import com.lab.booking.dto.response.BookingOut;
import com.lab.booking.entity.Booking;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Update;

import java.time.LocalDate;

/**
 * 预约表 Mapper。分页 JOIN 查询见 resources/mapper/BookingMapper.xml；
 * expireStale 是惰性过期的批量 UPDATE（对齐 services/booking.py 的 _expire_stale，
 * 不更新 update_time——Python 侧 SQLAlchemy 批量 update 同样不触发 onupdate）。
 */
public interface BookingMapper extends BaseMapper<Booking> {

    /** 惰性过期：待审核且时段已结束 → 4（已过期）。book_date < 今天 或（今天 且 end_time <= 当前 HH:mm） */
    @Update("UPDATE booking SET status = 4 WHERE status = 1 "
            + "AND (book_date < #{today} OR (book_date = #{today} AND end_time <= #{now}))")
    int expireStale(@Param("today") LocalDate today, @Param("now") String now);

    /** 我的预约分页：JOIN lab + LEFT JOIN equipment */
    IPage<BookingOut> selectPageMy(IPage<?> page, @Param("userId") Long userId);

    /** 管理员预约分页：JOIN lab + LEFT JOIN equipment + JOIN user。
     *  可选筛选：status 状态（0~4）；date/dateEnd = 创建时间半开区间
     *  [date, dateEnd)（看板"今日新增"卡片跳转的按创建日期筛选） */
    IPage<BookingAdminOut> selectPageAdmin(IPage<?> page, @Param("status") Integer status,
                                           @Param("dateStart") String dateStart,
                                           @Param("dateEnd") String dateEnd);
}
