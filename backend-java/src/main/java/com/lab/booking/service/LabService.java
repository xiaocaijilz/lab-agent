package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BusinessException;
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
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.List;

/**
 * 实验室业务逻辑，1:1 对齐 services/lab.py（错误文案逐字一致）。
 * 注意：/api/lab/student 与管理员 /api/lab/list 走同一个 listLabs——停用的
 * 实验室也返回（前端贴"停用"角标、预约按钮禁用），不做 status 过滤。
 */
@Service
public class LabService {

    private final LabMapper labMapper;
    private final EquipmentMapper equipmentMapper;
    private final BookingMapper bookingMapper;

    public LabService(LabMapper labMapper, EquipmentMapper equipmentMapper, BookingMapper bookingMapper) {
        this.labMapper = labMapper;
        this.equipmentMapper = equipmentMapper;
        this.bookingMapper = bookingMapper;
    }

    public Result<PageData<LabOut>> listLabs(long page, long pageSize, String keyword) {
        // 关键词 None / 空串 / 全空格都按"不筛选"处理（对齐 Python strip 后判空）
        LambdaQueryWrapper<Lab> qw = new LambdaQueryWrapper<>();
        String kw = keyword == null ? "" : keyword.strip();
        if (!kw.isEmpty()) {
            // 一个关键词同时 LIKE 三列；% 和 _ 按 LIKE 通配符处理（同 Python 取舍）
            qw.and(w -> w.like(Lab::getName, kw)
                    .or().like(Lab::getLocation, kw)
                    .or().like(Lab::getDescription, kw));
        }
        qw.orderByDesc(Lab::getCreateTime).orderByDesc(Lab::getId);

        Page<Lab> p = labMapper.selectPage(new Page<>(page, pageSize), qw);
        List<LabOut> items = p.getRecords().stream().map(this::toOut).toList();
        return Result.success(new PageData<>(p.getTotal(), items));
    }

    public Result<List<LabOption>> listOptions() {
        // 下拉框要一次看全：不分页；只要 id + name，按名字排序（对齐 Python）
        List<LabOption> options = labMapper.selectList(new LambdaQueryWrapper<Lab>()
                        .select(Lab::getId, Lab::getName)
                        .orderByAsc(Lab::getName))
                .stream()
                .map(l -> new LabOption(l.getId(), l.getName()))
                .toList();
        return Result.success(options);
    }

    public Result<LabOut> getLab(Long labId) {
        Lab lab = labMapper.selectById(labId);
        if (lab == null) {
            throw new BusinessException(404, "实验室不存在或已被删除");
        }
        return Result.success(toOut(lab));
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
        return Result.success();
    }

    LabOut toOut(Lab lab) {
        return new LabOut(lab.getId(), lab.getName(), lab.getDescription(), lab.getImg(),
                lab.getLocation(), lab.getCapacity(), lab.getOpenTime(), lab.getCloseTime(),
                lab.getStatus(), lab.getCreateTime());
    }
}
