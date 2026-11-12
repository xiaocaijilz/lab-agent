package com.lab.booking.service;

import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.dto.response.FileOut;
import com.lab.booking.entity.FileEntity;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.FileMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.UUID;

/**
 * 文件上传/删除业务逻辑，1:1 对齐 services/file.py（错误文案逐字一致）。
 * 写入顺序：先写磁盘、后写数据库——写盘失败直接返回错误，库里干干净净；
 * 入库失败回滚 + 删掉刚写的磁盘文件，不留孤儿。
 */
@Service
public class FileService {

    /** 上传大小上限：50MB（字节） */
    static final long MAX_UPLOAD_SIZE = 50L * 1024 * 1024;

    private final FileMapper fileMapper;

    @Value("${app.upload-dir}")
    private String uploadDir;

    public FileService(FileMapper fileMapper) {
        this.fileMapper = fileMapper;
    }

    public Result<FileOut> uploadFile(MultipartFile file, User user) {
        // 1. 原始文件名只取"最后一段"：浏览器有时会把完整路径塞进文件名
        //    （C:\fakepath\头像.png），剥掉路径部分，从源头堵住路径穿越。
        //    剥完的原始名只进数据库、不进磁盘路径，中文、空格原样保留
        String raw = file.getOriginalFilename() == null || file.getOriginalFilename().isEmpty()
                ? "unnamed" : file.getOriginalFilename();
        String originalName = raw.replace('\\', '/');
        int slash = originalName.lastIndexOf('/');
        originalName = originalName.substring(slash + 1);

        // 2. 磁盘存储名 = 32 位随机十六进制串 + 小写扩展名（扩展名来自"剥过路径"
        //    的名字，绝不会有路径分隔符）。同名文件不互相覆盖，地址也猜不到
        int dot = originalName.lastIndexOf('.');
        String ext = dot > 0 ? originalName.substring(dot).toLowerCase() : "";
        // ㉕ 扩展名白名单：全站上传只有图片场景（设备图/头像/报修图），
        // 不允许 .html/.jsp/.svg 之类被当静态文件直接访问（XSS/存储型风险）；
        // 只信扩展名不信 contentType——后者是客户端自报的。无扩展名一律拒绝
        if (!ext.equals(".jpg") && !ext.equals(".jpeg") && !ext.equals(".png")
                && !ext.equals(".webp") && !ext.equals(".gif")) {
            throw new BusinessException(400, "仅支持 jpg/jpeg/png/webp/gif 图片文件");
        }
        String storedName = UUID.randomUUID().toString().replace("-", "") + ext;

        // 3. 读内容 + 检查大小。50MB 以内一次性读进内存最直观（教程规模）
        byte[] content;
        try {
            content = file.getBytes();
        } catch (IOException e) {
            throw new BusinessException(500, "文件保存失败，请稍后重试");
        }
        if (content.length > MAX_UPLOAD_SIZE) {
            throw new BusinessException(413, "文件大小超过限制（最大 50MB）");
        }

        // 4. 先写磁盘。写失败（磁盘满、没权限）直接返回 500——此时数据库里
        //    还没有任何记录，不需要做任何清理
        Path dest = Paths.get(uploadDir, storedName);
        try {
            Files.write(dest, content);
        } catch (IOException e) {
            throw new BusinessException(500, "文件保存失败，请稍后重试");
        }

        // 5. 再记数据库。URL 统一用 "/" 分隔的相对路径（前端 <img src> 直接用）
        FileEntity record = new FileEntity();
        record.setFilename(originalName);
        record.setStoredName(storedName);
        record.setSize(content.length);
        record.setContentType(file.getContentType());
        record.setUrl("/uploads/" + storedName);
        record.setUploaderId(user.getId());
        try {
            fileMapper.insert(record);
        } catch (Exception e) {
            // 入库失败（概率极低）：把刚写的磁盘文件删掉，不留孤儿，再抛给全局 500
            try {
                Files.deleteIfExists(dest);
            } catch (IOException ignored) {
                // 删盘失败不拦入库异常
            }
            throw e;
        }

        return Result.success(new FileOut(record.getId(), record.getFilename(), record.getSize(),
                record.getContentType(), record.getUrl(), record.getUploaderId(), record.getCreateTime()));
    }

    public Result<Void> deleteFile(Long fileId, User user) {
        FileEntity record = fileMapper.selectById(fileId);
        if (record == null) {
            throw new BusinessException(404, "文件不存在或已被删除");
        }

        // 权限检查：不是本人传的文件，只有 admin 能动
        if (!record.getUploaderId().equals(user.getId()) && !"admin".equals(user.getRole())) {
            throw new BusinessException(403, "无权删除他人的文件");
        }

        // 先删磁盘文件、再删数据库记录：反过来删了记录、文件却删不掉
        // （Windows 文件被占用是常事），会留下永远没人清理的孤儿文件；
        // 现在的顺序下，删盘失败直接返回错误，记录还在，用户重试即可。
        // missing_ok 语义：磁盘上文件已经不在了也当作成功（容忍被手动删过）
        try {
            Files.deleteIfExists(Paths.get(uploadDir, record.getStoredName()));
        } catch (IOException e) {
            throw new BusinessException(500, "删除文件失败，请稍后重试");
        }

        fileMapper.deleteById(fileId);
        return Result.success();
    }
}
