package com.lab.booking.ws;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.lab.booking.dto.response.NoticeItem;
import com.lab.booking.dto.response.UnreadNotificationsOut;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.EquipmentRepair;
import com.lab.booking.entity.Lab;
import com.lab.booking.entity.Notification;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.LabMapper;
import com.lab.booking.mapper.NotificationMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * ⑲ 审核结果通知（审核落库后的推送后置逻辑）+ ㉓ 离线补偿（持久化/未读/已读）。
 *
 * ㉓ 双通道设计（2026-11-10 用户实测撞上"学生离线时审核，通知永久丢失"的缺口）：
 *   - notification 表 = 唯一事实源：审核落库即 INSERT 一行（read_flag=0），
 *     学生离线多久、重登多少次都能补上（GET /api/notifications/unread 拉取，
 *     进首页/我的预约时 read-all 标记已读）；
 *   - WS 实时推送 = 体验层：学生在线 <1s 弹窗 + 徽标，离线则静默跳过
 *     （跳过的行还在表里，下次登录拉取补上）。
 * 两通道的 message/title 文案同一处组装（buildText），保证不分裂。
 *
 * 降级原则（与计划文档实施原则一致：任何新组件失败必须降级、绝不拖垮主流程）：
 * 名称查询失败、持久化失败、推送异常全部只记日志，审核接口照常返回成功。
 * 审核的"事实"在 MySQL 的 booking 表，通知只是体验层；哪怕两条通知链路
 * 全挂，学生也只是回到刷新页面看状态的老路，管理员点"通过"绝不报错。
 *
 * 消息协议（前端 ws.js 按 type 分发，与 notification 表行一一对应）：
 *   {type:"booking_review", booking_id, status, message, lab_name, lab_location,
 *    equipment_name, book_date, start_time, end_time}
 * status 只可能是 2（通过）/ 3（拒绝）——approve/reject 各自调用。
 */
@Service
public class NotificationService {

    private static final Logger log = LoggerFactory.getLogger(NotificationService.class);

    /** 未读列表最多返回条数（登录弹窗只展示最新一条，其余留给未来的通知中心） */
    private static final int UNREAD_LIMIT = 5;

    /** ㉖ 通知类型常量：与 notification.type 列、WS payload type 一一对应 */
    public static final String TYPE_BOOKING_REVIEW = "booking_review";
    public static final String TYPE_REPAIR_UPDATE = "repair_update";

    private final NotifyWebSocketHandler handler;
    private final NotificationMapper notificationMapper;
    private final LabMapper labMapper;
    private final EquipmentMapper equipmentMapper;

    public NotificationService(NotifyWebSocketHandler handler, NotificationMapper notificationMapper,
                               LabMapper labMapper, EquipmentMapper equipmentMapper) {
        this.handler = handler;
        this.notificationMapper = notificationMapper;
        this.labMapper = labMapper;
        this.equipmentMapper = equipmentMapper;
    }

    /**
     * 审核通过/拒绝后通知。booking 是落库前查出的实体（status 仍是旧值），
     * newStatus 传真实落库的新状态。
     * ㉓ 顺序：先持久化 notification 行（事实源），再 WS 推送（体验层）；
     * 两步各自 try/catch 隔离——一步挂了不影响另一步，更不影响审核结果。
     */
    public void notifyReviewResult(Booking booking, int newStatus) {
        String title = newStatus == 2 ? "预约审核通过" : "预约审核未通过";
        ReviewText text = buildText(booking, newStatus);

        persist(booking, title, text.message);
        push(booking, newStatus, text);
    }

    /**
     * ㉕ 报修进展通知（受理/驳回/开始维修/确认完成时调用）。repair 是流转前
     * 查出的实体（status 旧值），newStatus 传真实落库的新状态。
     * 复用 ㉓ 双通道：notification 行 type="repair_update"（事实源）+ WS 推送
     * （体验层，payload type 同为 repair_update）；两步各自 try/catch 隔离，
     * 通知挂了绝不拖垮报修流转本身。管理员侧不推送——通知信箱是学生私有
     * 接口（@RequireStudent），管理员靠报修管理页 60s 轮询 + focus 补刷。
     */
    public void notifyRepairStatus(EquipmentRepair repair, int newStatus) {
        RepairText text = buildRepairText(repair, newStatus);

        persistRepair(repair, text);
        pushRepair(repair, newStatus, text);
    }

    /**
     * ㉗·续 追加报修被采纳通知：追加单本人收到"已并入原单 #N"。
     * 复用 ㉓ 双通道（notification 行 type=repair_update + WS 推送），
     * 状态传 6=已并入；通知挂了两步各自 try/catch，不拖垮采纳流转。
     */
    public void notifyAppendMerged(EquipmentRepair append, EquipmentRepair parent) {
        RepairText text = buildAppendMergedText(append, parent);

        persistRepair(append, text);
        pushRepair(append, 6, text);
    }

    /** 文案组装结果：正文 + WS payload 里的三个名称字段（查询失败全部空串兜底） */
    private record ReviewText(String message, String labName, String labLocation, String equipmentName) {
    }

