"""用户资料的业务逻辑：用户列表查询 / 修改资料 / 修改密码 / 管理员增删改用户

api/user.py 只负责收请求，真正的活都在这里：
    列表查询：关键词模糊匹配四列 → 总条数 + 当前页数据（分页）
    修改资料：查重（邮箱/手机号不能被别的账号占用）→ 把传了的字段写进库
    修改密码：验旧密码 → 查新旧不能相同 → 哈希后落库
    新增用户：查重（账号/邮箱/手机号）→ 哈希初始密码 → 落库（默认头像）
    编辑用户：查存在 → 查重/校验角色状态 → 部分字段更新（密码可重置、邮箱手机号可清空）
    删除用户：禁止删自己 → 查预约记录（外键）→ 清理文件记录（外键）→ 删用户

为什么 GET /api/user/me 没有搬过来？因为它只有一行 model_validate，
没有"几步逻辑"可拆，留在 api/user.py 里就行——薄和厚的分界在于
"有没有业务逻辑"，不在于接口一律要下沉（对比 services/auth.py 的
登录/注册：查重、哈希、签发 token 全是步骤，所以必须放这一层）。
"""

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.common.response import error, success
from app.config import UPLOAD_DIR
from app.models import Booking, File, User
from app.schemas import (
    UserAdminUpdate,
    UserCreate,
    UserListData,
    UserOut,
    UserPasswordUpdate,
    UserUpdate,
)
from app.utils.password import hash_password, verify_password


def update_user(data: UserUpdate, user: User, db: Session):
    """修改当前登录用户的资料：前端传哪个字段就改哪个

    UserUpdate 的所有字段都可选：为 None 的字段表示"不改"。
    局限（schemas/user.py 里也写了）：暂时没法把已有邮箱/手机号"清空成 null"。
    前端资料页把邮箱/手机号设成了必填，恰好绕开了这条缝。

    已知取舍：换头像时这里只更新 user.avatar 这个 URL，旧头像的磁盘文件
    和 file 表记录本轮不做清理——修改请求里没有文件 id，查不到对应行。
    等以后做"文件管理"功能时再统一回收旧文件。
    """
    # 邮箱/手机号在表里有唯一约束：改之前先查有没有别人占用。
    # 不查的话，撞唯一索引时 db.commit() 会抛 IntegrityError，直接变 500
    if data.email is not None:
        taken = (
            db.query(User)
            .filter(User.email == data.email, User.id != user.id)
            .first()
        )
        if taken:
            return error("该邮箱已被其他账号使用", code=400)
    if data.phone is not None:
        taken = (
            db.query(User)
            .filter(User.phone == data.phone, User.id != user.id)
            .first()
        )
        if taken:
            return error("该手机号已被其他账号使用", code=400)

    # 把"前端实际传了且不为 None"的字段写到 user 对象上
    # （None 表示"不改"；前端表单字段必填，校验不过根本发不出请求，
    #   所以不会有空字符串 "" 被写进库）
    for field, value in data.model_dump().items():
        if value is not None:
            setattr(user, field, value)

    db.commit()  # 提交事务，改动才真正落库
    db.refresh(user)  # 重新从数据库读一遍，拿到最新的 update_time 等值
    return success(UserOut.model_validate(user))


def change_password(data: UserPasswordUpdate, user: User, db: Session):
    """修改当前登录用户的密码：验旧 → 查新 → 哈希落库

    密码比对必须用 verify_password：bcrypt 每次哈希都掺随机盐，
    同一密码哈希两次结果不一样，不能拿字符串 == 比。

    已知取舍：改密成功后旧的 token 依然有效——token 里没有密码版本号，
    强制下线要改 User 模型 + JWT 签发/校验链路，本轮按用户选择不做。
    """
    # 1. 旧密码必须和库里存的一致（库里是哈希，拿用户输入的明文去 verify）
    if not verify_password(data.old_password, user.password):
        return error("旧密码错误", code=400)

    # 2. 新密码不能和旧密码相同（这里两个都是明文，直接比字符串即可）
    if data.old_password == data.new_password:
        return error("新密码不能与旧密码相同", code=400)

    # 3. 哈希后落库（hash_password 来自 utils/password.py，注册时用的同一份）
    user.password = hash_password(data.new_password)
    db.commit()
    db.refresh(user)
    return success(UserOut.model_validate(user))


