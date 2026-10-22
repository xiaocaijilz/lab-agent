package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.UserAdminUpdateRequest;
import com.lab.booking.dto.request.UserCreateRequest;
import com.lab.booking.dto.request.UserPasswordUpdateRequest;
import com.lab.booking.dto.request.UserUpdateRequest;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.dto.response.UserOut;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.FileEntity;
import com.lab.booking.entity.User;
import com.lab.booking.handler.UserContext;
import com.lab.booking.mapper.BookingMapper;
import com.lab.booking.mapper.FileMapper;
import com.lab.booking.mapper.UserMapper;
import com.lab.booking.util.PasswordUtil;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 用户业务逻辑，1:1 对齐 services/user.py（错误文案逐字一致）。
 * 部分更新一律走 LambdaUpdateWrapper 显式 .set()（.set(col, null) 清空），
 * 并手动 .set(updateTime)——update(null, wrapper) 不触发 MetaObjectHandler。
 */
@Service
public class UserService {

    private final UserMapper userMapper;
    private final BookingMapper bookingMapper;
    private final FileMapper fileMapper;
    private final PasswordUtil passwordUtil;

    @Value("${app.upload-dir}")
    private String uploadDir;

    public UserService(UserMapper userMapper, BookingMapper bookingMapper,
                       FileMapper fileMapper, PasswordUtil passwordUtil) {
        this.userMapper = userMapper;
        this.bookingMapper = bookingMapper;
        this.fileMapper = fileMapper;
        this.passwordUtil = passwordUtil;
    }

    public Result<UserOut> getMe() {
        return Result.success(AuthService.toOut(UserContext.get()));
    }

    public Result<UserOut> updateMe(UserUpdateRequest data) {
        User user = UserContext.get();

        // 邮箱/手机号有唯一约束：改之前先查有没有别人占用（同 Python，None=不改，空串照写）
        if (data.email() != null && isEmailTaken(data.email(), user.getId())) {
            throw new BusinessException(400, "该邮箱已被其他账号使用");
        }
        if (data.phone() != null && isPhoneTaken(data.phone(), user.getId())) {
            throw new BusinessException(400, "该手机号已被其他账号使用");
        }

        LambdaUpdateWrapper<User> uw = new LambdaUpdateWrapper<User>()
                .eq(User::getId, user.getId())
                .set(User::getUpdateTime, LocalDateTime.now());
        if (data.name() != null) {
            uw.set(User::getName, data.name());
        }
        if (data.email() != null) {
            uw.set(User::getEmail, data.email());
        }
        if (data.phone() != null) {
            uw.set(User::getPhone, data.phone());
        }
        if (data.avatar() != null) {
            uw.set(User::getAvatar, data.avatar());
        }
        userMapper.update(null, uw);

        return Result.success(AuthService.toOut(userMapper.selectById(user.getId())));
    }

    public Result<UserOut> changePassword(UserPasswordUpdateRequest data) {
        User user = UserContext.get();

        // 1. 旧密码必须和库里存的一致（库里是哈希，拿明文去 verify）
        if (!passwordUtil.matches(data.oldPassword(), user.getPassword())) {
            throw new BusinessException(400, "旧密码错误");
        }
        // 2. 新密码不能和旧密码相同（两个都是明文，直接比字符串）
        if (data.oldPassword().equals(data.newPassword())) {
            throw new BusinessException(400, "新密码不能与旧密码相同");
        }

        // 3. 哈希后落库
        userMapper.update(null, new LambdaUpdateWrapper<User>()
                .eq(User::getId, user.getId())
                .set(User::getPassword, passwordUtil.hash(data.newPassword()))
                .set(User::getUpdateTime, LocalDateTime.now()));

        return Result.success(AuthService.toOut(userMapper.selectById(user.getId())));
    }

    public Result<PageData<UserOut>> listUsers(long page, long pageSize, String keyword) {
        // 关键词 None / 空串 / 全空格都按"不筛选"处理（对齐 Python strip 后判空）
        LambdaQueryWrapper<User> qw = new LambdaQueryWrapper<>();
        String kw = keyword == null ? "" : keyword.strip();
        if (!kw.isEmpty()) {
            // 一个关键词同时 LIKE 四列；% 和 _ 按 LIKE 通配符处理（同 Python 取舍）
            qw.and(w -> w.like(User::getAccount, kw)
                    .or().like(User::getName, kw)
                    .or().like(User::getEmail, kw)
                    .or().like(User::getPhone, kw));
        }
        qw.orderByDesc(User::getCreateTime).orderByDesc(User::getId);

        Page<User> p = userMapper.selectPage(new Page<>(page, pageSize), qw);
        List<UserOut> items = p.getRecords().stream().map(AuthService::toOut).toList();
        return Result.success(new PageData<>(p.getTotal(), items));
    }

