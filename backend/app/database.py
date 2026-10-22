"""数据库连接：引擎、会话、Base

理解这三样东西的关系（类似 Java 里的 DataSource / SqlSession / 实体基类）：
    engine        连接池，全应用共用一个，负责"怎么连上 MySQL"
    SessionLocal  会话工厂，每次要操作数据库就向它要一个 Session
    Base          所有 ORM 模型类的父类，继承它才会被 SQLAlchemy 认成"表"
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import DATABASE_URL

engine = create_engine(
    DATABASE_URL,
    # 从连接池取连接前先 ping 一下。MySQL 默认会把空闲超过 8 小时的连接掐断，
    # 不加这个，服务放一晚上第二天第一个请求就会报 "MySQL server has gone away"
    pool_pre_ping=True,
    # 改成 True，控制台会打印每条真正执行的 SQL —— 调试时非常有用，生产环境记得关
    echo=False,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    """所有 ORM 模型的基础类

    两种用法合在一处：
      1. 继承 DeclarativeBase —— 让 SQLAlchemy 认得子类是"要映射成表的类"
      2. 预置三个公共字段 —— 每张表都需要的 id / 创建时间 / 更新时间

    以后写业务模型只要这样，三个公共字段就自动有了：

        class Lab(Base):
            __tablename__ = "lab"
            name: Mapped[str] = mapped_column(String(50))
    """

    # 声明自己是"抽象类"，不会被建成表。
    # 不加这句，SQLAlchemy 会认为 Base 也想映射成表，但它没有表名，直接报错。
    __abstract__ = True

    # sort_order 是"列在表里的位置"：数字越小越靠前。
    # 自己写在模型类里的列默认是 0；公共字段定义在 Base 里，会被 SQLAlchemy
    # 默认排到表的最末尾。这里给它们设成负数，让 id / create_time / update_time
    # 永远排在每张表的最前面（-3 < -2 < -1，三者之间的相对顺序也不变）。
    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,  # 主键
        autoincrement=True,  # 自增（MySQL 下会自动变成 AUTO_INCREMENT）
        sort_order=-3,
        comment="主键ID",
    )

    # 注意写法：default=datetime.now 不能写成 default=datetime.now()
    # 写括号是"立刻取当前时间"，那所有记录的时间都会是程序启动的那一刻；
    # 不写括号是"把这个函数交给 SQLAlchemy"，每次插入时才调用它取时间。
    create_time: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        sort_order=-2,
        comment="创建时间",
    )

    # onupdate=datetime.now：每次通过 ORM 更新这条记录时，自动把更新时间刷成当前时间
    update_time: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        onupdate=datetime.now,
        sort_order=-1,
        comment="更新时间",
    )


def get_db():
    """FastAPI 的依赖函数：请求进来开一个会话，请求结束自动关闭

    用法（在接口函数的参数里声明即可，FastAPI 会自动调用它）：
        def some_api(db: Session = Depends(get_db)): ...
    """
    db = SessionLocal()
    try:
        yield db  # yield 之前是"请求前"，之后是"请求后"
    finally:
        db.close()
