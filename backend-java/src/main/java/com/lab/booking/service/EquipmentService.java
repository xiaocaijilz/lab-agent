package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.AppCache;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.CacheKeys;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.EquipmentCreateRequest;
import com.lab.booking.dto.request.EquipmentUpdateRequest;
import com.lab.booking.dto.response.EquipmentOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.EquipmentRepair;
import com.lab.booking.entity.Lab;
import com.lab.booking.mapper.BookingMapper;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.EquipmentRepairMapper;
import com.lab.booking.mapper.LabMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 设备业务逻辑，1:1 对齐 services/equipment.py（错误文案逐字一致）。
 * 列表的 JOIN 分页在 EquipmentMapper.xml（一次查询同时拿到列表行 + 实验室信息）。
 * ④ 缓存：无 keyword 的列表走 AppCache——缓存整张 JOIN 表，labId 过滤 + 分页
 * 在 Java 侧做（全表几十行，翻页成本远低于重复 JOIN）；keyword 查询带 LIKE
 * 语义，留在数据库。写操作删 key 失效。
 */
@Service
public class EquipmentService {

    private final EquipmentMapper equipmentMapper;
    private final LabMapper labMapper;
    private final BookingMapper bookingMapper;
    private final EquipmentRepairMapper equipmentRepairMapper;
    private final AppCache appCache;
    private final Duration equipTtl;

    public EquipmentService(EquipmentMapper equipmentMapper, LabMapper labMapper,
                            BookingMapper bookingMapper, EquipmentRepairMapper equipmentRepairMapper,
                            AppCache appCache,
                            @Value("${app.cache.equip-ttl-seconds:600}") long equipTtlSeconds) {
        this.equipmentMapper = equipmentMapper;
        this.labMapper = labMapper;
        this.bookingMapper = bookingMapper;
        this.equipmentRepairMapper = equipmentRepairMapper;
        this.appCache = appCache;
        this.equipTtl = Duration.ofSeconds(equipTtlSeconds);
    }

    public Result<PageData<EquipmentOut>> listEquipment(long page, long pageSize,
            String keyword, Long labId) {
        String kw = keyword == null ? "" : keyword.strip();
        if (kw.isEmpty()) {
            // ④ 缓存热路径：无 keyword 时缓存整张 JOIN 表（selectAllWithLab 的
            // 查询列/排序与分页版逐字一致，字节对齐），labId 过滤 + 分页在 Java
            // 侧做，与 SQL WHERE lab_id + LIMIT 语义一致
            List<EquipmentOut> all = appCache.getOrLoadList(CacheKeys.EQUIP_ALL, equipTtl,
                    equipmentMapper::selectAllWithLab, EquipmentOut.class);
            List<EquipmentOut> filtered = labId == null ? all
                    : all.stream().filter(e -> labId.equals(e.getLabId())).toList();
            PageData<EquipmentOut> pageData = PageData.of(filtered, page, pageSize);
            // ㉗·续 缓存对象不可写（subList 视图会污染缓存里的整表行）：
            // 拷贝本页记录再富化维修中台数——富化在缓存之后做，报修变化即时可见
            List<EquipmentOut> records = new ArrayList<>(pageData.items());
            enrichRepairFault(records);
            return Result.success(new PageData<>(pageData.total(), records));
        }

        // keyword 查询：LIKE 语义（四列 OR、%/_ 通配符）留在数据库，不进缓存
        IPage<EquipmentOut> p = equipmentMapper.selectPageWithLab(
                new Page<>(page, pageSize), labId, kw.isEmpty() ? null : kw);
        enrichRepairFault(p.getRecords());
        return Result.success(new PageData<>(p.getTotal(), p.getRecords()));
    }

    /**
     * ㉗·续 富化"维修中台数"：批量查本页设备未结束工单（已受理/维修中）的
     * fault_count，一设备一未结束工单（唯一索引）保证至多一行，fault 为 null
     * 的存量行按 1 台兜底。部分停用徽标/预约按钮禁用条件的唯一数据源。
     */
    private void enrichRepairFault(List<EquipmentOut> outs) {
        if (outs == null || outs.isEmpty()) {
            return;
        }
        List<Long> ids = outs.stream().map(EquipmentOut::getId).toList();
        Map<Long, Integer> faultByEquip = new HashMap<>();
        equipmentRepairMapper.selectList(new LambdaQueryWrapper<EquipmentRepair>()
                        .in(EquipmentRepair::getEquipmentId, ids)
                        .in(EquipmentRepair::getStatus, RepairService.ST_ACCEPTED, RepairService.ST_IN_PROGRESS))
                .forEach(r -> faultByEquip.merge(r.getEquipmentId(),
                        r.getFaultCount() != null ? r.getFaultCount() : 1, Integer::sum));
        outs.forEach(o -> o.setRepairFaultCount(faultByEquip.getOrDefault(o.getId(), 0)));
    }

