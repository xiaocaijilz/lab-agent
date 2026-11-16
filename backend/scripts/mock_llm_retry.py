"""㉘ AI 韧性补强·P1-1 重试的故障注入 mock（2026-11-14）

用法：
    # 场景 A：前 2 次 500、第 3 次正常流式 → 验证"指数退避重试后恢复"
    ./.venv/Scripts/python.exe scripts/mock_llm_retry.py --fail-first 2
    # 场景 B：永远 500 → 验证"重试耗尽后的用户友好报错"
    ./.venv/Scripts/python.exe scripts/mock_llm_retry.py --fail-first 999

配合一个指向本 mock 的 AI 服务实例：
    LLM_BASE_URL=http://127.0.0.1:8099 LLM_MAX_RETRIES=2 LLM_RETRY_BASE_S=0.2 \
    ./.venv/Scripts/python.exe -m uvicorn ai_main:app --host 127.0.0.1 --port 8002

Mock 只实现 OpenAI chat/completions 流式协议的最小合法子集（一次 delta +
[DONE]），足够让 AI 服务走完"HTTP→流解析→done"整条链路；真实 DeepSeek
不通，模型名随便填，服务不校验。
"""
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

CALLS = {"n": 0}
FAIL_FIRST = 2
DSML_MODE = False
MOCK_TEXT = "（mock 回答：重试恢复成功）"

# 模拟 DeepSeek 把工具调用写成 DSML 正文的泄漏形态（2026-11-14 线上实锤）
DSML_LEAK = ("<｜｜DSML｜｜ calls>\n"
             "<｜｜DSML｜｜ invoke name=\"list_labs\">\n"
             "</｜｜DSML｜｜ invoke>\n"
             "</｜｜DSML｜｜ calls>")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        CALLS["n"] += 1
        n = CALLS["n"]
        # 读掉 body，避免客户端 keep-alive 复用连接时错位
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            is_stream = json.loads(raw.decode("utf-8", "ignore")).get("stream") is True
        except ValueError:
            is_stream = False
        if n <= FAIL_FIRST:
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(
                {"error": {"message": "mock 注入的 500"}}).encode("utf-8"))
            print(f"[mock] 第 {n} 次调用 → 500（stream={is_stream}）", flush=True)
            return
        if is_stream:
            # 流式协议：delta 分片 + [DONE]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunk = {"id": "mock", "object": "chat.completion.chunk", "created": 0,
                     "model": "mock", "choices": [{"index": 0, "delta": {"content": MOCK_TEXT},
                                                  "finish_reason": None}]}
            self.wfile.write(b"data: " + json.dumps(chunk, ensure_ascii=False).encode("utf-8") + b"\n\n")
            end = {"id": "mock", "object": "chat.completion.chunk", "created": 0,
                   "model": "mock", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
            self.wfile.write(b"data: " + json.dumps(end).encode("utf-8") + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")
            print(f"[mock] 第 {n} 次调用 → 200 流式", flush=True)
        else:
            # 非流式协议：choices[0].message（工具轮走这条）
            # --dsml 模式下第一次成功的工具轮回 DSML 泄漏正文（无结构化 tool_calls）
            content = DSML_LEAK if (DSML_MODE and n == FAIL_FIRST + 1) else MOCK_TEXT
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            resp = {"id": "mock", "object": "chat.completion", "created": 0, "model": "mock",
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant", "content": content}}]}
            self.wfile.write(json.dumps(resp, ensure_ascii=False).encode("utf-8"))
            print(f"[mock] 第 {n} 次调用 → 200 非流式（{'DSML泄漏' if 'DSML' in content else '正常'}）",
                  flush=True)

    def log_message(self, *args):  # 静默访问日志
        pass


def main() -> int:
    global FAIL_FIRST, DSML_MODE
    ap = argparse.ArgumentParser(description="DeepSeek mock：前 N 次 500，之后 200 流式")
    ap.add_argument("--fail-first", type=int, default=2, help="前 N 次调用返回 500（默认 2）")
    ap.add_argument("--dsml", action="store_true", help="第一次成功的工具轮回 DSML 泄漏正文")
    ap.add_argument("--port", type=int, default=8099)
    args = ap.parse_args()
    FAIL_FIRST = args.fail_first
    DSML_MODE = args.dsml
    print(f"[mock] 监听 127.0.0.1:{args.port}，前 {FAIL_FIRST} 次 500，dsml={DSML_MODE}", flush=True)
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
