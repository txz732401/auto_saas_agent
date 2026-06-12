"""核心 Agent: 需求发现 → 产品设计 → 生成 → 上架 → 反思"""
from __future__ import annotations
import json
import time
import re
from pathlib import Path
from typing import List, Dict, Optional

import config
from models.router import chat, parse_json, router
from tools.search_tools import web_search, github, scraper, files
from memory import memory
from skills.saas_builder import design_product, build_product, ProductBrief


class AutoSaaSAgent:
    # 每轮最大允许的 Token 成本（美元），超过则跳过 AI 调用
    MAX_COST_PER_CYCLE = float(getattr(config, "MAX_COST_PER_CYCLE", 1.0))

    def __init__(self):
        self.cycle_no = self._next_cycle_no()
        self.start_cost = router.cost_tracker
        self.idea_seeds = [
            "开发者效率工具", "文本格式化/校验/转换", "JSON/YAML/CSV",
            "Markdown 工具", "正则测试", "API Mock/文档", "数据可视化",
            "代码片段库", "密码/加密工具", "颜色/单位转换",
            "计时/番茄钟", "学习闪卡", "思维导图",
        ]

    def _check_budget(self) -> bool:
        """检查是否超预算。超预算时跳过 AI 调用，只做规则兜底。"""
        if not router.available_providers:
            return False  # 没有模型，直接用规则
        cycle_cost = router.cost_tracker - self.start_cost
        if cycle_cost > self.MAX_COST_PER_CYCLE:
            print(f"[预算] 本轮已花 ${cycle_cost:.4f}，超过上限 ${self.MAX_COST_PER_CYCLE}，跳过 AI 调用")
            return True
        return False

    # ---------- 主循环 ----------
    def run_one_cycle(self, seed_hint: str = "") -> Dict:
        print(f"\n{'='*60}\n[Agent] 开始第 {self.cycle_no} 轮循环\n{'='*60}")

        # 先做一次产品健康度复盘
        health_review = self._review_product_health()
        # 根据复盘结果自动执行反馈（expand / tweak / kill）
        feedback_result = self._apply_feedback(health_review)
        if any(feedback_result.values()):
            print(f"[反馈] 执行结果: {feedback_result}")

        # 阶段 1: 需求发现
        print("\n>> [阶段 1/6] 需求发现: 扫描市场 + 从 GitHub 挖趋势")
        idea = self._stage_ideation(seed_hint)
        if not idea:
            return {"status": "fail", "stage": "ideation", "reason": "没找到可落地的想法"}
        memory.log_cycle(
            self.cycle_no, "ideation",
            input=seed_hint or ",".join(self.idea_seeds),
            decision=idea.get("summary", ""),
            cost=router.cost_tracker - self.start_cost,
        )

        # 阶段 2: 中文市场调研（闲鱼 + 微博 + GitHub 综合）
        print("\n>> [阶段 2/6] 中文市场调研")
        research = self._stage_market_research(idea)
        memory.log_cycle(
            self.cycle_no, "market_research",
            input=idea.get("keyword", ""),
            decision=research.get("report", {}).get("recommendation", "")[:100] if research.get("ok") else "调研失败",
            cost=router.cost_tracker - self.start_cost,
        )

        # 阶段 3: GitHub 资源收集
        print("\n>> [阶段 3/6] 找 GitHub 开源库来整合")
        repos = self._stage_collect_github(idea)
        memory.log_cycle(
            self.cycle_no, "github_scan",
            input=idea.get("keyword", ""),
            decision=f"收集到 {len(repos)} 个仓库",
            cost=router.cost_tracker - self.start_cost,
        )
        if not repos:
            # 没有 GitHub 结果也继续，用空列表 + 通用模板
            print("   [warn] GitHub 搜索失败，用通用模式继续")

        # 阶段 4: 产品设计 brief
        print("\n>> [阶段 4/6] 产品设计 brief")
        brief = design_product(idea, repos)
        if not brief:
            return {"status": "fail", "stage": "design", "reason": "产品设计失败"}
        print(f"   -> {brief.name}: {brief.tagline}")
        memory.log_cycle(
            self.cycle_no, "design",
            input=json.dumps(idea, ensure_ascii=False),
            decision=brief.name + " | " + brief.tagline,
            cost=router.cost_tracker - self.start_cost,
        )

        # 阶段 5: 生成产品文件
        print("\n>> [阶段 5/6] 生成产品文件")
        built = build_product(brief, repos)
        if not built:
            return {"status": "fail", "stage": "build", "reason": "文件生成失败"}
        memory.log_cycle(
            self.cycle_no, "build",
            input=brief.name,
            decision="文件写入 " + built["project_dir"],
            output_path=built["project_dir"],
            cost=router.cost_tracker - self.start_cost,
        )

        # 阶段 6: 上架/预览 + 反思
        print("\n>> [阶段 6/6] 上架/反思")
        launch = self._stage_launch(brief, built)
        review = self._stage_review(brief, built, idea, repos)

        self.cycle_no += 1
        total_cost = router.cost_tracker - self.start_cost
        return {
            "status": "ok",
            "cycle_no": self.cycle_no - 1,
            "product": brief.name,
            "slug": brief.slug,
            "local_path": built["project_dir"],
            "preview_url": launch.get("preview_url", ""),
            "review": review,
            "cost_estimate_usd": round(total_cost, 6),
        }

    def _stage_market_research(self, idea: Dict) -> Dict:
        """对 AI 选中的方向做中文市场调研（闲鱼 + 微博 + GitHub）。
        返回: 调研报告，包含闲鱼价格区间、市场机会判断。
        """
        keyword = idea.get("keyword", "")
        if not keyword:
            return {"ok": False}
        try:
            from tools.signal_collector import research_keyword
            report = research_keyword(keyword)
            print(f"[市场调研] {keyword}: {report.get('recommendation', '')[:80]}")
            if report.get("price_range"):
                print(f"[市场调研] 建议定价区间: {report['price_range']}")
            if report.get("platform"):
                print(f"[市场调研] 建议平台: {report['platform']}")
            return {"ok": True, "report": report}
        except Exception as e:
            print(f"[市场调研] 失败: {e}")
            return {"ok": False, "error": str(e)}

    # ---------- 各阶段实现 ----------
    def _stage_ideation(self, seed_hint: str) -> Dict:
        """扫描关键词，AI 选一个方向；无 API 时根据 seed_hint + 信号矩阵生成规则方案。"""
        history = memory.summarize_memory_for_prompt()

        # 读取待处理的反馈动作（expand/tweak），优先处理
        pending_raw = memory.get_knowledge("pending_feedback_actions")
        pending_hint = ""
        if pending_raw and pending_raw.get("content"):
            pending_hint = f"\n\n【优先任务】以下现有产品有反馈需要处理:\n{pending_raw['content']}\n你可以：(1) 扩展有销售的产品做 v2，(2) 优化有点击无购买的产品的文案"
            # 消费掉这条 knowledge，避免重复处理
            memory.upsert_knowledge(key="pending_feedback_actions", content="", tags="feedback,done")

        # 获取趋势信号
        trending_keywords = []
        try:
            from tools.signal_collector import collect_all_signals, rank_opportunities
            signals = collect_all_signals()
            opportunities = rank_opportunities(signals)
            memory.save_trend_signals(signals)  # 保存到数据库供后续分析
            trending_keywords = [f"{opp['keyword']} (score:{opp['score']}, sources:{opp['sources_count']})" 
                                for opp in opportunities[:8]]
            print(f"[信号采集] 获取到 {len(opportunities)} 个商机，前 8 个: {', '.join([o['keyword'] for o in opportunities[:8]])}")
        except Exception as e:
            print(f"[信号采集] 失败: {e}，使用默认种子")

        # 优先用趋势关键词，如果没有就用用户给的或默认的
        seed_keyword = (seed_hint or "").strip()
        if not seed_keyword and trending_keywords:
            seed_keyword = trending_keywords[0].split()[0]

        # 先做一轮轻量搜索看趋势
        trends = []
        try:
            hits = web_search.search(f"{seed_keyword} github trending developer tool", num=3)
            trends = [f"- {h.title} | {h.snippet[:60]}" for h in hits[:3]]
        except Exception:
            pass
        trends_text = "\n".join(trends)

        trending_text = "\n".join(trending_keywords) if trending_keywords else "(无)"

        prompt = f"""你要为"独立开发者工具站"选一个今天就能开始做的方向。

用户给出的关键词/方向: {seed_hint or '(未指定)'}

=== 趋势信号 (按热度排序) ===
{trending_text}

=== 候选种子方向 ===
{', '.join(self.idea_seeds)}

=== 外部趋势搜索摘要 ===
{trends_text or '(无)'}

=== 历史记录 ===
{history}
{pending_hint}

请输出严格 JSON:
{{
  "keyword": "搜索 GitHub 时用的英文关键词 (1-2 个词)",
  "summary": "1-2 句话，说明做什么产品",
  "why_now": "为什么这个需求现在有机会",
  "hypothesis": "关于用户痛点的可验证假设",
  "competitor_risk": "要避开的竞品"
}}
只输出 JSON，不加其它文字。"""

        if not self._check_budget():
            resp = chat(prompt, task_type="plan", json_mode=True, temperature=0.9, max_tokens=1200)
            data = parse_json(resp.text) if resp else None
        else:
            resp = None
            data = None
        if data and data.get("keyword"):
            return data
        # Fallback: 规则生成
        cleaned = re.sub(r"[^a-z0-9 ]+", " ", seed_keyword.lower()).strip() or "developer tool"
        words = cleaned.split()
        main_kw = words[0] if words else "tool"
        clean_summary = " ".join(words[:3]).strip()
        return {
            "keyword": main_kw,
            "summary": f"一个关于 {clean_summary} 的在线小工具，整合 GitHub 上最相关的开源项目，浏览器内直接使用。",
            "why_now": "同类需求的 GitHub 搜索量在增长，但缺少简洁好用的纯静态版本。",
            "hypothesis": f"开发者希望在浏览器内完成 {main_kw} 相关任务，不用安装软件。",
            "competitor_risk": f"已有功能强大的 {main_kw} 工具，但往往过于复杂或需要本地安装。",
        }

    def _stage_collect_github(self, idea: Dict) -> List[Dict]:
        """用 idea.keyword 在 GitHub 搜仓库，再让 AI 挑值得整合的"""
        kw = idea.get("keyword") or idea.get("summary", "")
        # 简化: 直接用英文关键词
        repos = github.search_repos(kw, limit=15)
        if not repos:
            return []
        # 让 AI 筛出值得整合的
        repo_blobs = "\n".join([
            f"[{i+1}] {r['full_name']} ★{r['stars']} | {r['language']} | {r['description'][:120]} | {r['url']}"
            for i, r in enumerate(repos)
        ])
        prompt = f"""候选 GitHub 仓库:
{repo_blobs}

请挑 5-8 个"最可能被整合进一个轻量 SaaS 工具"的仓库，输出 JSON:
{{"picked_indexes": [1,3,5], "reason": "挑这些的原因"}}
只输出 JSON。"""
        resp = chat(prompt, task_type="plan", json_mode=True, temperature=0.6, max_tokens=600)
        if not resp:
            return repos[:8]
        data = parse_json(resp.text)
        picked = data.get("picked_indexes", [])
        if not picked:
            return repos[:8]
        result = []
        for idx in picked:
            try:
                result.append(repos[int(idx) - 1])
            except Exception:
                pass
        return result or repos[:8]

    def _stage_launch(self, brief: ProductBrief, built: Dict) -> Dict:
        """上架: 目前只提供本地预览 URL (启动一个 HTTP 服务器)。
        未来可扩展到 GitHub Pages / Vercel / Netlify 自动部署。"""
        preview_url = ""
        # 写一个 "部署清单" 文件
        deploy_guide = f"""# {brief.name} 部署清单

## 方式 A: 本地预览 (推荐先跑通)
```
cd {built['project_dir']}
python -m http.server 8000
# 然后浏览器打开 http://localhost:8000
```

## 方式 B: GitHub Pages
1) 在 GitHub 新建仓库
2) 把本目录 ({built['project_dir']}) 的内容 push 到 main 分支
3) Settings → Pages → main / root → 等 1 分钟即可拿到 URL

## 方式 C: Vercel / Netlify
拖拽本文件夹到 https://vercel.com/new 或 https://app.netlify.com/drop 即可 1 分钟上线。

## 下一步增长实验
- 给核心功能加 1-2 个真实用户试用
- 统计访问量 + 转化率
- 在 {brief.competitor_keywords or ['producthunt','hackernews']} 社区发作品帖
"""
        files.write(str(Path(built["project_dir"]) / "DEPLOY.md"), deploy_guide)

        # 尝试启动一个本地预览 (非阻塞，后台运行)
        try:
            import subprocess
            import threading
            def _serve():
                subprocess.Popen(
                    ["python", "-m", "http.server", "8765"],
                    cwd=built["project_dir"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            threading.Thread(target=_serve, daemon=True).start()
            time.sleep(1)
            preview_url = "http://localhost:8765"
        except Exception:
            preview_url = ""
        return {"preview_url": preview_url, "guide_path": str(Path(built["project_dir"]) / "DEPLOY.md")}

    def _stage_review(self, brief: ProductBrief, built: Dict, idea: Dict, repos: List[Dict]) -> Dict:
        """让 AI 给自己打分: 哪里做得好、哪里要改进、下一轮的建议"""
        files_list = ", ".join(built.get("files", []))
        prompt = f"""作为一个独立开发者，复盘你刚刚完成的第 {self.cycle_no} 轮产出。

产品: {brief.name} ({brief.tagline})
核心功能: {brief.core_features}
技术: {brief.tech_stack}
产出文件: {files_list}
关键词需求假设: {idea.get('hypothesis','')}

请输出 JSON 评估:
{{
  "score_idea": 70,
  "score_ux": 70,
  "score_tech": 70,
  "score_monetizable": 50,
  "strengths": ["3条做得好的地方"],
  "weaknesses": ["3条要改进的地方"],
  "next_actions": ["下一轮应该做什么来验证这个产品", "例如: 加一个真实的 API 集成", "例如: 去 xx 社区发帖", "例如: 写一篇教程引流"],
  "should_continue": true
}}
只输出 JSON。"""
        resp = chat(prompt, task_type="plan", json_mode=True, temperature=0.7, max_tokens=1200)
        review = parse_json(resp.text) if resp else {}
        # 存进知识库
        memory.upsert_knowledge(
            f"cycle-{self.cycle_no}-review-{brief.slug}",
            json.dumps({**review, "brief": brief.name, "slug": brief.slug}, ensure_ascii=False),
            tags="review," + brief.slug,
        )
        # 把产品 brief 也存进去
        memory.upsert_knowledge(
            f"product-{brief.slug}",
            json.dumps({
                "name": brief.name, "slug": brief.slug, "tagline": brief.tagline,
                "description": brief.description, "core_features": brief.core_features,
            }, ensure_ascii=False),
            tags="product," + ",".join(brief.competitor_keywords),
        )
        return review

    def _next_cycle_no(self) -> int:
        cycles = memory.recent_cycles(1)
        return (max((c.get("cycle_no") or 0) for c in cycles) + 1) if cycles else 1

    # ---------- 健康度复盘 ----------
    def _review_product_health(self) -> Dict:
        """每次循环开始时打印产品健康度简报，识别 top 推荐方向。
        把它同时写进 knowledge，让后续 AI 参考。
        """
        products = memory.product_health_report()
        if not products:
            return {"products": 0}

        total_pv = sum(int(p.get("num_pageviews") or 0) for p in products)
        total_clicks = sum(int(p.get("num_buy_clicks") or 0) for p in products)
        total_sales = sum(int(p.get("num_sales") or 0) for p in products)
        total_revenue = round(sum(int(p.get("revenue_cents") or 0) for p in products) / 100.0, 2)

        # 最"有希望"的产品: 有销售 or 点击率 > 0% 的
        expand_candidates = [p for p in products if p.get("suggestion") == "expand"]
        tweak_candidates = [p for p in products if p.get("suggestion") == "tweak_price_or_copy"]
        kill_candidates = [p for p in products if p.get("suggestion") == "kill"]

        summary_lines = [
            f"共 {len(products)} 个产品, {total_pv} PV, {total_clicks} 点击, {total_sales} 销售, ${total_revenue} 收入",
        ]
        if expand_candidates:
            summary_lines.append("推荐加大投入: " + ", ".join(p["slug"] for p in expand_candidates[:3]))
        if tweak_candidates:
            summary_lines.append("建议改文案/价格: " + ", ".join(p["slug"] for p in tweak_candidates[:3]))
        if kill_candidates:
            summary_lines.append("建议下架 (>14天无销售): " + ", ".join(p["slug"] for p in kill_candidates[:5]))

        print("\n[复盘] " + " | ".join(summary_lines))

        # 写入知识库 (用于下一次 ideation 的参考 prompt)
        if len(products) >= 1:
            lines = [f"[{p['slug']}] status={p.get('status','active')} PV={p.get('num_pageviews',0)} clicks={p.get('num_buy_clicks',0)} sales={p.get('num_sales',0)} revenue=${p.get('revenue_usd',0)} score={p.get('review_score',0)} suggestion={p.get('suggestion','observe')}" for p in products[:10]]
            memory.upsert_knowledge(
                key="product_health_review",
                content="产品健康度复盘\n" + "\n".join(lines),
                tags="review,ops",
            )
        return {
            "products": len(products), "pv": total_pv, "sales": total_sales,
            "revenue_usd": total_revenue,
            "expand": [p["slug"] for p in expand_candidates],
            "tweak": [p["slug"] for p in tweak_candidates],
            "kill": [p["slug"] for p in kill_candidates],
        }

    def _apply_feedback(self, review: Dict) -> Dict:
        """根据健康度报告的建议，自动执行对应操作。

        expand  → 找成功产品，做 v2 增强版
        tweak   → 找有点击无购买的产品，改文案/价格重上线
        kill    → 把长期无销售的产品标记为暂停
        """
        results = {"expand": [], "tweak": [], "kill": [], "errors": []}

        # ---------- kill: 长期无销售 → 直接下架（立即执行，无代价） ----------
        for slug in review.get("kill", []):
            ok = memory.update_product_status(slug, "paused", "Agent 自动下架：14天无销售")
            if ok:
                print(f"[反馈] ⛔ 已下架: {slug} (长期无销售)")
                results["kill"].append(slug)
            else:
                results["errors"].append(f"下架失败: {slug}")

        # ---------- tweak / expand: 需要 AI 决策，单独起一个子 Agent ----------
        # 由于涉及 AI 成本和可能的新产品生成，
        # 这里打印建议并存入知识库，由下一轮主循环优先处理
        if review.get("tweak") or review.get("expand"):
            action_items = []
            for slug in (review.get("tweak", []) + review.get("expand", [])):
                action_type = "tweak" if slug in review.get("tweak", []) else "expand"
                action_items.append(f"[{action_type.upper()}] {slug}")
            action_summary = "\n".join(action_items)
            memory.upsert_knowledge(
                key="pending_feedback_actions",
                content=f"待执行的反馈动作（下一轮优先处理）:\n{action_summary}",
                tags="feedback,pending,ops",
            )
            if review.get("expand"):
                print(f"[反馈] 🚀 建议扩展（将优先处理）: {review['expand']}")
            if review.get("tweak"):
                print(f"[反馈] 🔧 建议优化（将优先处理）: {review['tweak']}")

        return results


def run(seed_hint: str = "") -> Dict:
    """模块级便捷函数"""
    return AutoSaaSAgent().run_one_cycle(seed_hint)