    public Result<EquipmentOut> createEquipment(EquipmentCreateRequest data) {
        // 外键 lab_id：不查的话，落库时 MySQL 外键约束会把"实验室不存在"变成
        // IntegrityError（500），提前查掉转成友好的 404
        Lab lab = labMapper.selectById(data.labId());
        if (lab == null) {
            throw new BusinessException(404, "实验室不存在");
        }
        // 设备数量 ≤ 实验室容量：库存高于房间物理容量没有意义
        //（预约侧的聚合容量规则也依赖这条数据约束）
        if (data.quantity() > lab.getCapacity()) {
            throw new BusinessException(400, "设备数量不能超过实验室容量（" + lab.getCapacity() + " 台）");
        }

        // status 请求体里没有：新建一律正常（1）。equipment 表无唯一约束，查重不需要
        Equipment equip = new Equipment();
        equip.setLabId(data.labId());
        equip.setName(data.name());
        equip.setSpec(data.spec());
        equip.setQuantity(data.quantity());
        equip.setDescription(data.description());
        equip.setImg(data.img());
        equip.setStatus(1);
        equipmentMapper.insert(equip);
        // 失效设备列表缓存：下次读回源重建（实验室缓存不含设备字段，无需失效）
        appCache.invalidate(CacheKeys.EQUIP_ALL);
        return Result.success(toOut(equip, lab));
    }

    public Result<EquipmentOut> updateEquipment(Long equipId, EquipmentUpdateRequest data) {
        Equipment equip = equipmentMapper.selectById(equipId);
        if (equip == null) {
            throw new BusinessException(404, "设备不存在或已被删除");
        }

        // 状态的合法值校验（schema 只限制了类型，取值在服务层把关）
        if (data.status() != null && data.status() != 0 && data.status() != 1) {
            throw new BusinessException(400, "状态不合法");
        }

        // 改了所属实验室：新实验室必须存在（404）；已有预约记录时不允许换——
        // 预约行存的是预约当时的 lab_id，设备挪走后历史预约里显示的实验室
        // 会和设备实际所属对不上
        if (data.labId() != null) {
            if (labMapper.selectById(data.labId()) == null) {
                throw new BusinessException(404, "实验室不存在");
            }
            if (!data.labId().equals(equip.getLabId())
                    && bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                            .eq(Booking::getEquipmentId, equipId)) > 0) {
                throw new BusinessException(400, "该设备已有预约记录，暂不可更换所属实验室");
            }
        }

        // 设备数量 ≤ 实验室容量：数量或所属实验室任一变化都按目标实验室重新校验
        //（换到更小的实验室时，带上旧的超标库存一起拦）
        Lab targetLab = labMapper.selectById(data.labId() != null ? data.labId() : equip.getLabId());
        int newQuantity = data.quantity() != null ? data.quantity() : equip.getQuantity();
        if (newQuantity > targetLab.getCapacity()) {
            throw new BusinessException(400, "设备数量不能超过实验室容量（" + targetLab.getCapacity() + " 台）");
        }

        LambdaUpdateWrapper<Equipment> uw = new LambdaUpdateWrapper<Equipment>()
                .eq(Equipment::getId, equipId)
                .set(Equipment::getUpdateTime, LocalDateTime.now());
        if (data.labId() != null) {
            uw.set(Equipment::getLabId, data.labId());
        }
        if (data.name() != null) {
            uw.set(Equipment::getName, data.name());
        }
        if (data.spec() != null) {
            uw.set(Equipment::getSpec, data.spec());
        }
        if (data.quantity() != null) {
            uw.set(Equipment::getQuantity, data.quantity());
        }
        if (data.status() != null) {
            uw.set(Equipment::getStatus, data.status());
            // ㉕ 管理员手动改状态 = 最终裁决：清掉报修停用标记。
            // 后果：对应报修单完成时 restoreFromRepair 条件不再命中（0 行），
            // 只给提示不报错——设备从此由管理员接管，不会被报修流程自动动。
            uw.set(Equipment::getDisableReason, null);
        }
        // description / img："传了字段就以传的值为准"，空串 = 清空（写回 null）
        if (data.description() != null) {
            uw.set(Equipment::getDescription, data.description().isEmpty() ? null : data.description());
        }
        if (data.img() != null) {
            uw.set(Equipment::getImg, data.img().isEmpty() ? null : data.img());
        }
        equipmentMapper.update(null, uw);

