"""智能实验预约系统 —— 后端应用包

app 是整个后端的代码根。FastAPI 应用按"层"拆成下面的包，
一个请求进来后的走向是：
    api 层（收请求、声明参数）→ services 层（业务逻辑）→ models 层（数据库表）

三个根文件（不属于任何包，是应用的"骨架"）：
    main.py          FastAPI 入口：创建 app、注册中间件/路由/静态目录/Swagger 文档，
                     只做"装配"，以后加新模块不用再来这里改
    config.py        读 backend/.env 配置：数据库连接串、JWT 密钥/有效期、上传目录
    database.py      数据库连接三件套：引擎 engine（怎么连 MySQL）、
                     会话工厂 SessionLocal（要操作数据库就向它要一个会话）、
                     基类 Base（所有 ORM 模型的父类，预置 id/创建时间/更新时间），
                     外加 get_db 这个"每个请求一个会话、用完自动关"的依赖

七个包（按请求的走向排）：
    api/             接口路由层：声明路由和 Swagger 文档、挂权限依赖（Depends）、
                     收参数。只"接活"，业务逻辑下沉到 services——所以文件普遍很薄
    services/        业务逻辑层：查重、哈希、分页查询、级联删除这些"有几步逻辑"的
                     活都在这（厚）。薄和厚的分界是"有没有业务逻辑"：api 里一行
                     model_validate 能搞定的不搬过来（见 services/user.py 顶部注释）
    models/          数据库表模型（SQLAlchemy ORM）：定义 MySQL 的表长什么样。
                     注意：每新建一个模型文件，必须去 models/__init__.py import
                     一遍，否则 create_all 建表时会静默跳过那张表（不报错，表就是不建）
    schemas/         接口数据模型：定义"进出接口的 JSON 长什么样"。
                     数据进接口前先过 schema 校验（不合格直接 422），出接口前套
                     schema 过滤——password 这类敏感字段永远不会出现在响应 JSON 里
    dependencies/    认证/权限依赖函数：get_current_user（token → 还原当前用户）、
                     require_admin（非管理员 403），对应 FastAPI 官方教程的
                     dependencies 文件夹，接口参数里挂 Depends() 使用
    common/          统一响应格式（Response / success / error）+ 全局异常处理器：
                     保证所有接口无论成功失败都返回 {code, message, data}
                     同一种形状（对应教程的 common 文件夹）
    utils/           纯工具函数：jwt 签发/解析、密码哈希/比对。
                     和 dependencies 的分工：utils 只做"纯计算"（不碰数据库）；
                     dependencies 把"解析 token → 查库 → 还原用户"串成业务依赖，
                     供所有需要登录态的接口复用
"""