def list_users(page: int, page_size: int, keyword: str | None, db: Session):
    """管理员的用户分页列表：按关键词模糊搜索 + 分页

    模糊搜索：一个关键词同时 LIKE 匹配 account / name / email / phone 四列。
    email / phone 可为 NULL：SQL 里 NULL LIKE '%x%' 的结果是 NULL，WHERE 里按"假"算，
    NULL 行自然被排除，不用单独写 IS NOT NULL。

    已知取舍：关键词里的 % 和 _ 会被当成 LIKE 通配符（% 匹配任意串、
    _ 匹配单个字符），而不是字面量，比如搜 "100%" 会命中"100 开头的任意串"。
    教学项目接受这个行为；要严格按字面量搜，需要用 escape 参数转义，这里不展开。

    为什么先 count 再查当前页、而不是全量拉回内存自己切：
    数据量大时全量查询又慢又占内存，LIMIT/OFFSET 让数据库只算需要的那页；
    代价是"总条数"和"当前页数据"是两次查询，之间数据变了总数会有微小出入，
    对管理后台可接受。
    """
    # 1. 组装查询条件：关键词为 None / 空串 / 全空格时都按"不筛选"处理
    conditions = []
    kw = (keyword or "").strip()
    if kw:
        like = f"%{kw}%"
        conditions.append(
            or_(
                User.account.like(like),
                User.name.like(like),
                User.email.like(like),
                User.phone.like(like),
            )
        )

    # 2. 总条数：只数行数不取数据。conditions 列表在两段查询里各用一次，
    #    保证"总数"和"当前页"按同一套条件算，不会出现两边条件不一致的 bug
    total = db.query(func.count(User.id)).filter(*conditions).scalar()

    # 3. 当前页数据：创建时间倒序（新的在前）；同一秒创建的多条再按 id 倒序，
    #    保证顺序稳定——只按时间排的话，翻页时"并列"的行可能乱序
    rows = (
        db.query(User)
        .filter(*conditions)
        .order_by(User.create_time.desc(), User.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # 4. 包成响应模型：model_validate 顺带把 password 挡在响应之外（UserOut 没有它）
    return success(
        UserListData(total=total, items=[UserOut.model_validate(u) for u in rows])
    )


def create_user(data: UserCreate, db: Session):
    """管理员新增用户：查重 → 校验角色 → 哈希初始密码 → 落库

    和注册（services/auth.py 的 register()）几乎同款流程，区别：
      1. role 来自请求——管理员可以创建管理员（注册进来的一律 student）
      2. 头像不设：avatar 保持 null，前端 el-avatar 自动回退显示默认图标，
         "管理员新增用户的头像一般是默认头像"的约定就落在这里
      3. 校验角色：UserCreate 的 role 只限制了长度，合法值（student/admin）
         在服务层把关——不合法时返回 400 中文提示，而不是 422 的字段校验报错
    """
    if data.role not in ("student", "admin"):
        return error("角色不合法", code=400)

    # 查重：account / email / phone 在表里都有唯一约束，不先查的话
    # 撞了唯一索引时 db.commit() 会抛 IntegrityError，直接变 500
    if db.query(User).filter(User.account == data.account).first():
        return error("该账号已被注册", code=400)
    if data.email is not None:
        taken = db.query(User).filter(User.email == data.email).first()
        if taken:
            return error("该邮箱已被其他账号使用", code=400)
    if data.phone is not None:
        taken = db.query(User).filter(User.phone == data.phone).first()
        if taken:
            return error("该手机号已被其他账号使用", code=400)

    # 初始密码绝不能明文入库：和注册共用 utils/password.py 的哈希
    # status 不用传：User 模型默认 1=正常，新账号建出来就能用
    user = User(
        account=data.account,
        password=hash_password(data.password),
        name=data.name,
        role=data.role,
        email=data.email,
        phone=data.phone,
    )

    db.add(user)
    db.commit()
    db.refresh(user)  # 重新读一遍，拿到数据库生成的自增 id 等值
    return success(UserOut.model_validate(user))


def admin_update_user(user_id: int, data: UserAdminUpdate, db: Session):
    """管理员编辑用户：查存在 → 校验/查重 → 部分字段更新

    和 update_user()（个人改自己）的差异写在 schemas/user.py 的
    UserAdminUpdate 注释里，这里按那个约定实现：
      · email / phone：传了字段就"以传的值为准"，空串 = 清空（写回 null）
        管理员编辑页这两个框永远会发（用户也可能确实没留联系方式），
        所以和"None=不改"语义并存：None 是不动，空串是清空
      · password：传了就哈希重置——管理员重置密码不需要知道原密码
      · 其余字段（name / role / status）：None=不改
    """
    user = db.get(User, user_id)
    if user is None:
        return error("用户不存在或已被删除", code=404)

    # 角色/状态的合法值校验（schema 只限制了长度/类型，取值在服务层把关）
    if data.role is not None and data.role not in ("student", "admin"):
        return error("角色不合法", code=400)
    if data.status is not None and data.status not in (0, 1):
        return error("状态不合法", code=400)

    # email / phone：非空才查重（空串是"清空"，不用查）；查重排除自己
    if data.email is not None:
        if data.email:
            taken = (
                db.query(User)
                .filter(User.email == data.email, User.id != user_id)
                .first()
            )
            if taken:
                return error("该邮箱已被其他账号使用", code=400)
        user.email = data.email or None  # 空串转 null：清空联系方式
    if data.phone is not None:
        if data.phone:
            taken = (
                db.query(User)
                .filter(User.phone == data.phone, User.id != user_id)
                .first()
            )
            if taken:
                return error("该手机号已被其他账号使用", code=400)
        user.phone = data.phone or None

    # password 特殊处理：传了（非 None）就哈希重置，绝不能写明文
    if data.password is not None:
        user.password = hash_password(data.password)

    # 其余字段走通用循环（None=不改），和 update_user() 同一套写法；
    # email / phone / password 上面已单独处理，循环里跳过
    for field, value in data.model_dump().items():
        if field in ("email", "phone", "password"):
            continue
        if value is not None:
            setattr(user, field, value)

    db.commit()
    db.refresh(user)
    return success(UserOut.model_validate(user))


def delete_user(user_id: int, current_user: User, db: Session):
    """管理员删除用户：禁止删自己 → 查预约记录 → 清理文件记录 → 删用户

    禁止删自己：删掉当前登录账号后，token 查不到人，下一个请求直接 401
    被踢下线——这是"管理后台把自己删没了"的典型误操作，前端置灰按钮 +
    这里后端兜底（前端永远可以被绕过，真正的约束必须在这里）。

    预约记录（booking.user_id 外键）：和 file 记录不同，预约是业务数据，
    不悄悄连带删除——有预约就拒绝删除（400），让学生先自己取消。

    file 表有外键 uploader_id → user.id（models/file.py），不先清文件记录
    的话，删用户会被外键约束挡住（IntegrityError）。磁盘文件顺手删掉：
      · missing_ok=True 容忍"文件已被手动删过"这种不一致
      · 删盘失败（Windows 上文件被占用是常事）也不拦删除——留下孤儿磁盘文件，
        总比"这个用户永远删不掉"危害小；DB 记录必须删干净，否则外键过不去
    """
    user = db.get(User, user_id)
    if user is None:
        return error("用户不存在或已被删除", code=404)

    # 不能删除当前登录的账号（current_user 是 get_current_user 依赖还原出来的）
    if user.id == current_user.id:
        return error("不能删除当前登录的账号", code=400)

    # 有预约记录的用户不让删：booking 表有 user_id 外键（RESTRICT），
    # 不先查的话 commit 会被外键约束挡下来变成 500。预约不连带删除
    # （和 file 记录的处理不同），提示学生先取消预约再来删
    booking_count = (
        db.query(func.count(Booking.id)).filter(Booking.user_id == user_id).scalar()
    )
    if booking_count:
        return error("该用户还有预约记录，暂不可删除", code=400)

    # 先清该用户上传过的文件（头像等）：外键挡着，不清删不掉用户
    files = db.query(File).filter(File.uploader_id == user_id).all()
    for f in files:
        try:
            (UPLOAD_DIR / f.stored_name).unlink(missing_ok=True)
        except OSError:
            pass  # 删盘失败不拦删用户，理由见函数注释
        db.delete(f)

    db.delete(user)
    db.commit()
    return success()  # 删除没有"响应数据"可给：data=null 就是成功标志