        // 失效设备列表缓存（改字段/换实验室都影响列表行与内嵌的 lab_* 字段）
        appCache.invalidate(CacheKeys.EQUIP_ALL);
        // 回填实验室信息：上面刚校验过 lab 存在，这里查不到的空值兜底对齐 Python
        Equipment fresh = equipmentMapper.selectById(equipId);
        return Result.success(toOut(fresh, labMapper.selectById(fresh.getLabId())));
    }

    public Result<Void> deleteEquipment(Long equipId) {
        Equipment equip = equipmentMapper.selectById(equipId);
        if (equip == null) {
            throw new BusinessException(404, "设备不存在或已被删除");
        }

        // 预约可以挂在设备上（booking.equipment_id 外键，RESTRICT）：删有预约记录的
        // 设备会被 MySQL 挡下（500），先查一遍给友好的 400。查的是"有没有预约记录"
        // 而不是"有没有生效预约"——已取消的预约行也占着外键引用，一样会挡住删除
        if (bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                .eq(Booking::getEquipmentId, equipId)) > 0) {
            throw new BusinessException(400, "该设备已有预约记录，暂不可删除");
        }

        equipmentMapper.deleteById(equipId);
        appCache.invalidate(CacheKeys.EQUIP_ALL);
        return Result.success();
    }

    /**
     * ㉕ 报修受理联动：把设备置停用（status=0），停用原因=报修单ID。
     * 只在设备当前可用（status=1）时执行——设备本就被人工停着时不覆盖
     * disable_reason（谁停的谁负责恢复）。返回 false=未执行（调用方给提示）。
     */
    public boolean disableForRepair(Long equipmentId, Long repairId) {
        int affected = equipmentMapper.update(null, new LambdaUpdateWrapper<Equipment>()
                .eq(Equipment::getId, equipmentId)
                .eq(Equipment::getStatus, 1)
                .set(Equipment::getStatus, 0)
                .set(Equipment::getDisableReason, repairId)
                .set(Equipment::getUpdateTime, LocalDateTime.now()));
        if (affected > 0) {
            appCache.invalidate(CacheKeys.EQUIP_ALL);
        }
        return affected > 0;
    }

    /**
     * ㉕ 报修完成联动：按 disable_reason=报修单ID 条件恢复设备（status=1）。
     * 只有"因本单停用"才恢复——人工停用（disable_reason 为 NULL 或其他单）
     * 条件不命中（0 行），设备状态绝不被报修流程误动。返回 false=未恢复。
     */
    public boolean restoreFromRepair(Long equipmentId, Long repairId) {
        int affected = equipmentMapper.update(null, new LambdaUpdateWrapper<Equipment>()
                .eq(Equipment::getId, equipmentId)
                .eq(Equipment::getStatus, 0)
                .eq(Equipment::getDisableReason, repairId)
                .set(Equipment::getStatus, 1)
                .set(Equipment::getDisableReason, null)
                .set(Equipment::getUpdateTime, LocalDateTime.now()));
        if (affected > 0) {
            appCache.invalidate(CacheKeys.EQUIP_ALL);
        }
        return affected > 0;
    }

    static EquipmentOut toOut(Equipment equip, Lab lab) {
        // lab 传 null 时填空值——防御性兜底（lab_id 是外键且刚校验过存在，正常不可能为 None）
        EquipmentOut out = new EquipmentOut(
                equip.getId(), equip.getLabId(),
                lab != null ? lab.getName() : "",
                lab != null ? lab.getLocation() : "",
                lab != null ? lab.getCapacity() : 0,
                lab != null ? lab.getOpenTime() : "",
                lab != null ? lab.getCloseTime() : "",
                equip.getName(), equip.getSpec(), equip.getQuantity(),
                equip.getDescription(), equip.getImg(), equip.getStatus(),
                equip.getDisableReason(), equip.getCreateTime());
        // ㉗·续 单条响应（新建/更新/详情）没有列表富化路径，维修中台数置 0
        out.setRepairFaultCount(0);
        return out;
    }
}
