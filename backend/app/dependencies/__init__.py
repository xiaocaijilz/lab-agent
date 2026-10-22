"""依赖包：FastAPI 教程里的 dependencies 文件夹

放的都是"依赖函数"——FastAPI 通过 Depends() 注入到接口里的可复用逻辑。
教程里可能叫 dependencies.py（单个文件），本项目拆成一个文件夹，
以后每类依赖一个文件：

    auth.py —— 认证相关依赖：get_current_user（当前登录用户）、require_admin（管理员）

用法（在接口参数里声明，FastAPI 会自动调用）：
    from app.dependencies.auth import get_current_user

    @router.get("/me")
    def me(user: User = Depends(get_current_user)): ...
"""
