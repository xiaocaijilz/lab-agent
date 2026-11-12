package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.RepairAcceptRequest;
import com.lab.booking.dto.request.RepairAssignRequest;
import com.lab.booking.dto.request.RepairCompleteRequest;
import com.lab.booking.dto.request.RepairCreateRequest;
import com.lab.booking.dto.request.RepairFaultCountRequest;
import com.lab.booking.dto.request.RepairProgressRequest;
import com.lab.booking.dto.request.RepairRejectRequest;
import com.lab.booking.dto.request.RepairStartRequest;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.dto.response.RepairAcceptOut;
import com.lab.booking.dto.response.RepairCompleteOut;
import com.lab.booking.dto.response.RepairDetailOut;
import com.lab.booking.dto.response.RepairLogOut;
import com.lab.booking.dto.response.RepairOut;
import com.lab.booking.dto.response.RepairSummaryOut;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.EquipmentRepair;
import com.lab.booking.entity.FileEntity;
import com.lab.booking.entity.Lab;
import com.lab.booking.entity.RepairLog;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.BookingMapper;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.EquipmentRepairMapper;
import com.lab.booking.mapper.FileMapper;
import com.lab.booking.mapper.LabMapper;
import com.lab.booking.mapper.RepairLogMapper;
import com.lab.booking.mapper.UserMapper;
import com.lab.booking.ws.NotificationService;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.List;

/**
 * ㉕ 设备报修与维修业务（状态机 + 设备停用联动）。
 *
 * 状态机（裸 Integer，项目惯例同 Booking 五态）：
 *   0=待受理 → 1=已受理 / 4=已驳回；1=已受理 → 2=维修中；2=维修中 → 3=已完成。
 *   结束态（3/4）不可再改（文档 7.5："如需重新维修，应新建报修单"）。
 * 每个动作 = 条件更新（WHERE id=? AND status=旧值，影响 0 行即并发冲突/状态
 * 已变）+ 一条 repair_log 追加，@Transactional 保证一致性（文档 7.5）。
 * 事务内不做 AI/文件 IO，只有单行更新——文档 12 节的安全要求天然满足。
 *
 * 两个核心业务规则（设计见计划文档 ㉕ 与需求文档 6 节）：
 *  1. 一设备一未结束工单：数据库级唯一索引 uk_open_equip 硬保证（生成列），
 *     服务层前置检查负责友好文案（带现有工单号），索引兜底并发。
 *  2. 设备恢复条件：受理勾选停用 → equipment.status=0 + disable_reason=本单ID；
 *     完成勾选恢复 → WHERE disable_reason=本单ID 条件更新。只有"因本单停用"
 *     才自动恢复——人工停用/其他原因绝不动设备状态（文档 6.5）。
 */
@Service
public class RepairService {

    /** 状态常量（与 equipment_repair.status 注释一一对应） */
    static final int ST_PENDING = 0;
    static final int ST_ACCEPTED = 1;
    static final int ST_IN_PROGRESS = 2;
    static final int ST_COMPLETED = 3;
    static final int ST_REJECTED = 4;
    /** ㉗·续 追加报修单专属状态：5=待确认追加（学生撞他人未结束工单转的单），
     *  6=已并入（管理员采纳，fault_count 已合并进原单，结束态）。
     *  5/6 不带入 uk_open_equip 生成列（只有 0/1/2 占位），不占工单名额 */
    static final int ST_APPEND_PENDING = 5;
    static final int ST_APPEND_MERGED = 6;

    /** 日志动作类型（repair_log.action_type） */
    static final String ACT_SUBMIT = "SUBMIT";
    static final String ACT_ACCEPT = "ACCEPT";
    static final String ACT_REJECT = "REJECT";
    static final String ACT_ASSIGN = "ASSIGN";
    static final String ACT_START = "START";
    static final String ACT_PROGRESS = "PROGRESS";
    static final String ACT_COMPLETE = "COMPLETE";
    static final String ACT_ADJUST_FAULT = "ADJUST_FAULT";
    /** ㉗·续 采纳追加报修（原单 fault_count 合并 + 追加单 5→6，双单各记一条） */
    static final String ACT_MERGE_APPEND = "MERGE_APPEND";

    private static final DateTimeFormatter DAY = DateTimeFormatter.ofPattern("yyyy-MM-dd");

    private final EquipmentRepairMapper repairMapper;
    private final RepairLogMapper repairLogMapper;
    private final EquipmentMapper equipmentMapper;
    private final LabMapper labMapper;
    private final UserMapper userMapper;
    private final FileMapper fileMapper;
    private final BookingMapper bookingMapper;
    private final EquipmentService equipmentService;
    private final NotificationService notificationService;

