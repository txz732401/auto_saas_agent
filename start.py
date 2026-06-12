#!/usr/bin/env python3
"""
Cloud-ready startup script for Auto SaaS Agent.
支持 Render / Docker / 本地一键启动。
"""
import os
import sys

def main():
    # 检测运行环境
    is_render = bool(os.getenv("RENDER"))
    is_docker = os.path.exists("/.dockerenv")
    port = int(os.getenv("PORT", "8766"))

    print(f"[startup] 启动环境: {'Render' if is_render else 'Docker' if is_docker else 'Local'}")
    print(f"[startup] 监听端口: {port}")

    # 设置面板 URL
    if is_render:
        external_url = os.getenv("RENDER_EXTERNAL_URL", f"https://{os.getenv('RENDER_SERVICE_NAME', '')}.onrender.com")
        os.environ["AGENT_PANEL_URL"] = external_url.rstrip("/")
        print(f"[startup] 面板 URL: {external_url}")

    # 启动 Flask 面板
    from dashboard import app
    print(f"[startup] 面板启动在 http://0.0.0.0:{port}")
    app.app.run(host="0.0.0.0", port=port, debug=not is_render)


if __name__ == "__main__":
    main()
