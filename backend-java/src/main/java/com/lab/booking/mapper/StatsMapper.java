package com.lab.booking.mapper;

import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.dto.response.AiSessionOut;
import com.lab.booking.dto.response.LabTopOut;
import com.lab.booking.dto.response.StatusPointOut;
import com.lab.booking.dto.response.TrendPointOut;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;
import java.util.Map;

/**
 * ⑮ 首页看板统计查询。全是聚合 COUNT/GROUP BY，用 @Select 注解 SQL 直写
 * （不走 MyBatis-Plus 包装器：聚合查询手写 SQL 比 QueryWrapper 更可读，
 * 且能用 DATE_FORMAT/CURDATE() 等 MySQL 函数）。
 * 无 @Mapper 注解——@MapperScan("com.lab.booking.mapper") 统一扫描。
 * 索引支撑：trend/status 走 idx_status_book_date 外的 create_time/status
 * 全表扫——看板数据量在校园体量下是万级以内，全表扫毫秒级；且仅管理员
 * 低频访问，不值得为看板建 create_time 索引（⑫ 的取舍原则同款）。
 */
public interface StatsMapper {

    @Select("SELECT COUNT(*) FROM lab")
    long countLabs();

    @Select("SELECT COUNT(*) FROM equipment")
    long countEquipment();

    @Select("SELECT COUNT(*) FROM `user`")
    long countUsers();

    /** 今日新增预约：按创建时间（"今天新提交了多少"是看板口径，不是按预约日期） */
    @Select("SELECT COUNT(*) FROM booking WHERE create_time >= CURDATE()")
    long countTodayBookings();

    /** 待审核数。准确口径依赖惰性过期：服务层先调 expireStaleSweep 再查 */
    @Select("SELECT COUNT(*) FROM booking WHERE status = 1")
    long countPendingBookings();

    /** ㉕ 待处理报修数 = 待受理（0）——管理端要立刻响应的口径（已受理/维修中
     *  已在处理中，看板 KPI 只突出"还没人接"的）。 */
    @Select("SELECT COUNT(*) FROM equipment_repair WHERE status = 0")
    long countPendingRepairs();

    /** 近 N 天（含今天）每天新增预约量；date 用 DATE_FORMAT 返回字符串，服务层补零。
     *  start 由服务层算好（today - N + 1），避免在 SQL 里做 INTERVAL 表达式拼接 */
    @Select("SELECT DATE_FORMAT(create_time, '%Y-%m-%d') AS date, COUNT(*) AS count "
            + "FROM booking WHERE create_time >= #{start} "
            + "GROUP BY DATE_FORMAT(create_time, '%Y-%m-%d')")
    List<TrendPointOut> trendSince(@Param("start") String start);

    /** 全部预约按五态状态分组（含已过期/已取消，看板要的是全貌不是只看有效） */
    @Select("SELECT status, COUNT(*) AS count FROM booking GROUP BY status")
    List<StatusPointOut> statusDist();

    /** 近 30 天各实验室预约热度 TOP5 */
    @Select("SELECT l.name AS lab_name, COUNT(*) AS count "
            + "FROM booking b JOIN lab l ON b.lab_id = l.id "
            + "WHERE b.create_time >= CURDATE() - INTERVAL 29 DAY "
            + "GROUP BY b.lab_id, l.name ORDER BY count DESC, l.name LIMIT 5")
    List<LabTopOut> labTop30d();

    /** 近 7 天 AI 会话聚合（user_id 非空 = 真实登录用户，排除评测直连流量）。
     *  key 是列名小写：sessions / prompt_tokens / completion_tokens / avg_rounds /
     *  rag_hits / tool_success / tool_fail / avg_response_ms。
     *  后三项来自 ⑳.5 ai_usage 新增列（Python 会话落库记录）：成功率由前端用
     *  success/(success+fail) 计算，0/0（没调工具）时展示"—"而不是 100%。 */
    @Select("SELECT COUNT(*) AS sessions, "
            + "IFNULL(SUM(prompt_tokens), 0) AS prompt_tokens, "
            + "IFNULL(SUM(completion_tokens), 0) AS completion_tokens, "
            + "IFNULL(AVG(tool_rounds), 0) AS avg_rounds, "
            + "IFNULL(SUM(rag_hits), 0) AS rag_hits, "
            + "IFNULL(SUM(tool_success), 0) AS tool_success, "
            + "IFNULL(SUM(tool_fail), 0) AS tool_fail, "
            + "IFNULL(AVG(response_ms), 0) AS avg_response_ms "
            + "FROM ai_usage WHERE user_id IS NOT NULL AND create_time >= NOW() - INTERVAL 7 DAY")
    Map<String, Object> aiUsage7d();

    /** AI 会话明细分页（trace 下钻列表）：口径与 aiUsage7d 一致（user_id 非空 +
     *  近 7 天，故 total 恒等于 /ai 的 sessions），id 倒序=最新会话在前。
     *  IPage 分页由 PaginationInnerInterceptor 自动拼 LIMIT（本仓库首个注解分页用例）。
     *  u.name/u.account 显式取别名 user_name/user_account 映射 DTO 的 userName/userAccount
     *  （map-underscore-to-camel-case 不会把 u.name 映射成 userName）。 */
    @Select("SELECT a.id, a.user_id, u.name AS user_name, u.account AS user_account, "
            + "a.prompt_tokens, a.completion_tokens, a.tool_rounds, a.rag_hits, a.finished, "
            + "a.tool_success, a.tool_fail, a.response_ms, a.trace_id, a.create_time "
            + "FROM ai_usage a LEFT JOIN `user` u ON a.user_id = u.id "
            + "WHERE a.user_id IS NOT NULL AND a.create_time >= NOW() - INTERVAL 7 DAY "
            + "ORDER BY a.id DESC")
    IPage<AiSessionOut> aiSessions(Page<AiSessionOut> page);

    /** 单会话查询（trace 详情）：不限 7 天不限 user_id——列表页点进去的会话
     *  永远可查（历史会话/评测行也能下钻，只要 id 在）。 */
    @Select("SELECT a.id, a.user_id, u.name AS user_name, u.account AS user_account, "
            + "a.prompt_tokens, a.completion_tokens, a.tool_rounds, a.rag_hits, a.finished, "
            + "a.tool_success, a.tool_fail, a.response_ms, a.trace_id, a.create_time "
            + "FROM ai_usage a LEFT JOIN `user` u ON a.user_id = u.id "
            + "WHERE a.id = #{id}")
    AiSessionOut findAiSessionById(@Param("id") Long id);
}
