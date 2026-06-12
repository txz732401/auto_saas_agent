"""Gitee Pages 自动部署
把 Agent 生成的产品目录同步到 Gitee Pages，所有人都能公网访问

流程:
  Agent 生成产品 -> 写入 output/<slug>/
  -> 调用 deploy(slug) -> 自动推到 Gitee
  -> URL: https://{user}.gitee.io/auto-products/<slug>/
"""
from __future__ import annotations
import os
import subprocess
import shutil
from pathlib import Path
from datetime import datetime

import config


class GiteeDeploy:
    """用命令行 git 推到 Gitee Pages 仓库"""

    def __init__(self):
        self.user = getattr(config, "GITEE_USER", "txz600")
        self.repo_name = getattr(config, "GITEE_REPO", "auto-products")
        self.repo_dir = Path(config.BASE_DIR) / "_gitee_repo"
        self.remote_url = self._build_remote_url()

    def _build_remote_url(self) -> str:
        """构造 https://user:token@gitee.com/user/repo.git"""
        token = getattr(config, "GITEE_TOKEN", "")
        if not token:
            return ""
        return f"https://{self.user}:{token}@gitee.com/{self.user}/{self.repo_name}.git"

    def _run(self, *args, cwd=None):
        """运行命令，返回 (returncode, stdout, stderr)"""
        try:
            r = subprocess.run(
                list(args),
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                timeout=120,
            )
            return r.returncode, r.stdout, r.stderr
        except Exception as e:
            return -1, "", str(e)

    def _ensure_repo(self):
        """确保 _gitee_repo 目录下 clone 了目标仓库"""
        if not self.remote_url:
            print("[Gitee] 未配置 GITEE_TOKEN，跳过自动部署")
            return False

        if not (self.repo_dir / ".git").exists():
            # 第一次：clone
            self.repo_dir.mkdir(parents=True, exist_ok=True)
            rc, out, err = self._run("git", "clone", "--depth", "1", self.remote_url, str(self.repo_dir))
            if rc != 0:
                print(f"[Gitee] clone 失败: {err or out}")
                return False
            # 配置 git 信息
            self._run("git", "config", "user.email", "agent@auto.local", cwd=self.repo_dir)
            self._run("git", "config", "user.name", "auto-agent", cwd=self.repo_dir)
        else:
            # 已存在：pull 一下
            self._run("git", "pull", "origin", "master", cwd=self.repo_dir)
            self._run("git", "pull", "origin", "main", cwd=self.repo_dir)
        return True

    def deploy_product(self, slug: str, source_dir: str | Path) -> str:
        """把某个产品目录同步到 Gitee Pages
        返回在线 URL（如失败返回空字符串）
        """
        if not self._ensure_repo():
            return ""

        source = Path(source_dir)
        target = self.repo_dir / slug

        # 复制文件
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)

        # 写一个顶层 index.html 作为产品列表页
        self._write_homepage()

        # git add / commit / push
        self._run("git", "add", ".", cwd=self.repo_dir)
        commit_msg = f"add {slug} - {datetime.now().strftime('%Y%m%d-%H%M')}"
        self._run("git", "commit", "-m", commit_msg, cwd=self.repo_dir)

        # 尝试 main，再尝试 master
        rc, out, err = self._run("git", "push", "origin", "main", cwd=self.repo_dir)
        if rc != 0:
            rc, out, err = self._run("git", "push", "origin", "master", cwd=self.repo_dir)

        if rc == 0:
            url = f"https://{self.user}.gitee.io/{self.repo_name}/{slug}/"
            print(f"[Gitee] ✅ 部署成功: {url}")
            return url
        print(f"[Gitee] push 失败: {err or out}")
        return ""

    def _write_homepage(self):
        """在仓库根目录写一个简单的产品列表页"""
        products = []
        for p in self.repo_dir.iterdir():
            if p.is_dir() and not p.name.startswith(".") and p.name != "meta.json":
                products.append(p.name)

        html_parts = [
            "<!DOCTYPE html><html><head><meta charset='utf-8'>",
            "<title>Agent 作品库</title>",
            "<style>body{max-width:800px;margin:40px auto;padding:0 20px;font-family:-apple-system,sans-serif}",
            "h1{color:#333}a{color:#2d7ff9;text-decoration:none;font-size:18px}",
            ".card{padding:16px;margin:12px 0;border:1px solid #eee;border-radius:8px}",
            ".card:hover{background:#f7f9fc}</style></head><body>",
            "<h1>🎯 Agent 自动生成的产品库</h1>",
            "<p>这里是 Agent 自动发现需求、自动开发、自动部署的所有产品。</p>",
        ]
        if products:
            html_parts.append("<p>当前共 " + str(len(products)) + " 个产品：</p>")
            for slug in sorted(products):
                html_parts.append(f"<div class='card'><a href='{slug}/'>{slug}</a></div>")
        else:
            html_parts.append("<p>（还没有产品）</p>")
        html_parts.append("</body></html>")

        (self.repo_dir / "index.html").write_text("\n".join(html_parts), encoding="utf-8")


# 便捷单例
def deploy(slug: str, source_dir: str | Path) -> str:
    """外部调用入口"""
    try:
        return GiteeDeploy().deploy_product(slug, source_dir)
    except Exception as e:
        print(f"[Gitee] 部署异常: {e}")
        return ""


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2:
        slug = sys.argv[1]
        source = sys.argv[2] if len(sys.argv) >= 3 else str(Path(config.BASE_DIR) / "output" / slug)
        url = deploy(slug, source)
        print("URL:", url)
    else:
        print("用法: python tools/gitee_deploy.py <slug> [source_dir]")
