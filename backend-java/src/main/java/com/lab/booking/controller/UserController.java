package com.lab.booking.controller;

import com.lab.booking.audit.AuditOperation;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.UserAdminUpdateRequest;
import com.lab.booking.dto.request.UserCreateRequest;
import com.lab.booking.dto.request.UserPasswordUpdateRequest;
import com.lab.booking.dto.request.UserUpdateRequest;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.dto.response.UserOut;
import com.lab.booking.handler.RequireAdmin;
import com.lab.booking.service.UserService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * 用户接口（对齐 api/user.py）：/me 系列登录即可；list / POST / PUT / DELETE 管理员专属。
 * 查询参数的约束（@Min/@Max/@Size）由类级 @Validated 触发，报错走 422 的
 * ConstraintViolationException 分支（文案对齐 Pydantic，见 GlobalExceptionHandler）。
 */
@Validated
@RestController
@RequestMapping("/api/user")
@Tag(name = "用户", description = "用户管理（管理员）")
public class UserController {

    private final UserService userService;

    public UserController(UserService userService) {
        this.userService = userService;
    }

    /** 当前登录用户信息（也顺便验证 token 是否有效） */
    @GetMapping("/me")
    public Result<UserOut> getMe() {
        return userService.getMe();
    }

    /** 修改当前登录用户的资料：传哪个字段改哪个 */
    @PutMapping("/me")
    public Result<UserOut> updateMe(@Valid @RequestBody UserUpdateRequest data) {
        return userService.updateMe(data);
    }

    /** 修改密码：验旧 → 查新 → 哈希落库 */
    @PutMapping("/me/password")
    public Result<UserOut> changePassword(@Valid @RequestBody UserPasswordUpdateRequest data) {
        return userService.changePassword(data);
    }

    /** 管理员分页查询用户列表 + 模糊搜索 */
    @RequireAdmin
    @GetMapping("/list")
    public Result<PageData<UserOut>> listUsers(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize,
            @RequestParam(value = "keyword", required = false) @Size(max = 50) String keyword) {
        return userService.listUsers(page, pageSize, keyword);
    }

    /** 管理员新增用户（默认头像） */
    @RequireAdmin
    @AuditOperation(module = "用户管理", action = "新增")
    @PostMapping("")
    public Result<UserOut> createUser(@Valid @RequestBody UserCreateRequest data) {
        return userService.createUser(data);
    }

    /** 管理员编辑用户：资料 / 角色 / 状态 / 重置密码（不收旧密码） */
    @RequireAdmin
    @AuditOperation(module = "用户管理", action = "编辑")
    @PutMapping("/{user_id}")
    public Result<UserOut> adminUpdateUser(@PathVariable("user_id") Long userId,
                                           @Valid @RequestBody UserAdminUpdateRequest data) {
        return userService.adminUpdateUser(userId, data);
    }

    /** 管理员删除用户（禁止删自己，有预约记录的不让删） */
    @RequireAdmin
    @AuditOperation(module = "用户管理", action = "删除")
    @DeleteMapping("/{user_id}")
    public Result<Void> deleteUser(@PathVariable("user_id") Long userId) {
        return userService.deleteUser(userId);
    }
}
