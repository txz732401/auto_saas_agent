"""工具层: GitHub 搜索、网页抓取、文件读写、代码执行"""
from __future__ import annotations
import os
import re
import json
import subprocess
import html
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional

import requests
from bs4 import BeautifulSoup

import config


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str

    def to_dict(self):
        return asdict(self)


class WebSearch:
    """无 API Key 的网页搜索，基于 DuckDuckGo HTML + Bing fallback"""

    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    @staticmethod
    def _soup(html_text: str):
        try:
            return BeautifulSoup(html_text, "lxml")
        except Exception:
            return BeautifulSoup(html_text, "html.parser")

    def search(self, query: str, num: int = 10) -> List[SearchResult]:
        results = []
        # 1) 试试 DuckDuckGo
        try:
            url = "https://html.duckduckgo.com/html/"
            data = {"q": query, "b": "", "kl": "us-en", "s": "0"}
            r = requests.post(
                url, data=data,
                headers={"User-Agent": self.USER_AGENT, "Referer": "https://duckduckgo.com/"},
                timeout=8,
            )
            soup = self._soup(r.text)
            for item in soup.select("div.result"):
                a = item.select_one("h2 a, a.result__a")
                if not a:
                    continue
                title = a.get_text(strip=True)
                href = a.get("href", "")
                m = re.search(r"uddg=([^&]+)", href)
                if m:
                    href = requests.utils.unquote(m.group(1))
                snippet_el = item.select_one(".result__snippet, a.result__snippet")
                snippet = snippet_el.get_text(strip=True) if snippet_el else ""
                results.append(SearchResult(title=title, url=href, snippet=snippet, source="duckduckgo"))
                if len(results) >= num:
                    return results
        except Exception as e:
            print(f"[WebSearch] DDG 失败: {e}")

        # 2) 再试试 Bing
        if not results:
            try:
                r = requests.get(
                    "https://www.bing.com/search",
                    params={"q": query, "setmkt": "en-US", "setlang": "en"},
                    headers={"User-Agent": self.USER_AGENT},
                    timeout=10,
                )
                soup = self._soup(r.text)
                for li in soup.select("li.b_algo"):
                    h2 = li.find("h2")
                    a = h2.find("a") if h2 else None
                    if not a:
                        continue
                    title = a.get_text(strip=True)
                    href = a.get("href", "")
                    el = li.select_one("p, .b_caption p, .snippet")
                    snippet = el.get_text(strip=True) if el else ""
                    results.append(SearchResult(title=title, url=href, snippet=snippet, source="bing"))
                    if len(results) >= num:
                        break
            except Exception as e:
                print(f"[WebSearch] Bing 失败: {e}")
        return results


