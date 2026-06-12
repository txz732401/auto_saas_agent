"""入口脚本: python run.py [--seed "你的想法"] [--dashboard]

用法:
  python run.py --seed "json formatter"   # 指定方向跑一轮
  python run.py --dashboard              # 启动网页面板
  python run.py                          # AI 自己选方向跑一轮
"""
from __future__ import annotations
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa

# 先自检依赖
def _check_deps():
    missing = []
    for pkg in ["requests", "bs4", "flask"]:
        try:
            __import__(pkg)
        except ImportError:
            mapping = {"bs4": "beautifulsoup4"}
            missing.append(mapping.get(pkg, pkg))
    if missing:
        print(f"[!] 缺少依赖: {', '.join(missing)}")
        print(f"    请先运行: pip install {' '.join(missing)} lxml python-dotenv")
        print(f"    或: pip install -r auto_saas_agent/requirements.txt")
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Auto SaaS Agent")
    parser.add_argument("--seed", type=str, default="", help="产品方向提示词 (可空)")
    parser.add_argument("--dashboard", action="store_true", help="启动网页面板")
    parser.add_argument("--cycles", type=int, default=1, help="连续跑几轮 (默认 1)")
    parser.add_argument("--port", type=int, default=8766, help="dashboard 端口")
    args = parser.parse_args()

    if not _check_deps():
        sys.exit(1)

    # 打印模型提供者状态
    from models.router import router
    print(f"[init] 可用模型提供者: {router.available_providers or '(未配置)'}")
    if not router.available_providers:
        print("[warn] 建议填一个免费 API key 到 .env，或启动本地 Ollama (ollama serve + ollama pull qwen2.5:7b)")
        print("[warn] 否则 AI 决策能力会下降，只跑搜索+占位生成。")

    if args.dashboard:
        from dashboard.app import start
        start(port=args.port)
        return

    from agents.saas_agent import run as run_cycle
    for i in range(args.cycles):
        print(f"\n==== 循环 {i+1}/{args.cycles} ====")
        result = run_cycle(args.seed)
        print("\n==== 本轮结果 ====")
        for k, v in result.items():
            print(f"  {k}: {v}")
        if result.get("local_path"):
            print(f"\n👉 本地预览:")
            print(f"   cd {result['local_path']}")
            print(f"   python -m http.server 8000")
            print(f"   # 然后浏览器打开 http://localhost:8000")


if __name__ == "__main__":
    main()
