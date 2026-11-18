package com.lab.booking.controller;

import com.lab.booking.common.Result;
import com.lab.booking.dto.response.FileOut;
import com.lab.booking.handler.UserContext;
import com.lab.booking.service.FileService;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * 文件接口（对齐 api/file.py）：multipart 表单字段名为 file（前端 FormData
 * append("file", 文件)）；上传登录即可，删除仅本人或管理员。
 */
@RestController
@RequestMapping("/api/file")
@Tag(name = "文件", description = "报修图片上传/读取")
public class FileController {

    private final FileService fileService;

    public FileController(FileService fileService) {
        this.fileService = fileService;
    }

    /** 上传文件（头像就是这个接口传的） */
    @PostMapping("/upload")
    public Result<FileOut> uploadFile(@RequestParam("file") MultipartFile file) {
        return fileService.uploadFile(file, UserContext.get());
    }

    /** 删除文件：仅上传者本人或管理员 */
    @DeleteMapping("/{file_id}")
    public Result<Void> deleteFile(@PathVariable("file_id") Long fileId) {
        return fileService.deleteFile(fileId, UserContext.get());
    }
}