    public RepairService(EquipmentRepairMapper repairMapper, RepairLogMapper repairLogMapper,
                         EquipmentMapper equipmentMapper, LabMapper labMapper, UserMapper userMapper,
                         FileMapper fileMapper, BookingMapper bookingMapper,
                         EquipmentService equipmentService, NotificationService notificationService) {
        this.repairMapper = repairMapper;
        this.repairLogMapper = repairLogMapper;
        this.equipmentMapper = equipmentMapper;
        this.labMapper = labMapper;
        this.userMapper = userMapper;
        this.fileMapper = fileMapper;
        this.bookingMapper = bookingMapper;
        this.equipmentService = equipmentService;
        this.notificationService = notificationService;
    }

    // ------------------------------------------------------------------
    // 学生接口
    // ------------------------------------------------------------------

    /** 提交报修：新单一律待受理（0）。不自动停用设备——报修可能只是咨询，
     *  是否停用由管理员受理时判断（文档 6.2）。
     *  ㉗·续 追加报修单：撞上"别人的"未结束工单时不再 400 吞掉——转成待确认
     *  追加单（5）挂到原单下，管理员在原单详情采纳（fault_count 合并）或驳回；
     *  撞上自己的工单维持原 400（同一人重复报修没有新信息量）。 */
    @Transactional
    public Result<RepairOut> submit(RepairCreateRequest data, User reporter) {
        Equipment equipment = equipmentMapper.selectById(data.equipmentId());
        if (equipment == null) {
            throw new BusinessException(404, "设备不存在");
        }

        // ㉗·续 影响台数：学生发现坏了多少台填多少（缺省 1），上限=设备库存。
        // 撞工单转追加单时，这个数是管理员采纳时合并进原单的台数
        int faultCount = data.faultCount() != null ? data.faultCount() : 1;
        int quantity = equipment.getQuantity() != null ? equipment.getQuantity() : 0;
        if (faultCount < 1 || faultCount > quantity) {
            throw new BusinessException(400, "影响台数需在 1 到库存（" + quantity + " 台）之间");
        }

        // 一设备一未结束工单：撞单分流（见方法注释）
        EquipmentRepair existing = findOpenByEquipment(data.equipmentId());
        if (existing != null) {
            if (existing.getReporterId().equals(reporter.getId())) {
                throw new BusinessException(400, duplicateMessage(existing));
            }
            return Result.success(submitAppend(data, equipment, reporter, existing, faultCount));
        }

        EquipmentRepair repair = new EquipmentRepair();
        repair.setEquipmentId(data.equipmentId());
        repair.setLabId(equipment.getLabId()); // 实验室快照：以服务端设备归属为准
        repair.setReporterId(reporter.getId());
        repair.setFaultType(data.faultType());
        repair.setDescription(data.description());
        repair.setPriority(data.priority() != null ? data.priority() : 0);
        repair.setFaultCount(faultCount); // ㉗ 学生填的台数；受理时管理员可再改
        repair.setStatus(ST_PENDING);
        try {
            repairMapper.insert(repair);
        } catch (DuplicateKeyException e) {
            // 并发兜底：前置检查通过后另一请求抢先插入 → 唯一索引拦截。
            // 事务已被标记回滚？本方法捕获异常不向外抛，Spring 不标记回滚，
            // 下面的查询在事务内完成、正常返回
            EquipmentRepair winner = findOpenByEquipment(data.equipmentId());
            if (winner != null && !winner.getReporterId().equals(reporter.getId())) {
                return Result.success(submitAppend(data, equipment, reporter, winner, faultCount));
            }
            throw new BusinessException(400, duplicateMessage(winner));
        }

        // 图片归属本单：只挂"自己上传且还没挂过单"的文件（防把别人的图挂到自己单上）
        if (data.fileIds() != null && !data.fileIds().isEmpty()) {
            fileMapper.update(null, new LambdaUpdateWrapper<FileEntity>()
                    .in(FileEntity::getId, data.fileIds())
                    .eq(FileEntity::getUploaderId, reporter.getId())
                    .isNull(FileEntity::getRepairId)
                    .set(FileEntity::getRepairId, repair.getId())
                    .set(FileEntity::getUpdateTime, LocalDateTime.now()));
        }

        insertLog(repair.getId(), reporter.getId(), ACT_SUBMIT, null, ST_PENDING, null);
        return Result.success(toOut(repair, equipment.getName(),
                labNameOf(repair.getLabId()), reporter.getName(), reporter.getAccount(), null));
    }

    /**
     * ㉗·续 撞他人未结束工单 → 转"待确认追加"单（5）挂到原单下。
     * 防 spam：同一学生对同一原单最多一张待确认追加（已并入/已驳回后
     * 可再提交——管理员已经处理过，不是重复骚扰）。
     */
    private RepairOut submitAppend(RepairCreateRequest data, Equipment equipment,
            User reporter, EquipmentRepair parent, int faultCount) {
        long pending = repairMapper.selectCount(new LambdaQueryWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getParentId, parent.getId())
                .eq(EquipmentRepair::getReporterId, reporter.getId())
                .eq(EquipmentRepair::getStatus, ST_APPEND_PENDING));
        if (pending > 0) {
            throw new BusinessException(400, "你已提交过追加报修（待管理员确认），请勿重复提交");
        }

