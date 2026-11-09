package com.lab.booking.ws;

import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.Lab;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.LabMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * ⑲ 审核结果通知（审核落库后的推送后置逻辑）。
 *
 * 降级原则（与计划文档实施原则一致：任何新组件失败必须降级、绝不拖垮主流程）：
 * 整条推送链路包 try/catch——名称查询失败、序列化失败、推送异常，全部只记日志，
 * 审核接口照常返回成功。审核的"事实"在 MySQL，WS 只是"通知"体验层；
 * 学生没收到推送也只是回到刷新页面看状态的老路，绝不能因为通知挂了
 * 让管理员点"通过"报错。
 *
 * 消息协议（前端 ws.js 按 type 分发）：
 *   {type:"booking_review", booking_id, status, message, lab_name, lab_location,
 *    equipment_name, book_date, start_time, end_time}
 * status 只可能是 2（通过）/ 3（拒绝）——approve/reject 各自调用。
 */
@Service
public class NotificationService {

    private static final Logger log = LoggerFactory.getLogger(NotificationService.class);

    private final NotifyWebSocketHandler handler;
    private final LabMapper labMapper;
    private final EquipmentMapper equipmentMapper;

    public NotificationService(NotifyWebSocketHandler handler, LabMapper labMapper,
                               EquipmentMapper equipmentMapper) {
        this.handler = handler;
        this.labMapper = labMapper;
        this.equipmentMapper = equipmentMapper;
    }

    /**
     * 审核通过/拒绝后推送。booking 是落库前查出的实体（status 仍是旧值），
     * newStatus 传真实落库的新状态。任何异常吞掉记日志（降级原则见类注释）。
     */
    public void notifyReviewResult(Booking booking, int newStatus) {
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

            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("type", "booking_review");
            payload.put("booking_id", booking.getId());
            payload.put("status", newStatus);
            payload.put("message", "你的预约" + verdict + "审核：" + target + " "
                    + booking.getBookDate() + " " + booking.getStartTime() + "-" + booking.getEndTime()
                    + (newStatus == 3 ? "，该时段已释放" : "，请按时前往"));
            payload.put("lab_name", labName);
            payload.put("lab_location", labLocation);
            payload.put("equipment_name", equipmentName);
            payload.put("book_date", booking.getBookDate().toString());
            payload.put("start_time", booking.getStartTime());
            payload.put("end_time", booking.getEndTime());

            handler.pushToUser(booking.getUserId(), payload);
        } catch (Exception e) {
            log.warn("审核通知推送失败（不影响审核结果）: bookingId={}, error={}",
                    booking.getId(), e.getMessage());
        }
    }
}
