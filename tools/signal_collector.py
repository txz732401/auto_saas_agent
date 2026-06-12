"""信号采集层: 从多个来源抓取趋势数据，用于商机发现。

来源:
  1. Google Trends - 搜索热度趋势
  2. Reddit - 热门帖子标题和评论
  3. GitHub Trending - 最近热门仓库
  4. X (Twitter) - 热门话题标签 (用 snscrape，需要安装)

输出:
  每个信号包含: keyword, source, score, trend, volume, timestamp
  score: 0-100 热度分数
  trend: 'up'/'down'/'stable'
  volume: 相对量级 (0-10)
"""
from __future__ import annotations
import time
import json
import re
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timedelta

import requests
from bs4 import BeautifulSoup


def scrape_google_trends(keywords: Optional[List[str]] = None) -> List[Dict]:
    """抓取 Google Trends 热门搜索。
    因为 pytrends 有配额限制，用简单的 HTML 解析。
    """
    results = []
    try:
        url = "https://trends.google.com/trends/trendingsearches/daily/rss?geo=US"
        resp = requests.get(url, timeout=15)
        if resp.status_code != 200:
            url = "https://trends.google.com/trends/hottrends/visualize/internal/data"
            resp = requests.get(url, timeout=15)
            if resp.status_code == 200:
                try:
                    data = resp.json()
                    for item in data.get("default", {}).get("trendingSearchesDays", []):
                        for trend in item.get("trendingSearches", []):
                            title = trend.get("title", {}).get("query", "")
                            if title and len(title) <= 50:
                                score = min(100, int(trend.get("formattedTraffic", "50").replace(",", "")) / 1000)
                                results.append({
                                    "keyword": title.strip(),
                                    "source": "google_trends",
                                    "score": round(min(100, score), 1),
                                    "trend": "up",
                                    "volume": min(10, round(score / 10)),
                                    "meta": {"traffic": trend.get("formattedTraffic", "")},
                                    "created_at": int(time.time()),
                                })
                except Exception:
                    pass
        else:
            # RSS 格式
            soup = BeautifulSoup(resp.text, "xml")
            for item in soup.find_all("item")[:30]:
                title = item.title.text.strip() if item.title else ""
                if title and len(title) <= 50:
                    results.append({
                        "keyword": title,
                        "source": "google_trends",
                        "score": 60 + (30 - len(results)) * 1.3,  # 排名越高分数越高
                        "trend": "up",
                        "volume": min(10, 5 + len(results) // 6),
                        "meta": {"position": len(results) + 1},
                        "created_at": int(time.time()),
                    })
    except Exception as e:
        print(f"[signal_collector] Google Trends 抓取失败: {e}")
    return results


def scrape_reddit_hot(subreddits: Optional[List[str]] = None) -> List[Dict]:
    """抓取 Reddit 热门帖子标题。"""
    results = []
    subreddits = subreddits or ["programming", "tech", "webdev", "learnprogramming", "opensource", "ai"]
    try:
        for sub in subreddits[:5]:
            url = f"https://www.reddit.com/r/{sub}/hot.json?limit=20"
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            if resp.status_code != 200:
                continue
            data = resp.json()
            for child in data.get("data", {}).get("children", []):
                post = child.get("data", {})
                title = post.get("title", "").strip()
                if not title or len(title) > 100:
                    continue
                score = post.get("score", 0)
                comments = post.get("num_comments", 0)
                # 分数 = 基础分 + 点赞数/100 + 评论数/10
                base_score = max(40, min(80, score / 100 + comments / 10))
                results.append({
                    "keyword": title,
                    "source": f"reddit_{sub}",
                    "score": round(base_score, 1),
                    "trend": "up" if score > 500 else "stable",
                    "volume": min(10, round((score + comments) / 200)),
                    "meta": {"subreddit": sub, "score": score, "comments": comments},
                    "created_at": int(time.time()),
                })
    except Exception as e:
        print(f"[signal_collector] Reddit 抓取失败: {e}")
    return results


def scrape_github_trending(language: str = "python") -> List[Dict]:
    """抓取 GitHub Trending。"""
    results = []
    try:
        url = f"https://github.com/trending/{language}?since=daily"
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if resp.status_code != 200:
            return results
        soup = BeautifulSoup(resp.text, "html.parser")
        for repo in soup.find_all("article", class_="Box-row")[:15]:
            title_elem = repo.find("h2")
            if not title_elem:
                title_elem = repo.find("a", href=True)
            if not title_elem:
                continue
            title = title_elem.get_text(strip=True) if title_elem else ""
            if not title or "/" not in title:
                continue
            # 提取仓库名 (owner/name)
            parts = title.split("/")
            title = f"{parts[-2].strip()}/{parts[-1].strip()}" if len(parts) >= 2 else title.strip()
            if len(title) > 100:
                continue
            desc_elem = repo.find("p")
            desc = desc_elem.get_text(strip=True) if desc_elem else ""
            stars_elem = repo.find("span", class_="d-inline-block")
            if stars_elem:
                stars_text = stars_elem.get_text(strip=True).replace(",", "")
                stars = int(stars_text) if stars_text.isdigit() else 0
            else:
                stars = 0
            trend_elem = repo.find("span", class_="text-green")
            trend_str = trend_elem.get_text(strip=True) if trend_elem else "0"
            trend_clean = re.sub(r"[^\d]", "", trend_str)
            trend = int(trend_clean) if trend_clean.isdigit() else 0
            score = min(100, 50 + stars / 500 + trend / 10)
            results.append({
                "keyword": title,
                "source": "github_trending",
                "score": round(score, 1),
                "trend": "up" if trend > 100 else "stable",
                "volume": min(10, round(stars / 5000)),
                "meta": {"description": desc, "stars": stars, "trend_stars": trend},
                "created_at": int(time.time()),
            })
    except Exception as e:
        print(f"[signal_collector] GitHub Trending 抓取失败: {e}")
    return results


def scrape_juejin_hot() -> List[Dict]:
    """抓取掘金热榜（国内数据源）。"""
    results = []
    try:
        url = "https://api.juejin.cn/hot_api/v1/get_hot_list"
        resp = requests.get(url, timeout=15)
        if resp.status_code != 200:
            return results
        data = resp.json()
        for item in data.get("data", {}).get("list", [])[:20]:
            title = item.get("title", "").strip()
            if not title or len(title) > 80:
                continue
            hot = item.get("hot", 0)
            score = min(100, 40 + hot / 1000)
            results.append({
                "keyword": title,
                "source": "juejin",
                "score": round(score, 1),
                "trend": "up" if hot > 5000 else "stable",
                "volume": min(10, round(hot / 2000)),
                "meta": {"hot": hot, "category": item.get("category", "")},
                "created_at": int(time.time()),
            })
    except Exception as e:
        print(f"[signal_collector] 掘金抓取失败: {e}")
    return results


def scrape_zhihu_hot() -> List[Dict]:
    """抓取知乎热榜（国内数据源）。"""
    results = []
    try:
        url = "https://www.zhihu.com/api/v3/feed/topstory/hot-list"
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if resp.status_code != 200:
            return results
        data = resp.json()
        for item in data.get("data", [])[:20]:
            target = item.get("target", {})
            title = target.get("title", "").strip() or target.get("question", {}).get("title", "").strip()
            if not title or len(title) > 100:
                continue
            hot = item.get("detail_text", "0")
            hot_num = int(re.sub(r"[^\d]", "", hot)) if hot else 0
            score = min(100, 40 + hot_num / 500)
            results.append({
                "keyword": title,
                "source": "zhihu",
                "score": round(score, 1),
                "trend": "up" if hot_num > 5000 else "stable",
                "volume": min(10, round(hot_num / 3000)),
                "meta": {"hot": hot_num},
                "created_at": int(time.time()),
            })
    except Exception as e:
        print(f"[signal_collector] 知乎抓取失败: {e}")
    return results


def get_mock_signals() -> List[Dict]:
    """Mock 数据（当网络不通时使用）。"""
    now = int(time.time())
    mock_data = [
        # AI/ML 相关
        {"keyword": "LLM agent framework", "source": "github_trending", "score": 85.0, "trend": "up", "volume": 9},
        {"keyword": "RAG retrieval augmented generation", "source": "github_trending", "score": 78.0, "trend": "up", "volume": 8},
        {"keyword": "AI 智能体 自动工作", "source": "juejin", "score": 82.0, "trend": "up", "volume": 8},
        {"keyword": "LangChain 教程", "source": "zhihu", "score": 75.0, "trend": "up", "volume": 7},
        # 开发者工具
        {"keyword": "JSON formatter tool", "source": "github_trending", "score": 70.0, "trend": "stable", "volume": 6},
        {"keyword": "Markdown editor", "source": "github_trending", "score": 68.0, "trend": "stable", "volume": 6},
        {"keyword": "代码格式化工具", "source": "juejin", "score": 72.0, "trend": "up", "volume": 7},
        {"keyword": "API mock server", "source": "github_trending", "score": 65.0, "trend": "stable", "volume": 5},
        # 热门技术
        {"keyword": "WebAssembly wasm", "source": "github_trending", "score": 73.0, "trend": "up", "volume": 7},
        {"keyword": "React Server Components", "source": "github_trending", "score": 76.0, "trend": "up", "volume": 8},
        {"keyword": "TypeScript 5.0", "source": "juejin", "score": 70.0, "trend": "stable", "volume": 6},
        {"keyword": "Vue 3 composition API", "source": "zhihu", "score": 68.0, "trend": "stable", "volume": 6},
        # 生产力工具
        {"keyword": "番茄钟 时间管理", "source": "juejin", "score": 65.0, "trend": "stable", "volume": 5},
        {"keyword": "密码管理器", "source": "github_trending", "score": 62.0, "trend": "stable", "volume": 5},
        {"keyword": "笔记应用 Notion", "source": "zhihu", "score": 60.0, "trend": "stable", "volume": 5},
        # 数据相关
        {"keyword": "数据可视化 chart", "source": "github_trending", "score": 68.0, "trend": "stable", "volume": 6},
        {"keyword": "Excel 转 JSON", "source": "juejin", "score": 63.0, "trend": "stable", "volume": 5},
        {"keyword": "CSV 处理工具", "source": "github_trending", "score": 60.0, "trend": "stable", "volume": 4},
    ]
    for item in mock_data:
        item["created_at"] = now
        item["meta"] = {}
    return mock_data


# ========== 中文市场信号采集 ==========

def scrape_weibo_hot() -> List[Dict]:
    """抓取微博热搜榜。"""
    results = []
    try:
        url = "https://top.baidu.com/api/boards/getUsualApi?platform=pc&tag=1"
        resp = requests.get(url, timeout=15)
        if resp.status_code == 200:
            try:
                data = resp.json()
                hot_list = data.get("data", {}).get("hotList", [])
                for i, item in enumerate(hot_list[:20]):
                    word = item.get("hotWord", "").strip()
                    if not word or len(word) > 50:
                        continue
                    score = max(60, 100 - i * 2)  # 排名越高分数越高
                    results.append({
                        "keyword": word,
                        "source": "weibo_hot",
                        "score": round(score, 1),
                        "trend": "up",
                        "volume": min(10, 10 - i // 2),
                        "meta": {"position": i + 1, "desc": item.get("wordSchema", "")},
                        "created_at": int(time.time()),
                    })
            except Exception:
                pass
        if not results:
            # 备用: 简单抓取
            url2 = "https://s.weibo.com/top/summary"
            resp2 = requests.get(url2, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://weibo.com"}, timeout=10)
            if resp2.status_code == 200:
                soup = BeautifulSoup(resp2.text, "html.parser")
                for item in soup.select("td.td_01, td.td_02")[:20]:
                    tds = item.select("td")
                    if len(tds) >= 2:
                        word = tds[1].get_text(strip=True)
                        if word and len(word) < 30:
                            results.append({
                                "keyword": word,
                                "source": "weibo_hot",
                                "score": 60,
                                "trend": "stable",
                                "volume": 5,
                                "meta": {},
                                "created_at": int(time.time()),
                            })
    except Exception as e:
        print(f"[signal_collector] 微博热搜抓取失败: {e}")
    return results


def scrape_baidu_trends(keywords: Optional[List[str]] = None) -> List[Dict]:
    """抓取百度指数趋势（指定关键词）。"""
    results = []
    keywords = keywords or [
        "AI工具", "在线工具", "效率软件", "程序员工具",
        "微信小程序", "ChatGPT", "GPT", "AI绘图",
        "自动化", "Python", "数据分析"
    ]
    try:
        for kw in keywords[:10]:
            # 百度指数需要登录，这里用百度搜索风云榜做替代
            url = f"https://top.baidu.com/board?tab=realtime"
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            for item in soup.select(".c-single-img-2, .category-item")[:10]:
                title_el = item.select_one(".c-title, .title")
                if not title_el:
                    continue
                title = title_el.get_text(strip=True)
                if not title or len(title) > 40:
                    continue
                results.append({
                    "keyword": title,
                    "source": "baidu_trend",
                    "score": 65,
                    "trend": "up",
                    "volume": 6,
                    "meta": {"search_term": kw},
                    "created_at": int(time.time()),
                })
            break  # 只需要抓一次页面
    except Exception as e:
        print(f"[signal_collector] 百度趋势抓取失败: {e}")
    return results


def scrape_sogou_wechat(keywords: Optional[List[str]] = None) -> List[Dict]:
    """抓取搜狗微信热门文章（通过关键词搜索）。"""
    results = []
    keywords = keywords or [
        "工具", "软件", "在线", "小程序", "效率",
        "自动化", "AI", "Python", "开发"
    ]
    try:
        for kw in keywords[:5]:
            url = f"https://weixin.sogou.com/weixin?type=2&query={requests.utils.quote(kw)}&ie=utf8"
            resp = requests.get(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": "https://weixin.sogou.com/",
                },
                timeout=15,
            )
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            for item in soup.select("div.txt-box")[:10]:
                title_el = item.select_one("h3 a, .tit a")
                if not title_el:
                    continue
                title = title_el.get_text(strip=True)
                if not title or len(title) > 60:
                    continue
                # 看阅读量
                read_el = item.select_one(".s-p, .account + span")
                read_text = read_el.get_text(strip=True) if read_el else "0"
                read_num = int(re.sub(r"[^\d]", "", read_text)) if re.sub(r"[^\d]", "", read_text) else 0
                score = min(100, 50 + read_num / 1000)
                results.append({
                    "keyword": title,
                    "source": "sogou_wechat",
                    "score": round(score, 1),
                    "trend": "stable",
                    "volume": min(10, round(read_num / 5000)),
                    "meta": {"query": kw, "reads": read_num},
                    "created_at": int(time.time()),
                })
            if results:
                break
    except Exception as e:
        print(f"[signal_collector] 搜狗微信抓取失败: {e}")
    return results


def scrape_xianyu(keyword: str = "工具") -> List[Dict]:
    """抓取闲鱼在售商品信息（评估市场需求量）。
    返回: 产品方向建议 + 价格分布
    """
    results = []
    try:
        url = f"https://s.2.taobao.com/list?q={requests.utils.quote(keyword)}&cat=2&searchSource=function"
        resp = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Referer": "https://2.taobao.com",
            },
            timeout=15,
        )
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            # 尝试找商品数量
            count_el = soup.select_one(".total-count, .nums, .goods-count")
            count_text = count_el.get_text(strip=True) if count_el else ""
            count_num = int(re.sub(r"[^\d]", "", count_text)) if count_text else 0

            # 抓前 10 个商品的价格和想要数
            prices = []
            wants = 0
            for item in soup.select(".item, .goods-item")[:10]:
                price_el = item.select_one(".price, .item-price")
                price_text = price_el.get_text(strip=True) if price_el else "0"
                price = float(re.sub(r"[^\d.]", "", price_text)) if re.sub(r"[^\d.]", "", price_text) else 0
                if price > 0:
                    prices.append(price)
                want_el = item.select_one(".want, .want-num")
                if want_el:
                    want_text = want_el.get_text(strip=True)
                    want_num = int(re.sub(r"[^\d]", "", want_text)) if re.sub(r"[^\d]", "", want_text) else 0
                    wants += want_num

            avg_price = round(sum(prices) / len(prices), 1) if prices else 0
            results.append({
                "keyword": keyword,
                "source": "xianyu",
                "score": min(100, 50 + count_num / 50),  # 在售越多分数越高
                "trend": "stable",
                "volume": min(10, count_num // 20),
                "meta": {
                    "on_sale_count": count_num,
                    "avg_price": avg_price,
                    "total_wants": wants,
                    "price_range": f"{min(prices):.0f}-{max(prices):.0f}" if prices else "未知",
                    "opportunity": "high" if count_num > 10 and avg_price > 5 else "medium" if count_num > 5 else "low",
                },
                "created_at": int(time.time()),
            })
    except Exception as e:
        print(f"[signal_collector] 闲鱼抓取失败: {e}")
    return results


def scrape_36kr_hot() -> List[Dict]:
    """抓取 36kr 创业热点。"""
    results = []
    try:
        url = "https://36kr.com/api/newsflash/index?per_page=20&page=1"
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://36kr.com/"},
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            items = data.get("data", {}).get("items", []) or []
            for item in items[:20]:
                title = item.get("title", "").strip()
                if not title or len(title) > 60:
                    continue
                results.append({
                    "keyword": title,
                    "source": "36kr",
                    "score": 65,
                    "trend": "up",
                    "volume": 6,
                    "meta": {"category": item.get("column_name", ""), "views": item.get("views", 0)},
                    "created_at": int(time.time()),
                })
    except Exception as e:
        print(f"[signal_collector] 36kr 抓取失败: {e}")
    return results


def research_keyword(keyword: str) -> Dict:
    """对一个关键词做中文市场调研，返回分析报告。

    这个函数是 Agent 的"市场调研工具"：
    1. 搜闲鱼看需求量和价格
    2. 搜微博看热度
    3. 综合给出建议
    """
    report = {
        "keyword": keyword,
        "weibo": {},
        "xianyu": {},
        "github": {},
        "recommendation": "",
        "price_range": "",
        "platform": "",
    }

    # 1. 闲鱼调研
    xianyu_results = scrape_xianyu(keyword)
    if xianyu_results:
        x = xianyu_results[0]
        report["xianyu"] = x["meta"]
        opp = x["meta"].get("opportunity", "low")
        if opp == "high":
            report["recommendation"] = f"闲鱼有 {x['meta'].get('on_sale_count', 0)} 件在售，均价 {x['meta'].get('avg_price', 0)} 元，需求较强"
            report["price_range"] = f"{x['meta'].get('price_range', '')} 元"
            report["platform"] = "闲鱼"
        elif opp == "medium":
            report["recommendation"] = f"闲鱼有 {x['meta'].get('on_sale_count', 0)} 件在售，价格 {x['meta'].get('avg_price', 0)} 元，有一定需求但竞争不大"
            report["price_range"] = f"{x['meta'].get('price_range', '')} 元"
            report["platform"] = "闲鱼"
        else:
            report["recommendation"] = "闲鱼几乎无竞品，属于蓝海，但需求可能较小，建议先做 MVP 验证"

    # 2. 微博热度（搜相关话题）
    try:
        ws = WebSearch()
        hits = ws.search(f"微博 {keyword} 热度 讨论", num=3)
        if hits:
            report["weibo"] = {
                "top_result": hits[0].title if hits else "",
                "discussion": "有相关讨论" if hits else "未发现明显热度",
            }
    except Exception:
        pass

    # 3. GitHub 有没有相关项目（中文开发者生态）
    try:
        gs = GithubSearch()
        repos = gs.search_repos(keyword, min_stars=10, limit=5)
        if repos:
            report["github"] = {
                "repo_count": len(repos),
                "top_repo": repos[0].get("full_name", "") if repos else "",
                "top_stars": repos[0].get("stars", 0) if repos else 0,
            }
            if repos[0].get("stars", 0) > 100:
                report["recommendation"] += f"\nGitHub 上有 {len(repos)} 个相关项目，Star 最高 {repos[0].get('stars', 0)}，说明开发者有需求。"
    except Exception:
        pass

    return report


def extract_keywords(text: str) -> List[str]:
    """从文本中提取有意义的关键词/短语（用于从帖子标题生成搜索词）。"""
    text = text.lower()
    words = re.findall(r"[a-zA-Z][a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]+", text)
    # 过滤常见词
    stopwords = {"the", "and", "for", "that", "with", "this", "from", "have",
                 "will", "your", "not", "are", "about", "into", "has", "its",
                 "also", "when", "than", "been", "would", "were", "very",
                 "these", "what", "there", "their", "between", "after", "should"}
    filtered = [w for w in words if w.lower() not in stopwords and len(w) >= 3]
    # 提取 2-3 词组合
    phrases = []
    for i in range(len(filtered) - 1):
        phrases.append(f"{filtered[i]} {filtered[i+1]}")
    return list(set(filtered[:20] + phrases[:10]))


def collect_all_signals(keywords: Optional[List[str]] = None) -> List[Dict]:
    """收集所有来源的信号，去重并打分。"""
    all_signals = []
    sources_tried = []
    sources_success = []

    # 收集各来源信号
    sigs = scrape_google_trends(keywords)
    sources_tried.append("google_trends")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("google_trends")

    sigs = scrape_reddit_hot()
    sources_tried.append("reddit")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("reddit")

    sigs = scrape_github_trending()
    sources_tried.append("github")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("github")

    sigs = scrape_juejin_hot()
    sources_tried.append("juejin")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("juejin")

    sigs = scrape_zhihu_hot()
    sources_tried.append("zhihu")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("zhihu")

    # ---- 中文市场信号源 ----
    sigs = scrape_weibo_hot()
    sources_tried.append("weibo_hot")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("weibo_hot")

    sigs = scrape_36kr_hot()
    sources_tried.append("36kr")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("36kr")

    sigs = scrape_sogou_wechat(keywords)
    sources_tried.append("sogou_wechat")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("sogou_wechat")

    sigs = scrape_baidu_trends(keywords)
    sources_tried.append("baidu_trend")
    if sigs:
        all_signals.extend(sigs)
        sources_success.append("baidu_trend")

    # 如果所有数据源都失败，使用 mock 数据
    if not all_signals:
        print(f"[signal_collector] 所有数据源都失败，使用 mock 数据")
        all_signals = get_mock_signals()
        sources_success.append("mock")

    print(f"[signal_collector] 来源尝试: {sources_tried} | 成功: {sources_success}")

    # 去重：相同关键词取最高分
    by_keyword = {}
    for sig in all_signals:
        key = sig["keyword"].lower()
        if key not in by_keyword or sig["score"] > by_keyword[key]["score"]:
            by_keyword[key] = sig.copy()
    # 按分数排序
    sorted_list = sorted(by_keyword.values(), key=lambda x: -x["score"])
    # 取前 50 个
    return sorted_list[:50]


def rank_opportunities(signals: List[Dict]) -> List[Dict]:
    """给信号打分，输出商机排名。
    权重: Google Trends (20%) + Reddit (15%) + GitHub (25%) + 掘金 (20%) + 知乎 (20%)
    """
    # 按来源分组统计（中文市场权重高）
    source_weights = {
        # 国外
        "github_trending": 0.15,
        "juejin": 0.10,
        "zhihu": 0.10,
        # 国内（优先级高）
        "weibo_hot": 0.20,
        "36kr": 0.15,
        "baidu_trend": 0.10,
        "sogou_wechat": 0.10,
        "xianyu": 0.10,  # 闲鱼是结果不是信号，所以权重低
        # 其他
        "google_trends": 0.05,
        "reddit_": 0.05,
        "mock": 0.0,  # mock 数据不参与排名
    }
    opportunities = []
    keywords_seen = set()
    for sig in signals:
        keyword = sig["keyword"].lower()
        if keyword in keywords_seen:
            continue
        keywords_seen.add(keyword)
        # 找这个关键词在所有来源的分数
        same_keyword = [s for s in signals if s["keyword"].lower() == keyword]
        total_score = 0
        count = 0
        for s in same_keyword:
            source = s["source"]
            weight = 0.3  # 默认权重
            for sw in source_weights:
                if source.startswith(sw):
                    weight = source_weights[sw]
                    break
            total_score += s["score"] * weight
            count += 1
        avg_score = round(total_score / max(count, 1), 1)
        # 提取相关关键词
        related_keywords = extract_keywords(keyword)
        opportunities.append({
            "keyword": keyword,
            "score": avg_score,
            "sources": [s["source"] for s in same_keyword],
            "sources_count": len(same_keyword),
            "related_keywords": related_keywords[:5],
            "trend": max([s["trend"] for s in same_keyword], key={"up": 2, "stable": 1, "down": 0}.get, default="stable"),
            "volume": sum(s["volume"] for s in same_keyword) // len(same_keyword),
            "created_at": int(time.time()),
        })
    # 排序输出前 20
    opportunities.sort(key=lambda x: -x["score"])
    return opportunities[:20]


def main():
    """测试采集"""
    print("[signal_collector] 开始收集信号...")
    signals = collect_all_signals()
    print(f"收集到 {len(signals)} 个原始信号")
    opportunities = rank_opportunities(signals)
    print("\n商机排名 (前 10):")
    for i, opp in enumerate(opportunities[:10], 1):
        print(f"{i}. {opp['keyword']} (score: {opp['score']}, sources: {opp['sources']})")
    return opportunities


if __name__ == "__main__":
    main()
