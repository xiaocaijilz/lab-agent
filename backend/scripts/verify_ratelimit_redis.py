"""④ 限流迁 Redis 验证：对照 Redis 键逐项断言 Lua 固定墙钟桶的语义。

前置：后端要以覆盖参数启动（把全局限额压到最小，不用真发 10 次请求刷爆配额）：
    java -jar backend-java-0.1.0.jar --app.ai.rate-limit.per-minute=2 \
        --app.ai.rate-limit.per-day=2

断言：
  A. 前 2 次 chat 被限流器放行（第 1 次应 200；第 2 次只要求非 429——上游
     DeepSeek 偶发 429/5xx 是"放行了、上游没接住"，仍证明限流语义正确），
     第 3 次 429 分钟桶文案（"请约 N 秒后再试"）；
  B. Redis 键：chat:rl:{uid}:m:{yyyyMMddHHmm} 值=2、TTL≈120s；天桶值=2、TTL≈48h
     ——被拒绝的请求不计数（与内存版语义一致，计数器恒等于已放行次数）；
  C. 跨分钟边界后：分钟桶滚到新墙钟键（旧键自然过期），天桶仍=2 → 429 天桶文案
     （"请明天再试"）；被拒的请求没有给新分钟键计数（key 根本没建）；
  D. 管理员豁免：admin chat 放行且不产生任何 chat:rl 键。

Redis 连接信息（含密码）运行时从 backend-java 的 application.yml 读，绝不打印。
测试账号 vrl01（API 注册）/ vrladm_tmp（插库 bcrypt 12 轮），跑完连键带人删净。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/verify_ratelimit_redis.py
"""
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bcrypt
import httpx
import redis
from sqlalchemy import text

from app.database import engine

BASE = "http://127.0.0.1:8000"
STU_ACCOUNT, USER_PW = "vrl01", "Vrl123456"
ADMIN_ACCOUNT, ADMIN_PASSWORD = "vrladm_tmp", "Vrladm123456"

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def redis_client():
    """从 backend-java/src/main/resources/application.yml 读 Redis 连接信息（含密码，不打印）"""
    yml = (Path(__file__).resolve().parents[2] / "backend-java" / "src" / "main"
           / "resources" / "application.yml")
    stack, cfg = [], {}
    for raw in yml.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        while stack and stack[-1][1] >= indent:
            stack.pop()
        line = raw.strip()
        if line.endswith(":"):
            stack.append((line[:-1], indent))
        elif [n for n, _ in stack][-2:] == ["data", "redis"]:
            k, _, v = line.partition(":")
            cfg[k.strip()] = v.split("#")[0].strip().strip("\"'")
    return redis.Redis(host=cfg["host"], port=int(cfg["port"]),
                       password=cfg.get("password"), socket_timeout=3, decode_responses=True)


def chat(client, token, content):
    """POST /api/chat。放行返回 (200, None)，限流返回 (code, message)；流式响应会读完"""
    r = client.post(f"{BASE}/api/chat", headers=token,
                    json={"messages": [{"role": "user", "content": content}]})
    if r.status_code == 200:
        r.read()  # 消费 SSE 流
        return 200, None
    body = r.json()
    return body.get("code"), body.get("message")