    public Result<UserOut> createUser(UserCreateRequest data) {
        // 角色合法值在服务层把关（schema 只限了长度）
        String role = data.role() == null ? "student" : data.role();
        if (!"student".equals(role) && !"admin".equals(role)) {
            throw new BusinessException(400, "角色不合法");
        }

        // 查重同 register 三文案
        if (userMapper.selectCount(new LambdaQueryWrapper<User>()
                .eq(User::getAccount, data.account())) > 0) {
            throw new BusinessException(400, "该账号已被注册");
        }
        if (data.email() != null && isEmailTaken(data.email(), null)) {
            throw new BusinessException(400, "该邮箱已被其他账号使用");
        }
        if (data.phone() != null && isPhoneTaken(data.phone(), null)) {
            throw new BusinessException(400, "该手机号已被其他账号使用");
        }

        // 初始密码绝不明文入库；status=1（新账号建出来就能用）；avatar 不设（默认头像）
        User user = new User();
        user.setAccount(data.account());
        user.setPassword(passwordUtil.hash(data.password()));
        user.setName(data.name());
        user.setRole(role);
        user.setEmail(data.email());
        user.setPhone(data.phone());
        user.setStatus(1);
        userMapper.insert(user);
        return Result.success(AuthService.toOut(user));
    }

    public Result<UserOut> adminUpdateUser(Long userId, UserAdminUpdateRequest data) {
        User user = userMapper.selectById(userId);
        if (user == null) {
            throw new BusinessException(404, "用户不存在或已被删除");
        }

        // 角色/状态合法值把关（schema 只限类型/长度）
        if (data.role() != null && !"student".equals(data.role()) && !"admin".equals(data.role())) {
            throw new BusinessException(400, "角色不合法");
        }
        if (data.status() != null && data.status() != 0 && data.status() != 1) {
            throw new BusinessException(400, "状态不合法");
        }

        LambdaUpdateWrapper<User> uw = new LambdaUpdateWrapper<User>()
                .eq(User::getId, userId)
                .set(User::getUpdateTime, LocalDateTime.now());

        // email/phone：传了字段就"以传的值为准"，空串=清空（写回 null）；查重排除自己
        if (data.email() != null) {
            if (!data.email().isEmpty() && isEmailTaken(data.email(), userId)) {
                throw new BusinessException(400, "该邮箱已被其他账号使用");
            }
            uw.set(User::getEmail, data.email().isEmpty() ? null : data.email());
        }
        if (data.phone() != null) {
            if (!data.phone().isEmpty() && isPhoneTaken(data.phone(), userId)) {
                throw new BusinessException(400, "该手机号已被其他账号使用");
            }
            uw.set(User::getPhone, data.phone().isEmpty() ? null : data.phone());
        }
        // password：传了（非 null）就哈希重置，绝不能写明文
        if (data.password() != null) {
            uw.set(User::getPassword, passwordUtil.hash(data.password()));
        }
        if (data.name() != null) {
            uw.set(User::getName, data.name());
        }
        if (data.role() != null) {
            uw.set(User::getRole, data.role());
        }
        if (data.status() != null) {
            uw.set(User::getStatus, data.status());
        }
        userMapper.update(null, uw);

        return Result.success(AuthService.toOut(userMapper.selectById(userId)));
    }

    @Transactional
    public Result<Void> deleteUser(Long userId) {
        User current = UserContext.get();
        User user = userMapper.selectById(userId);
        if (user == null) {
            throw new BusinessException(404, "用户不存在或已被删除");
        }

        // 不能删除当前登录的账号（删了自己，下一个请求直接 401 被踢下线）
        if (user.getId().equals(current.getId())) {
            throw new BusinessException(400, "不能删除当前登录的账号");
        }

        // 有预约记录的用户不让删（外键 RESTRICT 会在删用户时挡住）：
        // 预约是业务数据，不悄悄连带删除——提示学生先取消预约再来删
        if (bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                .eq(Booking::getUserId, userId)) > 0) {
            throw new BusinessException(400, "该用户还有预约记录，暂不可删除");
        }

        // 先清该用户上传过的文件（file.uploader_id 外键挡着，不清删不掉用户）：
        // 磁盘文件顺手删，删盘失败（Windows 文件被占用是常事）不拦删除——留下孤儿
        // 磁盘文件，总比"这个用户永远删不掉"危害小；DB 记录必须删干净
        List<FileEntity> files = fileMapper.selectList(new LambdaQueryWrapper<FileEntity>()
                .eq(FileEntity::getUploaderId, userId));
        for (FileEntity f : files) {
            try {
                Files.deleteIfExists(Paths.get(uploadDir, f.getStoredName()));
            } catch (IOException e) {
                // 删盘失败不拦删用户（同 Python 的 OSError pass）
            }
            fileMapper.deleteById(f.getId());
        }

        userMapper.deleteById(userId);
        return Result.success();
    }

    private boolean isEmailTaken(String email, Long excludeId) {
        return userMapper.selectCount(new LambdaQueryWrapper<User>()
                .eq(User::getEmail, email)
                .ne(excludeId != null, User::getId, excludeId)) > 0;
    }

    private boolean isPhoneTaken(String phone, Long excludeId) {
        return userMapper.selectCount(new LambdaQueryWrapper<User>()
                .eq(User::getPhone, phone)
                .ne(excludeId != null, User::getId, excludeId)) > 0;
    }
}