class GithubSearch:
    """GitHub 搜索: 通过 web/API 找仓库"""

    def search_repos(self, keyword: str, language: str = "", min_stars: int = 50, limit: int = 10) -> List[Dict]:
        """返回 [{name, full_name, url, stars, description, language, topics}]"""
        headers = {"Accept": "application/vnd.github.v3+json", "User-Agent": "auto-saas-agent"}
        if config.GITHUB_TOKEN:
            headers["Authorization"] = f"token {config.GITHUB_TOKEN}"
        q = keyword
        if language:
            q += f" language:{language}"
        q += f" stars:>={min_stars}"
        params = {"q": q, "sort": "stars", "order": "desc", "per_page": limit}
        try:
            r = requests.get(
                "https://api.github.com/search/repositories",
                params=params,
                headers=headers,
                timeout=20,
            )
            r.raise_for_status()
            items = r.json().get("items", [])
            out = []
            for it in items:
                out.append(
                    {
                        "name": it["name"],
                        "full_name": it["full_name"],
                        "url": it["html_url"],
                        "stars": it["stargazers_count"],
                        "description": it.get("description") or "",
                        "language": it.get("language") or "",
                        "topics": it.get("topics", []),
                        "updated_at": it.get("updated_at", ""),
                        "has_pages": bool(it.get("has_pages")),
                        "homepage": it.get("homepage") or "",
                    }
                )
            return out
        except Exception as e:
            print(f"[GithubSearch] API 搜索失败: {e}，回退到 web 抓取")
            return self._search_web(keyword, limit)

    def _search_web(self, keyword: str, limit: int) -> List[Dict]:
        """API 不通时的 web 回退"""
        headers = {"User-Agent": "Mozilla/5.0"}
        url = f"https://github.com/search?q={requests.utils.quote(keyword)}&type=repositories&s=stars&o=desc"
        r = requests.get(url, headers=headers, timeout=20)
        try:
            soup = BeautifulSoup(r.text, "lxml")
        except Exception:
            soup = BeautifulSoup(r.text, "html.parser")
        out = []
        for a in soup.select('a[href*="/"] h3, div.PXMUvg a'):
            pass
        # GitHub 反爬很强，直接改用通用搜索引擎中转
        ws = WebSearch()
        for sr in ws.search(f"GitHub {keyword} repository", num=limit):
            m = re.match(r"https?://github\.com/([^/]+)/([^/]+)", sr.url)
            if m:
                owner, name = m.group(1), m.group(2)
                out.append(
                    {
                        "name": name,
                        "full_name": f"{owner}/{name}",
                        "url": sr.url,
                        "stars": -1,
                        "description": sr.snippet[:200],
                        "language": "",
                        "topics": [],
                        "updated_at": "",
                        "has_pages": False,
                        "homepage": "",
                    }
                )
        return out

    def fetch_readme(self, full_name: str) -> str:
        """获取仓库 README 纯文本内容"""
        headers = {"Accept": "application/vnd.github.v3+json", "User-Agent": "auto-saas-agent"}
        if config.GITHUB_TOKEN:
            headers["Authorization"] = f"token {config.GITHUB_TOKEN}"
        try:
            r = requests.get(
                f"https://api.github.com/repos/{full_name}/readme",
                headers=headers,
                timeout=20,
            )
            r.raise_for_status()
            import base64
            content = r.json().get("content", "")
            return base64.b64decode(content).decode("utf-8", errors="ignore")
        except Exception:
            # 回退：直接取默认分支的 README.md
            for branch in ["main", "master"]:
                for fn in ["README.md", "README.MD", "README", "README.rst", "readme.md"]:
                    try:
                        raw = f"https://raw.githubusercontent.com/{full_name}/{branch}/{fn}"
                        r2 = requests.get(raw, timeout=20)
                        if r2.status_code == 200:
                            return r2.text
                    except Exception:
                        continue
        return ""

    def list_files(self, full_name: str) -> List[str]:
        """列出仓库顶层文件/目录"""
        headers = {"Accept": "application/vnd.github.v3+json", "User-Agent": "auto-saas-agent"}
        if config.GITHUB_TOKEN:
            headers["Authorization"] = f"token {config.GITHUB_TOKEN}"
        try:
            r = requests.get(
                f"https://api.github.com/repos/{full_name}/contents/",
                headers=headers,
                timeout=20,
            )
            r.raise_for_status()
            data = r.json()
            if isinstance(data, list):
                return [item["name"] for item in data]
        except Exception:
            pass
        return []


class Scraper:
    """通用网页抓取，返回标题+正文纯文本"""

    def scrape(self, url: str, max_chars: int = 8000) -> Dict:
        try:
            r = requests.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                timeout=20,
            )
            r.encoding = r.apparent_encoding or "utf-8"
            try:
                soup = BeautifulSoup(r.text, "lxml")
            except Exception:
                soup = BeautifulSoup(r.text, "html.parser")
            title = (soup.title.get_text(strip=True) if soup.title else "") or url
            for bad in soup.select("script, style, nav, footer, aside, .ad, [class*='ad-']"):
                bad.decompose()
            text_parts = []
            for tag in soup.select("p, h1, h2, h3, h4, li"):
                txt = tag.get_text(" ", strip=True)
                if len(txt) > 10:
                    text_parts.append(txt)
            text = "\n".join(text_parts)
            if len(text) > max_chars:
                text = text[:max_chars] + "..."
            return {"url": url, "title": title, "text": text, "length": len(text)}
        except Exception as e:
            return {"url": url, "title": "", "text": f"[抓取失败: {e}]", "length": 0}


class FileOps:
    """文件读写"""

    @staticmethod
    def write(path: str, content: str) -> str:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return str(p)

    @staticmethod
    def read(path: str) -> str:
        return Path(path).read_text(encoding="utf-8")

    @staticmethod
    def write_bytes(path: str, data: bytes) -> str:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return str(p)

    @staticmethod
    def list_dir(path: str) -> List[str]:
        return [str(x) for x in Path(path).iterdir()]


# ---------- 已禁用 ----------
# class CodeRunner:
#     """在本地沙箱中运行 Python 脚本 (谨慎使用)
#     注意: 此功能存在远程代码执行风险，已暂时禁用。
#     如需启用，必须添加白名单路径限制 + 超时保护。
# """
#     ...



# ---------- 便捷单例 ----------
web_search = WebSearch()
github = GithubSearch()
scraper = Scraper()
files = FileOps()
# CodeRunner 已禁用 (RCE 风险)，相关单例不在创建