    /** 组装通知正文；任何数据查询异常整体兜底为空文案，绝不外抛 */
    private ReviewText buildText(Booking booking, int newStatus) {
        try {
            String labName = "", labLocation = "", equipmentName = "";
            Lab lab = labMapper.selectById(booking.getLabId());
            if (lab != null) {
                labName = lab.getName();
                labLocation = lab.getLocation() != null ? lab.getLocation() : "";
            }
            if (booking.getEquipmentId() != null) {
                Equipment equipment = equipmentMapper.selectById(booking.getEquipmentId());
                if (equipment != null) {
                    equipmentName = equipment.getName();
                }
            }

            String target = equipmentName.isEmpty()
                    ? "「" + labName + "」(" + labLocation + ")"
                    : "「" + labName + "」的设备「" + equipmentName + "」";
            String verdict = newStatus == 2 ? "已通过" : "已拒绝";
            String message = "你的预约" + verdict + "审核：" + target + " "
                    + booking.getBookDate() + " " + booking.getStartTime() + "-" + booking.getEndTime()
                    + (newStatus == 3 ? "，该时段已释放" : "，请按时前往");
            return new ReviewText(message, labName, labLocation, equipmentName);
        } catch (Exception e) {
            log.warn("审核通知文案组装失败（不影响审核结果）: bookingId={}, error={}",
                    booking.getId(), e.getMessage());
            return new ReviewText("", "", "", "");
        }
    }

    /** ㉓ 持久化：审核结果落 notification 表（离线补偿的事实源），失败只记日志 */
    private void persist(Booking booking, String title, String message) {
        try {
            Notification row = new Notification();
            row.setUserId(booking.getUserId());
            row.setType("booking_review");
            row.setBookingId(booking.getId());
            row.setTitle(title);
            row.setMessage(message);
            row.setReadFlag(0);
            notificationMapper.insert(row);
            log.info("审核通知已持久化: notificationId={}, userId={}, bookingId={}",
                    row.getId(), booking.getUserId(), booking.getId());
        } catch (Exception e) {
            log.warn("审核通知持久化失败（不影响审核结果）: bookingId={}, error={}",
                    booking.getId(), e.getMessage());
        }
    }

    /** 报修进展文案组装结果：标题 + 正文 + WS payload 里的两个名称字段 */
    private record RepairText(String title, String message, String equipmentName, String labName) {
    }

    /** 组装报修进展通知文案；任何数据查询异常整体兜底为空文案，绝不外抛 */
    private RepairText buildRepairText(EquipmentRepair repair, int newStatus) {
        try {
            String equipmentName = "";
            Equipment equipment = equipmentMapper.selectById(repair.getEquipmentId());
            if (equipment != null) {
                equipmentName = equipment.getName();
            }
            String labName = "";
            Lab lab = labMapper.selectById(repair.getLabId());
            if (lab != null) {
                labName = lab.getName();
            }
            String state = repairStateName(newStatus);
            // 状态名本身已带"已"（已受理/已完成/已驳回），标题/正文都不要再拼一个
            String title = "报修单" + state;
            String message = "你报修的「" + labName + "」设备「" + equipmentName + "」"
                    + "（报修单 #" + repair.getId() + "）" + state
                    + (newStatus == 3 ? "，感谢你的报修" : "，可到「我的报修」查看进展");
            return new RepairText(title, message, equipmentName, labName);
        } catch (Exception e) {
            log.warn("报修通知文案组装失败（不影响报修流转）: repairId={}, error={}",
                    repair.getId(), e.getMessage());
            return new RepairText("报修单状态更新", "", "", "");
        }
    }

    /** ㉕ 持久化报修进展通知（type=repair_update，repair_id 联动），失败只记日志 */
    private void persistRepair(EquipmentRepair repair, RepairText text) {
        try {
            Notification row = new Notification();
            row.setUserId(repair.getReporterId());
            row.setType("repair_update");
            row.setRepairId(repair.getId());
            row.setTitle(text.title);
            row.setMessage(text.message);
            row.setReadFlag(0);
            notificationMapper.insert(row);
            log.info("报修通知已持久化: notificationId={}, userId={}, repairId={}",
                    row.getId(), repair.getReporterId(), repair.getId());
        } catch (Exception e) {
            log.warn("报修通知持久化失败（不影响报修流转）: repairId={}, error={}",
                    repair.getId(), e.getMessage());
        }
    }

    /** ㉕ 实时推送报修进展：学生在线秒达；离线时 pushToUser 返回 0（属正常） */
    private void pushRepair(EquipmentRepair repair, int newStatus, RepairText text) {
        try {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("type", "repair_update");
            payload.put("repair_id", repair.getId());
            payload.put("status", newStatus);
            payload.put("message", text.message);
            payload.put("equipment_name", text.equipmentName);
            payload.put("lab_name", text.labName);
            handler.pushToUser(repair.getReporterId(), payload);
        } catch (Exception e) {
            log.warn("报修通知推送失败（不影响报修流转）: repairId={}, error={}",
                    repair.getId(), e.getMessage());
        }
    }