        EquipmentRepair append = new EquipmentRepair();
        append.setEquipmentId(data.equipmentId());
        append.setLabId(equipment.getLabId());
        append.setReporterId(reporter.getId());
        append.setFaultType(data.faultType());
        append.setDescription(data.description());
        append.setPriority(data.priority() != null ? data.priority() : 0);
        append.setFaultCount(faultCount);
        append.setStatus(ST_APPEND_PENDING);
        append.setParentId(parent.getId());
        repairMapper.insert(append);

        if (data.fileIds() != null && !data.fileIds().isEmpty()) {
            fileMapper.update(null, new LambdaUpdateWrapper<FileEntity>()
                    .in(FileEntity::getId, data.fileIds())
                    .eq(FileEntity::getUploaderId, reporter.getId())
                    .isNull(FileEntity::getRepairId)
                    .set(FileEntity::getRepairId, append.getId())
                    .set(FileEntity::getUpdateTime, LocalDateTime.now()));
        }

        insertLog(append.getId(), reporter.getId(), ACT_SUBMIT, null, ST_APPEND_PENDING,
                "追加报修（挂靠报修单 #" + parent.getId() + "）");
        return toOut(append, equipment.getName(), labNameOf(append.getLabId()),
                reporter.getName(), reporter.getAccount(), null);
    }

    /** 我的报修列表（本人归属由 reporter_id 过滤，天然无越权） */
    public Result<PageData<RepairOut>> listMy(long page, long pageSize, Integer status, User user) {
        IPage<RepairOut> p = repairMapper.selectPageMy(new Page<>(page, pageSize), user.getId(), status);
        return Result.success(new PageData<>(p.getTotal(), p.getRecords()));
    }

    /** 我的报修详情：归属校验，别人的单 404（不暴露存在性） */
    public Result<RepairDetailOut> myDetail(Long repairId, User user) {
        EquipmentRepair repair = repairMapper.selectById(repairId);
        if (repair == null || !repair.getReporterId().equals(user.getId())) {
            throw new BusinessException(404, "报修单不存在");
        }
        return Result.success(detail(repair, false));
    }

    // ------------------------------------------------------------------
    // 管理员接口
    // ------------------------------------------------------------------

    /** 管理员报修列表：分页 + 六维筛选 + 关键词 */
    public Result<PageData<RepairOut>> listAdmin(long page, long pageSize, Integer status,
            Integer priority, Long labId, Long equipmentId, String keyword, String date) {
        // date 筛选：创建时间半开区间 [date, date+1)，对齐 booking admin/list 口径
        String dateStart = null;
        String dateEnd = null;
        if (date != null && !date.isBlank()) {
            LocalDate d;
            try {
                d = LocalDate.parse(date, DAY);
            } catch (DateTimeParseException e) {
                throw new BusinessException(400, "日期格式应为 YYYY-MM-DD");
            }
            dateStart = d.format(DAY);
            dateEnd = d.plusDays(1).format(DAY);
        }
        IPage<RepairOut> p = repairMapper.selectPageAdmin(new Page<>(page, pageSize),
                status, priority, labId, equipmentId, keyword, dateStart, dateEnd);
        return Result.success(new PageData<>(p.getTotal(), p.getRecords()));
    }

    /** 管理员报修详情（无归属限制） */
    public Result<RepairDetailOut> adminDetail(Long repairId) {
        EquipmentRepair repair = repairMapper.selectById(repairId);
        if (repair == null) {
            throw new BusinessException(404, "报修单不存在");
        }
        return Result.success(detail(repair, true));
    }

    /** 管理页顶部四态统计 */
    public Result<RepairSummaryOut> summary() {
        return Result.success(repairMapper.countSummary());
    }

    /** 受理：待受理（0）→ 已受理（1）。勾选"设备需停用"（默认勾选）则联动停用设备 */
    @Transactional
    public Result<RepairAcceptOut> accept(Long repairId, RepairAcceptRequest data, User operator) {
        EquipmentRepair repair = mustFind(repairId);
        requireStatus(repair, ST_PENDING, "受理");

        // 受理人（assignee）存在性校验：外键存在但 500 不友好，提前转 404
        String assigneeName = null;
        if (data.assigneeId() != null) {
            User assignee = userMapper.selectById(data.assigneeId());
            if (assignee == null) {
                throw new BusinessException(404, "负责人不存在");
            }
            assigneeName = assignee.getName();
        }

        // ㉗ 影响台数：缺省 1，上限=设备库存（部分停用；扣满即整型号不可约）
        int faultCount = data.faultCount() != null ? data.faultCount() : 1;
        Equipment equipment = equipmentMapper.selectById(repair.getEquipmentId());
        int quantity = equipment != null ? equipment.getQuantity() : 0;
        if (faultCount < 1 || faultCount > quantity) {
            throw new BusinessException(400, "影响台数需在 1 到库存（" + quantity + " 台）之间");
        }

        LocalDateTime now = LocalDateTime.now();
        LambdaUpdateWrapper<EquipmentRepair> uw = new LambdaUpdateWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getId, repairId)
                .eq(EquipmentRepair::getStatus, ST_PENDING)
                .set(EquipmentRepair::getStatus, ST_ACCEPTED)
                .set(EquipmentRepair::getFaultCount, faultCount)
                .set(EquipmentRepair::getAcceptedAt, now)
                .set(EquipmentRepair::getUpdateTime, now);
        if (data.acceptRemark() != null && !data.acceptRemark().isBlank()) {
            uw.set(EquipmentRepair::getAcceptRemark, data.acceptRemark());
        }
        if (data.assigneeId() != null) {
            uw.set(EquipmentRepair::getAssigneeId, data.assigneeId());
        }
        if (data.priority() != null) {
            uw.set(EquipmentRepair::getPriority, data.priority());
        }
        concurrentGuard(repairMapper.update(null, uw), "受理");

        insertLog(repairId, operator.getId(), ACT_ACCEPT, ST_PENDING, ST_ACCEPTED, data.acceptRemark());

        // 设备停用联动（默认勾选）：只有"当前可用的设备"才被本单置停用——
        // 设备本就被人工停着时不覆盖 disable_reason（谁停的谁负责恢复）。
        // ㉗·续 部分停用联动：只有影响台数扣满库存（fault_count >= quantity，
        // 整型号都坏）才整型号下线；部分停用时设备状态不动，剩余台数照常可约
        //（预约侧由 fault_count 数学接管），列表展示用派生字段"部分停用"徽标。
        String hint = null;
        if ((data.disableEquipment() == null || data.disableEquipment()) && faultCount >= quantity) {
            if (!equipmentService.disableForRepair(repair.getEquipmentId(), repairId)) {
                hint = "注意：设备当前已处于停用状态（停用原因非本单），本单不改变设备状态";
            }
        } else if ((data.disableEquipment() == null || data.disableEquipment()) && faultCount < quantity) {
            hint = "部分停用：该型号库存 " + quantity + " 台、影响 " + faultCount
                    + " 台，未整型号下线，剩余台数照常可约";
        }

        notificationService.notifyRepairStatus(repair, ST_ACCEPTED);
        return Result.success(new RepairAcceptOut(repairId, hint));
    }

    /** 驳回：待受理（0）→ 已驳回（4）；待确认追加（5）→ 已驳回（4）。
     *  原因必填（DTO 校验），不碰设备、不删记录。
     *  ㉗·续 驳回主单时级联驳回其名下待确认追加单——主单不复存在，
     *  追加单失去挂靠依据，不能留在"待确认"里卡死管理员 */
    @Transactional
    public Result<Void> reject(Long repairId, RepairRejectRequest data, User operator) {
        EquipmentRepair repair = mustFind(repairId);
        boolean isAppend = repair.getStatus() != null && repair.getStatus() == ST_APPEND_PENDING;
        if (!isAppend) {
            requireStatus(repair, ST_PENDING, "驳回");
        }

        concurrentGuard(repairMapper.update(null, new LambdaUpdateWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getId, repairId)
                .eq(EquipmentRepair::getStatus, isAppend ? ST_APPEND_PENDING : ST_PENDING)
                .set(EquipmentRepair::getStatus, ST_REJECTED)
                .set(EquipmentRepair::getRejectReason, data.rejectReason())
                .set(EquipmentRepair::getUpdateTime, LocalDateTime.now())), "驳回");

        insertLog(repairId, operator.getId(), ACT_REJECT,
                isAppend ? ST_APPEND_PENDING : ST_PENDING, ST_REJECTED, data.rejectReason());

        // 驳回主单级联：名下待确认追加单一并驳回（连同日志与通知，追加学生有知情权）
        if (!isAppend) {
            List<EquipmentRepair> appends = repairMapper.selectList(new LambdaQueryWrapper<EquipmentRepair>()
                    .eq(EquipmentRepair::getParentId, repairId)
                    .eq(EquipmentRepair::getStatus, ST_APPEND_PENDING));
            for (EquipmentRepair ap : appends) {
                repairMapper.update(null, new LambdaUpdateWrapper<EquipmentRepair>()
                        .eq(EquipmentRepair::getId, ap.getId())
                        .eq(EquipmentRepair::getStatus, ST_APPEND_PENDING)
                        .set(EquipmentRepair::getStatus, ST_REJECTED)
                        .set(EquipmentRepair::getRejectReason, "原报修单 #" + repairId + " 已驳回")
                        .set(EquipmentRepair::getUpdateTime, LocalDateTime.now()));
                insertLog(ap.getId(), operator.getId(), ACT_REJECT, ST_APPEND_PENDING,
                        ST_REJECTED, "原报修单 #" + repairId + " 已驳回，追加单随之驳回");
                notificationService.notifyRepairStatus(ap, ST_REJECTED);
            }
        }

        notificationService.notifyRepairStatus(repair, ST_REJECTED);
        return Result.success();
    }

    /** 分配维修负责人：仅已受理/维修中可分配，不流转状态 */
    @Transactional
    public Result<Void> assign(Long repairId, RepairAssignRequest data, User operator) {
        EquipmentRepair repair = mustFind(repairId);
        requireStatusIn(repair, "分配维修负责人");
        User assignee = userMapper.selectById(data.assigneeId());
        if (assignee == null) {
            throw new BusinessException(404, "负责人不存在");
        }

        concurrentGuard(repairMapper.update(null, new LambdaUpdateWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getId, repairId)
                .in(EquipmentRepair::getStatus, ST_ACCEPTED, ST_IN_PROGRESS)
                .set(EquipmentRepair::getAssigneeId, data.assigneeId())
                .set(EquipmentRepair::getUpdateTime, LocalDateTime.now())), "分配维修负责人");

        insertLog(repairId, operator.getId(), ACT_ASSIGN, null, null,
                "维修负责人：" + assignee.getName());
        return Result.success();
    }

    /** 开始维修：已受理（1）→ 维修中（2） */
    @Transactional
    public Result<Void> start(Long repairId, RepairStartRequest data, User operator) {
        EquipmentRepair repair = mustFind(repairId);
        requireStatus(repair, ST_ACCEPTED, "开始维修");

        concurrentGuard(repairMapper.update(null, new LambdaUpdateWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getId, repairId)
                .eq(EquipmentRepair::getStatus, ST_ACCEPTED)
                .set(EquipmentRepair::getStatus, ST_IN_PROGRESS)
                .set(EquipmentRepair::getUpdateTime, LocalDateTime.now())), "开始维修");

        insertLog(repairId, operator.getId(), ACT_START, ST_ACCEPTED, ST_IN_PROGRESS, data.content());
        notificationService.notifyRepairStatus(repair, ST_IN_PROGRESS);
        return Result.success();
    }

    /** 追加维修进度：仅已受理/维修中可追加，不流转状态（append-only 时间线） */
    @Transactional
    public Result<Void> addProgress(Long repairId, RepairProgressRequest data, User operator) {
        EquipmentRepair repair = mustFind(repairId);
        requireStatusIn(repair, "追加维修进度");

        insertLog(repairId, operator.getId(), ACT_PROGRESS, null, null, data.content());
        return Result.success();
    }

    /** ㉗ 调整影响台数：仅已受理/维修中可调（待受理在受理时填；结束态不可改）。
     *  先后发现新故障（同型号第二台也坏了）时管理员追加台数——预约侧有效库存
     *  立即按新值扣减，堵"受理后第二台才坏 → fault_count 少算"的 under-count 洞。
     *  不流转状态、不通知（台数调整不改学生可见的处理状态），记 ADJUST_FAULT 日志 */
    @Transactional
    public Result<Void> adjustFaultCount(Long repairId, RepairFaultCountRequest data, User operator) {
        EquipmentRepair repair = mustFind(repairId);
        requireStatusIn(repair, "调整影响台数");

        int newCount = data.faultCount() != null ? data.faultCount() : 1;
        Equipment equipment = equipmentMapper.selectById(repair.getEquipmentId());
        int quantity = equipment != null ? equipment.getQuantity() : 0;
        if (newCount < 1 || newCount > quantity) {
            throw new BusinessException(400, "影响台数需在 1 到库存（" + quantity + " 台）之间");
        }

        int oldCount = repair.getFaultCount() != null ? repair.getFaultCount() : 1;
        concurrentGuard(repairMapper.update(null, new LambdaUpdateWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getId, repairId)
                .in(EquipmentRepair::getStatus, ST_ACCEPTED, ST_IN_PROGRESS)
                .set(EquipmentRepair::getFaultCount, newCount)
                .set(EquipmentRepair::getUpdateTime, LocalDateTime.now())), "调整影响台数");

        insertLog(repairId, operator.getId(), ACT_ADJUST_FAULT, null, null,
                "影响台数：" + oldCount + " → " + newCount);
        return Result.success();
    }

    /** ㉗·续 采纳追加报修：原单须已受理/维修中（1/2），追加单须待确认（5）。
     *  合并 fault_count（上限=设备库存，超出 400——应驳回或先调整原单台数）、
     *  追加单 5→6、双日志、通知追加学生。条件更新防并发。
     *  不触发设备停用联动：台数变化由预约侧 fault_count 数学接管（扣满已整停，
     *  部分扣减不影响设备状态），避免"采纳"这一个动作既改台数又翻设备状态 */
    @Transactional
    public Result<Void> acceptAppend(Long repairId, Long appendId, User operator) {
        EquipmentRepair repair = mustFind(repairId);
        requireStatusIn(repair, "采纳追加报修");

        EquipmentRepair append = mustFind(appendId);
        if (append.getParentId() == null || !append.getParentId().equals(repairId)) {
            throw new BusinessException(400, "该追加报修单不挂靠本单");
        }
        requireStatus(append, ST_APPEND_PENDING, "采纳");

        Equipment equipment = equipmentMapper.selectById(repair.getEquipmentId());
        int quantity = equipment != null ? equipment.getQuantity() : 0;
        int appendCount = append.getFaultCount() != null ? append.getFaultCount() : 1;
        int newCount = (repair.getFaultCount() != null ? repair.getFaultCount() : 1) + appendCount;
        if (newCount > quantity) {
            throw new BusinessException(400, "合并后影响台数 " + newCount + " 台超过库存 "
                    + quantity + " 台，请先调整原单台数或驳回该追加");
        }

        concurrentGuard(repairMapper.update(null, new LambdaUpdateWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getId, repairId)
                .in(EquipmentRepair::getStatus, ST_ACCEPTED, ST_IN_PROGRESS)
                .set(EquipmentRepair::getFaultCount, newCount)
                .set(EquipmentRepair::getUpdateTime, LocalDateTime.now())), "采纳追加报修");

        concurrentGuard(repairMapper.update(null, new LambdaUpdateWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getId, appendId)
                .eq(EquipmentRepair::getStatus, ST_APPEND_PENDING)
                .set(EquipmentRepair::getStatus, ST_APPEND_MERGED)
                .set(EquipmentRepair::getUpdateTime, LocalDateTime.now())), "采纳追加报修");

        insertLog(appendId, operator.getId(), ACT_MERGE_APPEND, ST_APPEND_PENDING,
                ST_APPEND_MERGED, "追加台数已并入原单 #" + repairId + "（影响台数 +" + appendCount + "）");
        insertLog(repairId, operator.getId(), ACT_MERGE_APPEND, null, null,
                "采纳追加报修单 #" + appendId + "，影响台数 → " + newCount);

        notificationService.notifyAppendMerged(append, repair);
        return Result.success();
    }

    /** 确认维修完成：维修中（2）→ 已完成（3）。勾选"恢复可预约"（默认勾选）
     *  则按 disable_reason=本单ID 条件恢复设备——只有因本单停用的设备才恢复 */
    @Transactional
    public Result<RepairCompleteOut> complete(Long repairId, RepairCompleteRequest data, User operator) {
        EquipmentRepair repair = mustFind(repairId);
        requireStatus(repair, ST_IN_PROGRESS, "确认完成");

        // ㉗·续 有待确认追加单时拦截完成：追加单是"还有台数坏着"的新信息，
        // 必须先采纳或驳回再完成本单，否则追加学生的报修被无声吞掉
        long pendingAppends = repairMapper.selectCount(new LambdaQueryWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getParentId, repairId)
                .eq(EquipmentRepair::getStatus, ST_APPEND_PENDING));
        if (pendingAppends > 0) {
            throw new BusinessException(400, "本单还有 " + pendingAppends
                    + " 条待确认追加报修，请先采纳或驳回后再确认完成");
        }

        concurrentGuard(repairMapper.update(null, new LambdaUpdateWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getId, repairId)
                .eq(EquipmentRepair::getStatus, ST_IN_PROGRESS)
                .set(EquipmentRepair::getStatus, ST_COMPLETED)
                .set(EquipmentRepair::getRepairResult, data.repairResult())
                .set(EquipmentRepair::getCompletedAt, LocalDateTime.now())
                .set(EquipmentRepair::getUpdateTime, LocalDateTime.now())), "确认完成");

        insertLog(repairId, operator.getId(), ACT_COMPLETE, ST_IN_PROGRESS, ST_COMPLETED,
                data.repairResult());

        // 设备恢复联动（默认勾选）：restoreFromRepair 返回 false = 设备未被本单
        // 恢复（停用原因非本单/已被手动处理），只给提示不报错——报修单已正常完成
        String hint = null;
        if (data.restoreEquipment() == null || data.restoreEquipment()) {
            boolean restored = equipmentService.restoreFromRepair(repair.getEquipmentId(), repairId);
            if (!restored) {
                Equipment equipment = equipmentMapper.selectById(repair.getEquipmentId());
                if (equipment != null && equipment.getStatus() != 1) {
                    hint = "注意：设备仍为停用状态（停用原因非本单），未自动恢复，请到设备管理确认";
                }
            }
        }

        notificationService.notifyRepairStatus(repair, ST_COMPLETED);
        return Result.success(new RepairCompleteOut(repairId, hint));
    }

    // ------------------------------------------------------------------
    // 内部助手
    // ------------------------------------------------------------------

    /** 查单（不存在 404） */
    private EquipmentRepair mustFind(Long repairId) {
        EquipmentRepair repair = repairMapper.selectById(repairId);
        if (repair == null) {
            throw new BusinessException(404, "报修单不存在");
        }
        return repair;
    }

    /** 单状态校验：非期望状态给出逐态专属文案（对齐 BookingService 审核风格） */
    private void requireStatus(EquipmentRepair repair, int expected, String action) {
        if (repair.getStatus() == expected) {
            return;
        }
        String state = statusName(repair.getStatus());
        throw new BusinessException(400, "该报修单" + state + "，无法" + action);
    }

    /** 状态集合校验（分配/追加进度：仅 1/2 允许） */
    private void requireStatusIn(EquipmentRepair repair, String action) {
        if (repair.getStatus() == ST_ACCEPTED || repair.getStatus() == ST_IN_PROGRESS) {
            return;
        }
        throw new BusinessException(400, "该报修单" + statusName(repair.getStatus()) + "，无法" + action);
    }

    /** 条件更新影响 0 行 = 并发修改/状态已变：拒绝并提示刷新 */
    private void concurrentGuard(int affected, String action) {
        if (affected == 0) {
            throw new BusinessException(400, "报修单状态已变更，请刷新后重试（" + action + "）");
        }
    }

    private static String statusName(Integer status) {
        if (status == null) {
            return "状态未知";
        }
        return switch (status) {
            case ST_PENDING -> "待受理";
            case ST_ACCEPTED -> "已受理";
            case ST_IN_PROGRESS -> "维修中";
            case ST_COMPLETED -> "已完成";
            case ST_REJECTED -> "已驳回";
            case ST_APPEND_PENDING -> "待确认追加";
            case ST_APPEND_MERGED -> "已并入";
            default -> "状态未知";
        };
    }

    /** 查同设备的未结束工单（0/1/2 态），null=没有 */
    private EquipmentRepair findOpenByEquipment(Long equipmentId) {
        List<EquipmentRepair> open = repairMapper.selectList(new LambdaQueryWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getEquipmentId, equipmentId)
                .in(EquipmentRepair::getStatus, ST_PENDING, ST_ACCEPTED, ST_IN_PROGRESS)
                .orderByAsc(EquipmentRepair::getId)
                .last("LIMIT 1"));
        return open.isEmpty() ? null : open.get(0);
    }

    /**
     * ㉖ 预约侧联动查询：设备"已受理/维修中"（status 1/2）的工单——存在即不可预约。
     * 与 findOpenByEquipment 语义刻意不同：后者含待受理（0），供"防重复报修"用；
     * 预约侧只认受理后的工单——待受理只是"报告"，未经管理员确认不改变设备可用性
     * （报告≠下线：资产状态变更只能由责任人的受理动作触发，否则报修入口变成
     * 任何学生都能打的停用开关）。
     */
    public EquipmentRepair findActiveByEquipment(Long equipmentId) {
        List<EquipmentRepair> active = repairMapper.selectList(new LambdaQueryWrapper<EquipmentRepair>()
                .eq(EquipmentRepair::getEquipmentId, equipmentId)
                .in(EquipmentRepair::getStatus, ST_ACCEPTED, ST_IN_PROGRESS)
                .orderByAsc(EquipmentRepair::getId)
                .last("LIMIT 1"));
        return active.isEmpty() ? null : active.get(0);
    }

    /** ㉖ 报修占用文案（预约侧/审批侧共用核心，后缀由调用方拼） */
    public static String repairOpenMessage(EquipmentRepair r) {
        return "该设备有报修单 #" + r.getId() + " 正在处理中（状态：" + statusName(r.getStatus()) + "）";
    }

    /** 重复报修友好文案：带现有工单号与状态 */
    private static String duplicateMessage(EquipmentRepair existing) {
        String no = existing != null ? " #" + existing.getId() : "";
        String state = statusName(existing != null ? existing.getStatus() : null);
        return "该设备已有报修单" + no + "正在处理中（状态：" + state + "），请勿重复提交"
                + "；如故障信息不同，请等待本单结束后重新报修或联系管理员";
    }

    /** 组装详情：主单 + 时间线（含操作人姓名）+ 图片地址。
     *  withAppends=true（管理端）：附带本单名下的追加报修单（5/6）列表；
     *  学生端不返回——追加区是管理员的采纳/驳回工作台 */
    private RepairDetailOut detail(EquipmentRepair repair, boolean withAppends) {
        Equipment equipment = equipmentMapper.selectById(repair.getEquipmentId());
        String equipmentName = equipment != null && equipment.getName() != null ? equipment.getName() : "";
        String assigneeName = null;
        if (repair.getAssigneeId() != null) {
            User assignee = userMapper.selectById(repair.getAssigneeId());
            if (assignee != null) {
                assigneeName = assignee.getName();
            }
        }
        User reporter = userMapper.selectById(repair.getReporterId());
        RepairOut out = toOut(repair, equipmentName, labNameOf(repair.getLabId()),
                reporter != null ? reporter.getName() : "",
                reporter != null ? reporter.getAccount() : "", assigneeName);

        // 时间线按 id 正序（id 自增即时间序）；操作人姓名拼进节点
        List<RepairLogOut> logs = repairLogMapper.selectList(new LambdaQueryWrapper<RepairLog>()
                        .eq(RepairLog::getRepairId, repair.getId())
                        .orderByAsc(RepairLog::getId))
                .stream()
                .map(logEntry -> {
                    User operator = userMapper.selectById(logEntry.getOperatorId());
                    return new RepairLogOut(logEntry.getId(), logEntry.getActionType(),
                            logEntry.getOldStatus(), logEntry.getNewStatus(), logEntry.getContent(),
                            logEntry.getOperatorId(), operator != null ? operator.getName() : "",
                            logEntry.getCreateTime());
                })
                .toList();

        List<String> images = fileMapper.selectList(new LambdaQueryWrapper<FileEntity>()
                        .eq(FileEntity::getRepairId, repair.getId())
                        .orderByAsc(FileEntity::getId))
                .stream()
                .map(FileEntity::getUrl)
                .toList();

        // ㉖ 受理弹窗提示用：该设备未开始的预约数（待审核 1 + 已通过 2，日期未到）。
        // 受理停用不取消这些预约——管理员受理前该看到自己会波及谁
        long pendingBookings = bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                .eq(Booking::getEquipmentId, repair.getEquipmentId())
                .in(Booking::getStatus, 1, 2)
                .ge(Booking::getBookDate, LocalDate.now()));

        // ㉗ 影响台数与设备库存：前端展示 + 受理弹窗 el-input-number 的 max
        int faultCount = repair.getFaultCount() != null ? repair.getFaultCount() : 0;
        int equipmentQuantity = equipment != null ? equipment.getQuantity() : 0;

        // ㉗·续 追加报修单（仅管理端）：按 id 正序，附上报人姓名/账号
        List<RepairOut> appends = null;
        if (withAppends) {
            appends = repairMapper.selectList(new LambdaQueryWrapper<EquipmentRepair>()
                            .eq(EquipmentRepair::getParentId, repair.getId())
                            .orderByAsc(EquipmentRepair::getId))
                    .stream()
                    .map(ap -> toOut(ap, equipmentName, labNameOf(ap.getLabId()),
                            userNameOf(ap.getReporterId()), userAccountOf(ap.getReporterId()), null))
                    .toList();
        }
        return new RepairDetailOut(out, logs, images, (int) pendingBookings,
                faultCount, equipmentQuantity, appends);
    }

    private String userNameOf(Long userId) {
        User u = userMapper.selectById(userId);
        return u != null ? u.getName() : "";
    }

    private String userAccountOf(Long userId) {
        User u = userMapper.selectById(userId);
        return u != null ? u.getAccount() : "";
    }

    private String labNameOf(Long labId) {
        Lab lab = labMapper.selectById(labId);
        return lab != null ? lab.getName() : "";
    }

    private void insertLog(Long repairId, Long operatorId, String action,
            Integer oldStatus, Integer newStatus, String content) {
        RepairLog logEntry = new RepairLog();
        logEntry.setRepairId(repairId);
        logEntry.setOperatorId(operatorId);
        logEntry.setActionType(action);
        logEntry.setOldStatus(oldStatus);
        logEntry.setNewStatus(newStatus);
        logEntry.setContent(content);
        repairLogMapper.insert(logEntry);
    }

    static RepairOut toOut(EquipmentRepair repair, String equipmentName, String labName,
            String reporterName, String reporterAccount, String assigneeName) {
        return new RepairOut(repair.getId(), repair.getEquipmentId(), equipmentName,
                repair.getLabId(), labName, repair.getReporterId(), reporterName, reporterAccount,
                repair.getFaultType(), repair.getDescription(), repair.getPriority(),
                repair.getStatus(), repair.getAssigneeId(), assigneeName, repair.getAcceptRemark(),
                repair.getRejectReason(), repair.getRepairResult(), repair.getAcceptedAt(),
                repair.getCompletedAt(), repair.getCreateTime(), repair.getUpdateTime(),
                repair.getParentId(), null);
    }
}
