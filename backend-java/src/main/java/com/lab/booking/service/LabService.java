package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.AppCache;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.CacheKeys;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.LabCreateRequest;
import com.lab.booking.dto.request.LabUpdateRequest;
import com.lab.booking.dto.response.LabOption;
import com.lab.booking.dto.response.LabOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.Lab;
import com.lab.booking.mapper.BookingMapper;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.LabMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 实验室业务逻辑，1:1 对齐 services/lab.py（错误文案逐字一致）。
 * 注意：/api/lab/student 与管理员 /api/lab/list 走同一个 listLabs——停用的
 * 实验室也返回（前端贴"停用"角标、预约按钮禁用），不做 status 过滤。
 * ④ 缓存：列表/选项/详情三个读热路径走 AppCache（整表缓存 + Java 分页，
 * 穿透/击穿/雪崩三件套与 Redis 降级都在 AppCache）；写操作删 key 失效。
 * keyword 查询带 LIKE 语义，不走缓存。
 */
@Service
public class LabService {

    private final LabMapper labMapper;
    private final EquipmentMapper equipmentMapper;
    private final BookingMapper bookingMapper;
    private final AppCache appCache;
    private final Duration labTtl;

    public LabService(LabMapper labMapper, EquipmentMapper equipmentMapper, BookingMapper bookingMapper,
                      AppCache appCache,
                      @Value("${app.cache.lab-ttl-seconds:600}") long labTtlSeconds) {
        this.labMapper = labMapper;
        this.equipmentMapper = equipmentMapper;
        this.bookingMapper = bookingMapper;
        this.appCache = appCache;
        this.labTtl = Duration.ofSeconds(labTtlSeconds);
    }

    public Result<PageData<LabOut>> listLabs(long page, long pageSize, String keyword) {
        // 关键词 None / 空串 / 全空格都按"不筛选"处理（对齐 Python strip 后判空）
        String kw = keyword == null ? "" : keyword.strip();
        if (kw.isEmpty()) {
            // ④ 缓存热路径：无 keyword 的列表（学生首页/管理员列表的最热入口）
            // 缓存整表 + Java 分页。实验室全表几十行，整表缓存的内存成本远低于
            // 每次翻页的 COUNT + SELECT 开销；排序与数据库路径一致（见 loader）
            List<LabOut> all = appCache.getOrLoadList(CacheKeys.LAB_ALL, labTtl,
                    () -> labMapper.selectList(new LambdaQueryWrapper<Lab>()
                                    .orderByDesc(Lab::getCreateTime).orderByDesc(Lab::getId))
                            .stream().map(this::toOut).toList(),
                    LabOut.class);
            return Result.success(PageData.of(all, page, pageSize));
        }

        // keyword 查询：LIKE 语义（%/_ 通配符、三列 OR）留在数据库，不进缓存
        LambdaQueryWrapper<Lab> qw = new LambdaQueryWrapper<>();
        qw.and(w -> w.like(Lab::getName, kw)
                .or().like(Lab::getLocation, kw)
                .or().like(Lab::getDescription, kw));
        qw.orderByDesc(Lab::getCreateTime).orderByDesc(Lab::getId);

        Page<Lab> p = labMapper.selectPage(new Page<>(page, pageSize), qw);
        List<LabOut> items = p.getRecords().stream().map(this::toOut).toList();
        return Result.success(new PageData<>(p.getTotal(), items));
    }

    public Result<List<LabOption>> listOptions() {
        // 下拉框要一次看全：不分页；只要 id + name，按名字排序（对齐 Python）
        List<LabOption> options = appCache.getOrLoadList(CacheKeys.LAB_OPTIONS, labTtl,
                () -> labMapper.selectList(new LambdaQueryWrapper<Lab>()
                                .select(Lab::getId, Lab::getName)
                                .orderByAsc(Lab::getName))
                        .stream()
                        .map(l -> new LabOption(l.getId(), l.getName()))
                        .toList(),
                LabOption.class);
        return Result.success(options);
    }

    public Result<LabOut> getLab(Long labId) {
        // 查无此实验室时 loader 返回 null → AppCache 写短 TTL 空值标记（穿透防护），
        // 404 仍照常抛出，文案不变
        LabOut out = appCache.getOrLoad(CacheKeys.LAB_PREFIX + labId, labTtl,
                () -> {
                    Lab lab = labMapper.selectById(labId);
                    return lab == null ? null : toOut(lab);
                },
                LabOut.class);
        if (out == null) {
            throw new BusinessException(404, "实验室不存在或已被删除");
        }
        return Result.success(out);
    }