def main():
    global PASS, FAIL
    r = redis_client()
    client = httpx.Client(trust_env=False, timeout=120)
    try:
        # ---------- 0. 账号：学生注册 + 临时 admin 插库 ----------
        with engine.connect() as conn:
            h = bcrypt.hashpw(ADMIN_PASSWORD.encode(), bcrypt.gensalt(rounds=12)).decode()
            conn.execute(text("DELETE FROM `user` WHERE account IN (:a, :s)"),
                         {"a": ADMIN_ACCOUNT, "s": STU_ACCOUNT})
            conn.execute(text(
                "INSERT INTO `user` (account, password, name, role, status, create_time, update_time) "
                "VALUES (:a, :p, '限流验证管理员', 'admin', 1, NOW(), NOW())"),
                {"a": ADMIN_ACCOUNT, "p": h})
            conn.commit()
        client.post(f"{BASE}/api/auth/register",
                    json={"account": STU_ACCOUNT, "password": USER_PW, "name": "限流验证学生"})
        stu_tok = {"Authorization": "Bearer " + client.post(
            f"{BASE}/api/auth/login",
            json={"account": STU_ACCOUNT, "password": USER_PW}).json()["data"]["token"]}
        adm_tok = {"Authorization": "Bearer " + client.post(
            f"{BASE}/api/auth/login",
            json={"account": ADMIN_ACCOUNT, "password": ADMIN_PASSWORD}).json()["data"]["token"]}
        with engine.connect() as conn:
            stu_id = conn.execute(text("SELECT id FROM `user` WHERE account = :a"),
                                  {"a": STU_ACCOUNT}).scalar()
            adm_id = conn.execute(text("SELECT id FROM `user` WHERE account = :a"),
                                  {"a": ADMIN_ACCOUNT}).scalar()
        print("[setup] 账号就绪（限额应为 每分钟2次/每天2次）")

        # ---------- A. 分钟桶：2 次放行 + 第 3 次 429 ----------
        print("\n[A] 分钟桶限流")
        # 等"分钟初期"再开始：三次请求（两次要等 DeepSeek 流式回完，各约 5-10s）
        # 必须落在同一个墙钟桶里，断言"恰 1 个分钟键"才不抖动
        while datetime.now().second >= 45:
            time.sleep(1)
            print(f"        [wait] 等下一分钟（当前秒 {datetime.now().second}）")
        code, _ = chat(client, stu_tok, "你好")
        check("第 1 次提问放行（200）", code == 200)
        # 放行断言用"非 429"：学生被 429 只可能是限流器拦的；上游 DeepSeek
        # 偶发 429/5xx 是"限流器放行了、上游没接住"，仍证明限流语义正确
        code, msg = chat(client, stu_tok, "你好")
        check("第 2 次提问被限流器放行（非 429）", code != 429, f"code={code} msg={msg}")
        if code != 200:
            print(f"        [注意] 第 2 次为上游错误 {code}（限流器已放行，占用了配额）")
        code, msg = chat(client, stu_tok, "你好")
        check("第 3 次提问 429", code == 429, f"code={code} msg={msg}")
        check("429 文案是分钟桶（请约 N 秒后再试）",
              msg is not None and re.fullmatch(
                  r"提问过于频繁，请约 \d+ 秒后再试（每分钟最多 2 次）", msg) is not None,
              f"msg={msg}")

        # ---------- B. Redis 键检查 ----------
        print("\n[B] Redis 计数键")
        m_keys = list(r.scan_iter(match=f"chat:rl:{stu_id}:m:*"))
        d_keys = list(r.scan_iter(match=f"chat:rl:{stu_id}:d:*"))
        check("分钟桶键恰 1 个（墙钟桶）", len(m_keys) == 1, f"{m_keys}")
        check("天桶键恰 1 个", len(d_keys) == 1, f"{d_keys}")
        if m_keys:
            check("分钟桶计数=2（被拒的不计数）", r.get(m_keys[0]) == "2", r.get(m_keys[0]))
            ttl = r.ttl(m_keys[0])
            check("分钟桶 TTL≤120s", 0 < ttl <= 120, f"ttl={ttl}")
        if d_keys:
            check("天桶计数=2", r.get(d_keys[0]) == "2", r.get(d_keys[0]))
            ttl = r.ttl(d_keys[0])
            check("天桶 TTL≈48h", 172000 <= ttl <= 172800, f"ttl={ttl}")

        # ---------- D. 管理员豁免（顺便用掉等分钟滚动的空档） ----------
        print("\n[D] 管理员豁免")
        code, _ = chat(client, adm_tok, "你好")
        check("admin 提问放行（豁免）", code == 200)
        check("admin 不产生任何 chat:rl 键",
              len(list(r.scan_iter(match=f"chat:rl:{adm_id}:*"))) == 0)

        # ---------- C. 跨分钟边界：天桶接管 ----------
        print("\n[C] 等分钟滚动后验证天桶")
        bucket = datetime.now().strftime("%Y%m%d%H%M")
        while datetime.now().strftime("%Y%m%d%H%M") == bucket:
            time.sleep(1)
        time.sleep(1)  # 跨过边界后再停 1s，确保新墙钟桶生效
        print("        [wait] 已跨过分钟边界")
        code, msg = chat(client, stu_tok, "你好")
        check("新分钟桶里第 1 次提问被天桶拦（429）", code == 429, f"code={code} msg={msg}")
        check("429 文案是天桶（请明天再试）",
              msg == "今日提问次数已达上限（2 次），请明天再试", f"msg={msg}")
        m_keys2 = list(r.scan_iter(match=f"chat:rl:{stu_id}:m:*"))
        d_keys2 = list(r.scan_iter(match=f"chat:rl:{stu_id}:d:*"))
        # 旧分钟键带 120s TTL 可能还没过期，但被拒的请求绝不能新建本分钟键
        check("被拒后没有新建本分钟桶键（不计数）",
              all(datetime.now().strftime("%Y%m%d%H%M") not in k for k in m_keys2),
              f"{m_keys2}")
        check("天桶计数仍=2", d_keys2 and r.get(d_keys2[0]) == "2",
              r.get(d_keys2[0]) if d_keys2 else "无天桶键")

        # ---------- 汇总 ----------
        print(f"\n===== 限流验证汇总：{PASS} PASS / {FAIL} FAIL =====")
        return 0 if FAIL == 0 else 1
    finally:
        try:
            with engine.connect() as conn:
                ids = conn.execute(text(
                    "SELECT id FROM `user` WHERE account IN (:a, :s)"),
                    {"a": ADMIN_ACCOUNT, "s": STU_ACCOUNT}).scalars().all()
                conn.execute(text("DELETE FROM `user` WHERE account IN (:a, :s)"),
                             {"a": ADMIN_ACCOUNT, "s": STU_ACCOUNT})
                conn.commit()
            # 只删两个测试账号自己的限流键，不碰其他真实用户的计数
            for uid in ids:
                for k in r.scan_iter(match=f"chat:rl:{uid}:*"):
                    r.delete(k)
            print("[cleanup] 测试账号与限流键已删除")
        except Exception as e:
            print(f"[cleanup] 清理异常：{e}")
        client.close()


if __name__ == "__main__":
    sys.exit(main())
