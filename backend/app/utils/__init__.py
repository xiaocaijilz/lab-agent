"""工具包：与业务无关的纯工具函数

和 app/dependencies/auth.py 这类业务模块的区别：
    utils/ —— 纯函数，不碰数据库、不认识 User，谁都能拿来用
    dependencies/auth.py —— 认证业务逻辑，依赖 utils 提供的工具，自己负责查库、还原用户

以后写"发邮件""图片处理""日期格式化"这类通用功能，都往 utils 里放。
和 models 包不同，这里不需要把模块 import 一遍——工具函数不注册给谁，
谁要用谁自己 import。
"""