    public Result<LabOut> createLab(LabCreateRequest data) {
        // HH:mm 定长补零，"08:00" < "18:00" 的字符串比较就是时间先后（格式由 schema 兜底）
        if (data.closeTime().compareTo(data.openTime()) <= 0) {
            throw new BusinessException(400, "关闭时间必须晚于开放时间");
        }

        // status 请求体里没有：新建一律开放（1）。lab 表无唯一约束，查重不需要
        Lab lab = new Lab();
        lab.setName(data.name());
        lab.setDescription(data.description());
        lab.setImg(data.img());
        lab.setLocation(data.location());
        lab.setCapacity(data.capacity());
        lab.setOpenTime(data.openTime());
        lab.setCloseTime(data.closeTime());
        lab.setStatus(1);
        labMapper.insert(lab);
        // 失效列表/选项缓存：下次读回源重建。新实验室还没有设备，
        // 设备缓存里不会有它的 lab_* 字段，无需失效
        appCache.invalidate(CacheKeys.LAB_ALL, CacheKeys.LAB_OPTIONS);
        return Result.success(toOut(lab));
    }

    public Result<LabOut> updateLab(Long labId, LabUpdateRequest data) {
        Lab lab = labMapper.selectById(labId);
        if (lab == null) {
            throw new BusinessException(404, "实验室不存在或已被删除");
        }

        // 状态的合法值校验（schema 只限制了类型，取值在服务层把关）
        if (data.status() != null && data.status() != 0 && data.status() != 1) {
            throw new BusinessException(400, "状态不合法");
        }

        // 时间校验：合并新旧值后再比——只改一个时间字段时，拿"改了的值"和
        // "库里的旧值"拼成完整一对，否则会拿新关闭时间去比旧开放时间
        String newOpen = data.openTime() != null ? data.openTime() : lab.getOpenTime();
        String newClose = data.closeTime() != null ? data.closeTime() : lab.getCloseTime();
        if (newClose.compareTo(newOpen) <= 0) {
            throw new BusinessException(400, "关闭时间必须晚于开放时间");
        }

        LambdaUpdateWrapper<Lab> uw = new LambdaUpdateWrapper<Lab>()
                .eq(Lab::getId, labId)
                .set(Lab::getUpdateTime, LocalDateTime.now());
        if (data.name() != null) {
            uw.set(Lab::getName, data.name());
        }
        if (data.location() != null) {
            uw.set(Lab::getLocation, data.location());
        }
        if (data.capacity() != null) {
            uw.set(Lab::getCapacity, data.capacity());
        }
        if (data.openTime() != null) {
            uw.set(Lab::getOpenTime, data.openTime());
        }
        if (data.closeTime() != null) {
            uw.set(Lab::getCloseTime, data.closeTime());
        }
        if (data.status() != null) {
            uw.set(Lab::getStatus, data.status());
        }
        // description / img："传了字段就以传的值为准"，空串 = 清空（写回 null）
        if (data.description() != null) {
            uw.set(Lab::getDescription, data.description().isEmpty() ? null : data.description());
        }
        if (data.img() != null) {
            uw.set(Lab::getImg, data.img().isEmpty() ? null : data.img());
        }
        labMapper.update(null, uw);

        // 失效相关缓存：列表/选项/本实验室详情，以及设备缓存——EquipmentOut
        // 内嵌 lab_* 五字段（名称/位置/容量/开放时间），改实验室会让它过期
        appCache.invalidate(CacheKeys.LAB_ALL, CacheKeys.LAB_OPTIONS,
                CacheKeys.LAB_PREFIX + labId, CacheKeys.EQUIP_ALL);
        return Result.success(toOut(labMapper.selectById(labId)));
    }

    public Result<Void> deleteLab(Long labId) {
        Lab lab = labMapper.selectById(labId);
        if (lab == null) {
            throw new BusinessException(404, "实验室不存在或已被删除");
        }

        // 还有设备挂靠时不让删：equipment.lab_id 外键（RESTRICT）会在删行时
        // 抛完整性异常（500），这里先查一遍转成友好的 400
        if (equipmentMapper.selectCount(new LambdaQueryWrapper<Equipment>()
                .eq(Equipment::getLabId, labId)) > 0) {
            throw new BusinessException(400, "该实验室下还有设备，请先删除设备");
        }

        // 有预约记录的实验室不让删：booking.lab_id 外键（RESTRICT）同样会挡删除，
        // 且预约是学生的使用记录，比设备更应该保留
        if (bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                .eq(Booking::getLabId, labId)) > 0) {
            throw new BusinessException(400, "该实验室已有预约记录，暂不可删除");
        }

        labMapper.deleteById(labId);
        // 失效相关缓存。删除前已确认本实验室无设备（EQUIP_ALL 不含它的行），
        // 仍一并失效：宁可多删不可漏删，删除是低频操作，多删一个 key 无成本
        appCache.invalidate(CacheKeys.LAB_ALL, CacheKeys.LAB_OPTIONS,
                CacheKeys.LAB_PREFIX + labId, CacheKeys.EQUIP_ALL);
        return Result.success();
    }

    LabOut toOut(Lab lab) {
        return new LabOut(lab.getId(), lab.getName(), lab.getDescription(), lab.getImg(),
                lab.getLocation(), lab.getCapacity(), lab.getOpenTime(), lab.getCloseTime(),
                lab.getStatus(), lab.getCreateTime());
    }
}