    /** 报修状态 → 中文（通知文案用；1=已受理 2=维修中 3=已完成 4=已驳回 6=已并入） */
    private static String repairStateName(int status) {
        return switch (status) {
            case 1 -> "已受理";
            case 2 -> "维修中";
            case 3 -> "已完成";
            case 4 -> "已驳回";
            case 5 -> "待确认追加";
            case 6 -> "已并入";
            default -> "状态更新";
        };
    }

    /** ㉗·续 追加采纳通知文案：说明并入哪张原单；查询失败兜底空文案，绝不外抛 */
    private RepairText buildAppendMergedText(EquipmentRepair append, EquipmentRepair parent) {
        try {
            String equipmentName = "";
            Equipment equipment = equipmentMapper.selectById(append.getEquipmentId());
            if (equipment != null) {
                equipmentName = equipment.getName();
            }
            String labName = "";
            Lab lab = labMapper.selectById(append.getLabId());
            if (lab != null) {
                labName = lab.getName();
            }
            String title = "追加报修已并入";
            String message = "你在「" + labName + "」设备「" + equipmentName + "」的追加报修"
                    + "（单 #" + append.getId() + "）已被管理员采纳，已合并进报修单 #"
                    + parent.getId() + "，可到「我的报修」查看进展";
            return new RepairText(title, message, equipmentName, labName);
        } catch (Exception e) {
            log.warn("追加采纳通知文案组装失败（不影响采纳结果）: appendId={}, error={}",
                    append.getId(), e.getMessage());
            return new RepairText("追加报修已并入", "", "", "");
        }
    }

    /** ⑲ 实时推送：学生在线秒达；离线时 pushToUser 返回 0（debug 日志，属正常） */
    private void push(Booking booking, int newStatus, ReviewText text) {
        try {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("type", "booking_review");
            payload.put("booking_id", booking.getId());
            payload.put("status", newStatus);
            payload.put("message", text.message);
            payload.put("lab_name", text.labName);
            payload.put("lab_location", text.labLocation);
            payload.put("equipment_name", text.equipmentName);
            payload.put("book_date", booking.getBookDate().toString());
            payload.put("start_time", booking.getStartTime());
            payload.put("end_time", booking.getEndTime());
            handler.pushToUser(booking.getUserId(), payload);
        } catch (Exception e) {
            log.warn("审核通知推送失败（不影响审核结果）: bookingId={}, error={}",
                    booking.getId(), e.getMessage());
        }
    }

    /**
     * ㉓ 学生未读通知：count = 全部未读数（首页徽标=消息总入口）、
     * bookingCount/repairCount = 分类型未读（我的预约/我的报修各亮各的——
     * ㉖ 徽标分流修复：此前三菜单共用总计数，预约审核通知也会点亮"我的报修"），
     * items = 最新至多 5 条。按 id 倒序取"最新"——id 自增即时间序。
     */
    public UnreadNotificationsOut unreadFor(Long userId) {
        Long count = notificationMapper.selectCount(unreadBase(userId));
        Long bookingCount = notificationMapper.selectCount(
                unreadBase(userId).eq(Notification::getType, TYPE_BOOKING_REVIEW));
        Long repairCount = notificationMapper.selectCount(
                unreadBase(userId).eq(Notification::getType, TYPE_REPAIR_UPDATE));
        List<NoticeItem> items = notificationMapper
                .selectList(unreadBase(userId).orderByDesc(Notification::getId).last("LIMIT " + UNREAD_LIMIT))
                .stream()
                .map(n -> new NoticeItem(n.getId(), n.getType(), n.getBookingId(), n.getRepairId(),
                        n.getTitle(), n.getMessage(), n.getCreateTime()))
                .toList();
        return new UnreadNotificationsOut(
                count == null ? 0 : count.intValue(),
                bookingCount == null ? 0 : bookingCount.intValue(),
                repairCount == null ? 0 : repairCount.intValue(),
                items);
    }

    /** 未读查询公共条件（每次调用返回新 wrapper——wrapper 有状态，不复用不 clone） */
    private static LambdaQueryWrapper<Notification> unreadBase(Long userId) {
        return new LambdaQueryWrapper<Notification>()
                .eq(Notification::getUserId, userId)
                .eq(Notification::getReadFlag, 0);
    }

    /** ㉓/㉖ 标记已读（学生进对应页面 = 看过了）。type 为空 = 全部（首页）；
     *  指定 type 只清该类型（进我的预约只清审核通知，报修徽标不受影响）。
     *  幂等：只更新未读行 */
    public void markAllRead(Long userId, String type) {
        LambdaUpdateWrapper<Notification> update = new LambdaUpdateWrapper<Notification>()
                .eq(Notification::getUserId, userId)
                .eq(Notification::getReadFlag, 0)
                .set(Notification::getReadFlag, 1);
        if (type != null && !type.isBlank()) {
            update.eq(Notification::getType, type);
        }
        notificationMapper.update(null, update);
    }
}
