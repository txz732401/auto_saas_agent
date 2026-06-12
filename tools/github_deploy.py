"""GitHub Pages 自动部署
把 Agent 生成的产品目录同步到 GitHub Pages，所有人都能公网访问

流程:
  Agent 生成产品 -> 写入 output/<slug>/
  -> 调用 deploy(slug) -> 自动推到 GitHub
  -> URL: https://{user}.github.io/{repo}/<slug>/
"""
from __future__ import annotations
import subprocess
import shutil
import sys
from pathlib import Path
from datetime import datetime

# 支持从任意目录运行：自动把项目根目录加入 sys.path
_script_dir = Path(__file__).resolve().parent
_root_dir = _script_dir.parent
if str(_root_dir) not in sys.path:
    sys.path.insert(0, str(_root_dir))

import config


class GitHubDeploy:
    """用命令行 git 推到 GitHub Pages 仓库"""

    def __init__(self):
        self.repo_dir = Path(config.BASE_DIR) / "_github_repo"
        self.user = getattr(config, "GITHUB_USER", "")
        self.repo_name = getattr(config, "GITHUB_REPO", "auto-products")
        self.token = getattr(config, "GITHUB_DEPLOY_TOKEN", "")
        self.remote_url = self._build_remote_url()

    def _build_remote_url(self) -> str:
        """构造 https://user:token@github.com/user/repo.git"""
        if not self.token or not self.user:
            return ""
        return f"https://{self.user}:{self.token}@github.com/{self.user}/{self.repo_name}.git"

    def _run(self, *args, cwd=None):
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
        """确保 _github_repo 目录下 clone 了目标仓库"""
        if not self.remote_url:
            print("[GitHub] 未配置 GITHUB_USER/GITHUB_DEPLOY_TOKEN，跳过自动部署")
            return False

        if not (self.repo_dir / ".git").exists():
            # 第一次：clone
            self.repo_dir.mkdir(parents=True, exist_ok=True)
            rc, out, err = self._run("git", "clone", "--depth", "1", self.remote_url, str(self.repo_dir))
            if rc != 0:
                # clone 失败，尝试本地 init（仓库为空时的情况）
                print(f"[GitHub] clone 失败: {err or out}，尝试新建本地仓库")
                return self._init_local_repo()
            # 配置 git 信息
            self._run("git", "config", "user.email", "agent@auto.local", cwd=self.repo_dir)
            self._run("git", "config", "user.name", "auto-agent", cwd=self.repo_dir)
        else:
            # 已存在：pull 一下
            self._run("git", "pull", "origin", "main", cwd=self.repo_dir)
            self._run("git", "pull", "origin", "master", cwd=self.repo_dir)
        return True

    def _init_local_repo(self):
        """如果 clone 失败（比如仓库空且没有默认分支），本地 init + 先推一次"""
        if not self.repo_dir.exists():
            self.repo_dir.mkdir(parents=True, exist_ok=True)

        rc, out, err = self._run("git", "init", cwd=self.repo_dir)
        if rc != 0:
            print(f"[GitHub] init 失败: {err or out}")
            return False

        self._run("git", "config", "user.email", "agent@auto.local", cwd=self.repo_dir)
        self._run("git", "config", "user.name", "auto-agent", cwd=self.repo_dir)
        self._run("git", "remote", "add", "origin", self.remote_url, cwd=self.repo_dir)

        # 创建一个初始 README，让 main 分支存在
        (self.repo_dir / "README.md").write_text(
            "# Auto Agent Products\n\nAgent 自动生成的产品库\n",
            encoding="utf-8"
        )
        self._run("git", "add", ".", cwd=self.repo_dir)
        self._run("git", "commit", "-m", "Initial commit", cwd=self.repo_dir)
        self._run("git", "branch", "-M", "main", cwd=self.repo_dir)
        rc, out, err = self._run("git", "push", "-u", "origin", "main", cwd=self.repo_dir)
        if rc != 0:
            print(f"[GitHub] 首次 push 失败: {err or out}")
            return False
        print("[GitHub] 初始化仓库成功")
        return True

    def deploy_product(self, slug: str, source_dir: str | Path) -> str:
        """把某个产品目录同步到 GitHub Pages
        返回在线 URL（如失败返回空字符串）"""
        if not self._ensure_repo():
            return ""

        source = Path(source_dir)
        target = self.repo_dir / slug

        # 复制文件
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)

        # 写顶层产品列表页
        self._write_homepage()

        # git add / commit / push
        self._run("git", "add", ".", cwd=self.repo_dir)
        commit_msg = f"add {slug} - {datetime.now().strftime('%Y%m%d-%H%M')}"
        self._run("git", "commit", "-m", commit_msg, cwd=self.repo_dir)

        # 尝试 main，再尝试 master
        for branch in ["main", "master"]:
            rc, out, err = self._run("git", "push", "origin", branch, cwd=self.repo_dir)
            if rc == 0:
                url = f"https://{self.user}.github.io/{self.repo_name}/{slug}/"
                print(f"[GitHub] ✅ 部署成功: {url}")
                return url

        print(f"[GitHub] push 失败: {err or out}")
        return ""

    def _write_homepage(self):
        """在仓库根目录写一个简单的产品列表页"""
        products = []
        for p in self.repo_dir.iterdir():
            if p.is_dir() and not p.name.startswith(".") and not p.name.startswith("_"):
                if p.name not in ["assets", "static", "images", "css", "js"]:
                    products.append(p.name)

        html_parts = [
            "<!DOCTYPE html><html><head><meta charset='utf-8'>",
            "<meta name='viewport' content='width=device-width, initial-scale=1'>",
            "<title>🎯 Agent 自动产品库</title>",
            "<style>",
            "body{max-width:800px;margin:40px auto;padding:20px;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.6;color:#333}",
            "h1{border-bottom:3px solid #0077ff;padding-bottom:10px;color:#0077ff}",
            ".card{padding:16px;margin:12px 0;border:1px solid #eee;border-radius:12px;transition:all .2s}",
            ".card:hover{background:#f7f9fc;transform:translateX(5px);box-shadow:0 4px 12px rgba(0,119,255,0.1)}",
            "a{color:#0077ff;text-decoration:none;font-size:18px;font-weight:500}",
            ".sub{color:#888;font-size:14px;margin-top:4px}",
            ".tag{display:inline-block;padding:2px 10px;background:#e6f3ff;color:#0077ff;border-radius:10px;font-size:12px;margin-left:8px}",
            "</style></head><body>",
            "<h1>🎯 Agent 自动产品库</h1>",
            "<p>这里是 <b>自动赚钱 Agent</b> 自动发现需求、自动开发、自动部署的所有产品。</p>",
            f"<p>🚀 当前共 <b>{len(products)}</b> 个产品 · 🔄 每 30 分钟自动更新</p>",
        ]
        if products:
            for slug in sorted(products):
                html_parts.append(f"<div class='card'>"
                                  f"<a href='{slug}/'>{slug}</a> <span class='tag'>AI 生成</span>"
                                  f"<div class='sub'>点击进入查看</div>"
                                  f"</div>")
        else:
            html_parts.append("<p>（还没有产品）</p>")

        html_parts.append("<p style='margin-top:40px;color:#aaa;font-size:12px;text-align:center'>"
                          "Powered by Auto Agent · " + datetime.now().strftime("%Y-%m-%d %H:%M") +
                          "</p>")
        html_parts.append("</body></html>")

        (self.repo_dir / "index.html").write_text("\n".join(html_parts), encoding="utf-8")

    def deploy_all(self):
        """把 output/ 下所有产品目录一次性推上去"""
        output_dir = getattr(config, "BASE_DIR", Path(__file__).resolve().parent.parent) / "output"
        count = 0
        urls = []
        for p in output_dir.iterdir():
            if p.is_dir():
                slug = p.name
                url = self.deploy_product(slug, p)
                if url:
                    urls.append(url)
                    count += 1
        return count, urls


# 便捷单例
def deploy(slug: str, source_dir: str | Path) -> str:
    """外部调用入口"""
    try:
        return GitHubDeploy().deploy_product(slug, source_dir)
    except Exception as e:
        print(f"[GitHub] 部署异常: {e}")
        return ""


def deploy_all() -> tuple[int, list]:
    """推所有产品"""
    try:
        return GitHubDeploy().deploy_all()
    except Exception as e:
        print(f"[GitHub] 部署异常: {e}")
        return 0, []


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "all":
        count, urls = deploy_all()
        print(f"\n✅ 部署完成: {count} 个产品")
        for url in urls:
            print(f"   {url}")
    elif len(sys.argv) >= 2:
        slug = sys.argv[1]
        source = sys.argv[2] if len(sys.argv) >= 3 else str(
            Path(config.BASE_DIR) / "output" / slug
        )
        url = deploy(slug, source)
        print("URL:", url)
    else:
        print("用法: python tools/github_deploy.py <slug> [source_dir]")
        print("或:   python tools/github_deploy.py all")
