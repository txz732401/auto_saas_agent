"""SaaS 生成器: 根据 AI 选定的方向，输出一个单文件 HTML 工具站。

策略:
- 产出物是一个独立的 *.html 或简单的 Flask app，用户在本地浏览器即可用
- 内容完全由 AI 根据 "需求方向 + GitHub 开源库清单" 生成
- 输出目录: output/<project_slug>/
"""
from __future__ import annotations
import json
import re
import time
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional

import config
from models.router import chat, parse_json
from tools.search_tools import github, scraper, files
from memory import memory


@dataclass
class ProductBrief:
    name: str
    slug: str
    tagline: str
    description: str
    target_users: List[str]
    core_features: List[str]
    value_proposition: str
    monetization_hint: str
    tech_stack: str
    competitor_keywords: List[str]


def design_product(idea: Dict, github_repos: List[Dict]) -> ProductBrief:
    """把一个想法 + 仓库清单 → ProductBrief。
    优先用 AI 决策，无 API 时退化为规则生成。"""
    keyword = (idea or {}).get("keyword", "tool") if isinstance(idea, dict) else str(idea)
    summary_text = (idea or {}).get("summary", "") if isinstance(idea, dict) else str(idea)

    # --- AI 路径 ---
    repos_text = "\n".join(
        [f"- {r.get('full_name','')} ({r.get('stars',0)}★) {r.get('description','')} {r.get('url','')}"
         for r in (github_repos or [])[:8]]
    )
    prompt = f"""你是一个产品经理 + 全栈工程师。你的目标是设计一个"轻量 SaaS 工具站"，能在 1 天内搭出来。

候选想法: {summary_text}
关键词: {keyword}

可整合/参考的 GitHub 开源库:
{repos_text or '(暂无)'}

请输出严格的 JSON (不要加任何解释)，字段如下:
{{
  "name": "产品名 (英文, 简短, 有品牌感)",
  "slug": "url 友好 slug, 小写, 用 - 连接",
  "tagline": "一句话口号 (中文)",
  "description": "产品介绍 2-3 句 (中文)",
  "target_users": ["谁会用这个", "谁会用这个2"],
  "core_features": ["功能1", "功能2", "功能3"],
  "value_proposition": "用户为什么用它而不是替代品",
  "monetization_hint": "未来怎么收费/变现 (选填)",
  "tech_stack": "纯静态/前端优先/需要后端 选一个",
  "competitor_keywords": ["替代竞品关键词1","替代竞品关键词2"]
}}
只输出 JSON，不要 ```json 标记也不要多余文字。"""

    resp = chat(prompt, task_type="plan", json_mode=True, temperature=0.8, max_tokens=1500)
    data = parse_json(resp.text) if resp else None
    if data and data.get("name"):
        try:
            return ProductBrief(
                name=data.get("name"),
                slug=data.get("slug") or _slugify(data.get("name")),
                tagline=data.get("tagline", "A tiny but useful tool."),
                description=data.get("description", ""),
                target_users=list(data.get("target_users", []) or []),
                core_features=list(data.get("core_features", []) or []),
                value_proposition=data.get("value_proposition", ""),
                monetization_hint=data.get("monetization_hint", ""),
                tech_stack=data.get("tech_stack", "纯静态"),
                competitor_keywords=list(data.get("competitor_keywords", []) or []),
            )
        except Exception:
            pass

    # --- Fallback 规则生成 ---
    pretty = _pretty_name(keyword)
    name = f"{pretty}Forge" if keyword.lower() not in {brief.name.lower() for brief in []} else f"{pretty}Lab"
    return ProductBrief(
        name=name,
        slug=_slugify(name),
        tagline=f"一个关于 {keyword} 的轻量工具",
        description=f"针对 {keyword} 的在线工具站，参考 GitHub 上的优秀开源项目重新设计的纯静态版本。开箱即用，无需安装。",
        target_users=["独立开发者", "日常需要快速处理这类任务的人", "想学习这类项目实现方式的人"],
        core_features=[
            f"在线 {keyword} 处理 (浏览器内运行, 不上传数据)",
            "实时预览 + 一键复制结果",
            "整合精选开源项目的最佳实践",
        ],
        value_proposition="不用装环境，打开网页就能用；参考成熟开源项目的处理逻辑；无登录也能用。",
        monetization_hint="未来可考虑：Pro 版批量处理 / 企业部署 / 定制功能收费",
        tech_stack="纯静态",
        competitor_keywords=[keyword, "online tool", "developer tool"],
    )


def _slugify(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-") or "tool"


def _pretty_name(keyword: str) -> str:
    words = re.split(r"[\s\-_]+", (keyword or "").strip())
    if not words or not words[0]:
        return "Dev"
    return "".join(w.capitalize() for w in words[:2])


def _generate_frontend_html(brief: ProductBrief, github_repos: List[Dict]) -> str:
    """优先让 AI 写单文件 HTML；无 API 时用内置模板生成。"""
    features_md = "\n".join([f"- {f}" for f in brief.core_features])
    users_md = "\n".join([f"- {u}" for u in brief.target_users])
    repos_md = "\n".join(
        [f"- [{r.get('full_name','')}]({r.get('url','')}) - {r.get('description','')[:100]}"
         for r in (github_repos or [])[:5]]
    )

    prompt = f"""你是一个前端工程师。请为下面这个 SaaS 工具写一份"单文件 HTML 原型"。

产品名: {brief.name}
口号: {brief.tagline}
介绍: {brief.description}
目标用户:
{users_md}
核心功能:
{features_md}
价值主张: {brief.value_proposition}
参考开源库:
{repos_md or '(暂无)'}

要求:
1) 只返回一个合法的 HTML 文档，从 <!DOCTYPE html> 开始到 </html> 结束。不要任何额外文字，不要 ```html 标记。
2) 使用 Tailwind CSS (通过 CDN: https://cdn.tailwindcss.com) 做美观样式。
3) 页面结构: Hero → 功能卡片 → 交互演示区 (至少 1 个输入+按钮+结果区) → 参考开源库鸣谢区 → Footer。
4) 用原生 JavaScript 实现核心功能: 文本处理 / 格式转换 / 简单算法演示，能立刻看到效果。
5) 现代配色，任选深色或浅色。
6) 技术栈是"纯静态"，所有逻辑必须在浏览器内跑。
7) 文件自包含，只通过 CDN 引入 Tailwind。
8) Hero 显示产品名 + 口号 + CTA 按钮；Footer 显示 "© {brief.name} · 由 Auto SaaS Agent 自动生成"。

直接输出完整的 HTML。"""

    ai_html = ""
    resp = chat(prompt, task_type="code", temperature=0.6, max_tokens=4000)
    if resp and resp.text:
        html_text = resp.text.strip()
        if html_text.startswith("```"):
            html_text = html_text.strip("`")
            if html_text.lower().startswith("html"):
                html_text = html_text[4:]
            html_text = html_text.strip()
        idx = html_text.lower().find("<!doctype html")
        if idx > 0:
            html_text = html_text[idx:]
        end = html_text.lower().rfind("</html>")
        if end != -1:
            html_text = html_text[: end + len("</html>")]
        if "<!doctype" in html_text.lower():
            ai_html = html_text

    if ai_html:
        return ai_html

    # -------- Fallback: 内置模板 --------
    return _fallback_html_template(brief, github_repos or [])


def _fallback_html_template(brief: ProductBrief, repos: List[Dict]) -> str:
    """当无 AI API 可用时，输出一个能实际交互的通用工具站模板。"""
    feature_items = "\n".join(
        f"""<div class="bg-slate-800/60 border border-slate-700 rounded-lg p-5">
  <div class="text-emerald-400 text-sm font-mono mb-2">FEATURE {i+1}</div>
  <div class="font-semibold text-slate-100">{f}</div>
</div>"""
        for i, f in enumerate(brief.core_features)
    )

    user_items = "\n".join(f"<li class=\"text-slate-300\">· {u}</li>" for u in brief.target_users)

    repo_items = "\n".join(
        f"""<a href=\"{r.get('url','#')}\" target=\"_blank\" class=\"block bg-slate-800/60 border border-slate-700 rounded-lg p-4 hover:border-emerald-500/60 transition\">
  <div class="font-semibold text-slate-100">{r.get('full_name','')}</div>
  <div class="text-xs text-emerald-400 mt-1">★ {r.get('stars', '?')}</div>
  <div class="text-sm text-slate-400 mt-2">{r.get('description','')[:120]}</div>
</a>"""
        for r in repos[:6]
    ) if repos else '<div class="text-slate-400">未检测到参考仓库。</div>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{brief.name} · {brief.tagline}</title>
<script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-slate-900 text-slate-100 min-h-screen">
<div class="max-w-6xl mx-auto px-6 py-12">

  <header class="text-center py-16">
    <div class="inline-block text-xs tracking-widest text-emerald-400 font-mono mb-4">AUTO-SAAS-AGENT BUILD</div>
    <h1 class="text-5xl font-bold">{brief.name}</h1>
    <p class="text-xl text-slate-300 mt-4">{brief.tagline}</p>
    <p class="max-w-2xl mx-auto text-slate-400 mt-6">{brief.description}</p>
    <button onclick="document.getElementById('playground').scrollIntoView({{behavior:'smooth'}})"
      class="mt-8 bg-emerald-500 hover:bg-emerald-400 text-slate-900 font-semibold px-8 py-3 rounded-lg">
      立即试用 →
    </button>
  </header>

  <section class="py-12">
    <h2 class="text-2xl font-bold mb-6">🎯 为谁而做</h2>
    <ul class="space-y-2">{user_items}</ul>
  </section>

  <section class="py-12">
    <h2 class="text-2xl font-bold mb-6">⚡ 核心功能</h2>
    <div class="grid md:grid-cols-3 gap-4">{feature_items}</div>
  </section>

  <section id="playground" class="py-12">
    <h2 class="text-2xl font-bold mb-6">🛠 Playground · 在线试用</h2>
    <div class="bg-slate-800/60 border border-slate-700 rounded-lg p-6">
      <label class="block text-sm text-slate-400 mb-2">输入文本 (支持 JSON / CSV / 普通文本):</label>
      <textarea id="input" rows="8"
        class="w-full bg-slate-900 border border-slate-700 rounded p-3 font-mono text-sm text-slate-100 outline-none focus:border-emerald-500"
        placeholder='{{"hello": "world"}}'></textarea>
      <div class="flex gap-2 mt-4 flex-wrap">
        <button onclick="doAction('pretty')" class="bg-emerald-500 hover:bg-emerald-400 text-slate-900 font-semibold px-4 py-2 rounded">格式化</button>
        <button onclick="doAction('minify')" class="bg-sky-500 hover:bg-sky-400 text-slate-900 font-semibold px-4 py-2 rounded">压缩</button>
        <button onclick="doAction('count')" class="bg-violet-500 hover:bg-violet-400 text-white font-semibold px-4 py-2 rounded">统计字符</button>
        <button onclick="doAction('upper')" class="bg-slate-700 hover:bg-slate-600 text-white font-semibold px-4 py-2 rounded">大写</button>
        <button onclick="doAction('lower')" class="bg-slate-700 hover:bg-slate-600 text-white font-semibold px-4 py-2 rounded">小写</button>
        <button onclick="doAction('reverse')" class="bg-slate-700 hover:bg-slate-600 text-white font-semibold px-4 py-2 rounded">反转</button>
        <button onclick="copyResult()" class="ml-auto bg-slate-600 hover:bg-slate-500 text-white font-semibold px-4 py-2 rounded">复制结果</button>
      </div>
      <label class="block text-sm text-slate-400 mt-6 mb-2">输出:</label>
      <textarea id="output" rows="8" readonly
        class="w-full bg-slate-900 border border-slate-700 rounded p-3 font-mono text-sm text-emerald-300"></textarea>
      <div id="status" class="text-xs text-slate-500 mt-2">就绪。</div>
    </div>
  </section>

  <section class="py-12">
    <h2 class="text-2xl font-bold mb-6">💡 参考的开源项目</h2>
    <div class="grid md:grid-cols-2 gap-4">{repo_items}</div>
  </section>

  <section class="py-12">
    <h2 class="text-2xl font-bold mb-2">📖 价值主张</h2>
    <p class="text-slate-300">{brief.value_proposition}</p>
    {f'<p class="text-slate-400 mt-4 text-sm">💰 {brief.monetization_hint}</p>' if brief.monetization_hint else ''}
  </section>

  <footer class="text-center text-xs text-slate-500 py-8 border-t border-slate-800 mt-12">
    © {brief.name} · 由 Auto SaaS Agent 自动生成
  </footer>
</div>
<script>
function $(id){{return document.getElementById(id);}}
function doAction(kind){{
  const raw = $("input").value;
  let out = "";
  try {{
    if (kind === "pretty") {{
      if (raw.trim().startsWith("{{") || raw.trim().startsWith("[")) {{
        out = JSON.stringify(JSON.parse(raw), null, 2);
      }} else {{ out = raw; }}
    }} else if (kind === "minify") {{
      if (raw.trim().startsWith("{{") || raw.trim().startsWith("[")) {{
        out = JSON.stringify(JSON.parse(raw));
      }} else {{ out = raw.replace(/\\s+/g," ").trim(); }}
    }} else if (kind === "count") {{
      out = "字符: " + raw.length + " | 行数: " + raw.split("\\n").length + " | 单词: " + (raw.trim().split(/\\s+/).filter(Boolean).length);
    }} else if (kind === "upper") {{ out = raw.toUpperCase(); }}
    else if (kind === "lower") {{ out = raw.toLowerCase(); }}
    else if (kind === "reverse") {{ out = raw.split("").reverse().join(""); }}
    $("status").textContent = "已处理 · 动作: " + kind;
  }} catch (e) {{
    out = "[错误] " + e.message;
    $("status").textContent = "处理失败";
  }}
  $("output").value = out;
}}
function copyResult(){{
  const t = $("output").value;
  if (!t) return;
  navigator.clipboard.writeText(t).then(()=>{{ $("status").textContent="已复制到剪贴板 ✓"; }});
}}
</script>
</body></html>"""


def _generate_readme(brief: ProductBrief, github_repos: List[Dict]) -> str:
    lines = [f"# {brief.name}", "", f"> {brief.tagline}", "", brief.description, ""]
    lines += ["## 目标用户", ""]
    lines += [f"- {u}" for u in brief.target_users] + [""]
    lines += ["## 核心功能", ""]
    lines += [f"- {f}" for f in brief.core_features] + [""]
    lines += [f"## 价值主张\n\n{brief.value_proposition}", ""]
    if brief.monetization_hint:
        lines += [f"## 变现方向\n\n{brief.monetization_hint}", ""]
    lines += ["## 参考的开源库", ""]
    for r in github_repos[:8]:
        lines += [f"- [{r.get('full_name','')}]({r.get('url','')}) - ★{r.get('stars',0)} - {r.get('description','')[:120]}"]
    lines += ["", "## 本地运行", "", "直接用浏览器打开 `index.html` 即可。", ""]
    lines += ["## 部署到线上", "", "- GitHub Pages: 推到仓库，开启 Pages", "- Vercel/Netlify: 拖拽静态文件夹即可", ""]
    return "\n".join(lines)


def _generate_meta_json(brief: ProductBrief, github_repos: List[Dict]) -> Dict:
    return {
        "name": brief.name,
        "slug": brief.slug,
        "tagline": brief.tagline,
        "description": brief.description,
        "target_users": brief.target_users,
        "core_features": brief.core_features,
        "value_proposition": brief.value_proposition,
        "monetization_hint": brief.monetization_hint,
        "tech_stack": brief.tech_stack,
        "competitor_keywords": brief.competitor_keywords,
        "generated_at": int(time.time()),
        "github_repos": [
            {"full_name": r.get("full_name"), "stars": r.get("stars"), "url": r.get("url"), "description": r.get("description")}
            for r in github_repos[:8]
        ],
    }


def build_product(brief: ProductBrief, github_repos: List[Dict], gumroad_auto: bool = True, gitee_deploy: bool = True) -> Optional[Dict]:
    """实际生成文件到 output/<slug>/，返回产出摘要。
    同时会把产品登记进 products 表，并在 HTML 里注入 ping JS。
    如果 gumroad_auto=True，会尝试自动上架到 Gumroad。
    """
    from memory import memory  # 延迟引入避免循环依赖
    project_dir = config.OUTPUT_DIR / brief.slug
    project_dir.mkdir(parents=True, exist_ok=True)

    print(f"[build_product] 开始构建 {brief.name} -> {project_dir}")

    # Gumroad 上架（可选）
    gumroad_result = None
    buy_url = ""
    if gumroad_auto:
        try:
            from tools.gumroad import quick_create_product
            gumroad_result = quick_create_product(
                name=brief.name,
                description=f"{brief.tagline}\n\n{brief.description}",
                price_usd=0,  # 默认免费，用户可自定义价格
                tags=brief.competitor_keywords[:5] if brief.competitor_keywords else None,
            )
            if gumroad_result.get("success"):
                buy_url = gumroad_result.get("buy_url", "")
                print(f"[build_product] Gumroad 上架成功: {buy_url} (mock={gumroad_result.get('mock', False)})")
            else:
                print(f"[build_product] Gumroad 上架失败，继续生成静态页")
        except Exception as e:
            print(f"[build_product] Gumroad 调用失败: {e}")

    # 1) index.html
    html_content = _generate_frontend_html(brief, github_repos)
    if not html_content or "<!doctype" not in html_content.lower():
        html_content = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>{brief.name}</title>
<script src="https://cdn.tailwindcss.com"></script></head>
<body class="bg-slate-50 text-slate-800 p-8"><h1 class="text-4xl font-bold">{brief.name}</h1>
<p class="mt-2 text-lg">{brief.tagline}</p><p class="mt-4">{brief.description}</p>
<footer class="mt-12 text-sm text-slate-500">© {brief.name} · 由 Auto SaaS Agent 自动生成</footer></body></html>"""
        print("[build_product] AI HTML 生成失败，使用兜底模板")

    # 注入购买按钮（如果有 Gumroad 链接）
    if buy_url:
        html_content = _inject_buy_button(html_content, buy_url, brief.name)

    # 注入 ping JS (在 </body> 前)
    html_content = _inject_tracking_js(html_content, brief.slug)

    html_path = files.write(str(project_dir / "index.html"), html_content)

    # 2) README
    readme_path = files.write(str(project_dir / "README.md"), _generate_readme(brief, github_repos))

    # 3) meta.json
    meta = _generate_meta_json(brief, github_repos)
    if gumroad_result:
        meta["gumroad"] = gumroad_result
    meta_path = files.write(str(project_dir / "meta.json"), json.dumps(meta, ensure_ascii=False, indent=2))

    # 自动部署到 GitHub Pages / Gitee Pages（配置了哪个就推哪个）
    gitee_url = ""
    github_url = ""
    deploy_target = getattr(config, "DEPLOY_TARGET", "github")

    if deploy_target in ["gitee", "both"]:
        try:
            from tools.gitee_deploy import deploy
            gitee_url = deploy(brief.slug, project_dir)
        except Exception as e:
            print(f"[build_product] Gitee 部署失败: {e}")

    if deploy_target in ["github", "both"]:
        try:
            from tools.github_deploy import deploy
            github_url = deploy(brief.slug, project_dir)
        except Exception as e:
            print(f"[build_product] GitHub 部署失败: {e}")

    # 4) PROMOTE.md - 自动生成引流文案
    promote_content = _generate_promote_content(brief, github_url or gitee_url)
    promote_path = files.write(str(project_dir / "PROMOTE.md"), promote_content)
    print(f"[build_product] 已生成引流文案: PROMOTE.md")

    # 登记到 products 表
    gumroad_id = gumroad_result.get("product_id", "") if gumroad_result else ""
    memory.register_product(
        slug=brief.slug,
        name=brief.name,
        tagline=brief.tagline,
        description=brief.description,
        price_cents=0,
        status="active",
        notes=f"产物目录: {project_dir}" + (f", Gumroad: {gumroad_id}" if gumroad_id else ""),
    )
    print(f"[build_product] 已登记产品: {brief.slug}")

    return {
        "project_dir": str(project_dir),
        "index_html": html_path,
        "readme": readme_path,
        "meta_json": meta_path,
        "files": [str(p.name) for p in project_dir.iterdir()],
        "gumroad": gumroad_result,
        "buy_url": buy_url,
        "gitee_url": gitee_url,
        "github_url": github_url,
    }


def _inject_buy_button(html_content: str, buy_url: str, product_name: str) -> str:
    """在 HTML 里注入一个醒目的购买按钮。"""
    button_html = f"""
<!-- Gumroad 购买按钮 -->
<div style="text-align:center;margin:2rem 0;">
  <a href="{buy_url}" target="_blank" rel="noopener"
     class="inline-flex items-center gap-2 px-8 py-4 text-lg font-bold text-white bg-gradient-to-r from-emerald-500 to-teal-500 rounded-xl shadow-lg hover:shadow-xl hover:scale-105 transition-all duration-200"
     style="display:inline-flex;align-items:center;gap:0.5rem;padding:1rem 2rem;font-size:1.125rem;font-weight:700;color:white;background:linear-gradient(to right,#10b981,#14b8a6);border-radius:0.75rem;box-shadow:0 10px 15px -3px rgba(0,0,0,0.1);text-decoration:none;">
    <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:1.5rem;height:1.5rem;">
      <circle cx="9" cy="21" r="1"></circle><circle cx="20" cy="21" r="1"></circle>
      <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"></path>
    </svg>
    获取 {product_name}
  </a>
  <p style="margin-top:0.5rem;font-size:0.875rem;color:#64748b;">免费 / 随心付 · 无需注册</p>
</div>
"""
    # 尝试插到 </header> 或 <main> 或 <body> 之后
    for marker in ["</header>", "</nav>", "<main>", "<body"]:
        idx = html_content.lower().find(marker.lower())
        if idx != -1:
            insert_pos = idx + len(marker)
            return html_content[:insert_pos] + button_html + html_content[insert_pos:]
    # 没找到就插到 </body> 前
    idx = html_content.lower().rfind("</body>")
    if idx != -1:
        return html_content[:idx] + button_html + html_content[idx:]
    return html_content + button_html


def _generate_promote_content(brief: ProductBrief, product_url: str) -> str:
    """自动生成多平台引流文案。"""
    content = f"""# 📢 {brief.name} - 引流文案

在线地址: {product_url}

---

## 🎯 V2EX 帖子

### 标题
做了一个{brief.tagline}的工具

### 正文
最近看到很多开发者在处理{brief.target_users[0] if brief.target_users else '相关需求'}时遇到痛点，就用 AI Agent 自动生成了这个工具。

功能：
{chr(10).join([f"- {f}" for f in brief.core_features[:3]])}

在线使用：{product_url}

技术栈：纯前端 HTML/JS，由 Agent 自动设计、编码、部署完成。

欢迎试用，有问题随时反馈！

---

## ✍️ 掘金文章

### 标题
用 AI Agent 自动生成了一个{brief.tagline}的工具

### 正文
大家好，最近我做了一个小工具，想分享给大家。

### 背景
在日常开发中，经常需要{brief.target_users[0] if brief.target_users else '处理相关任务'}，每次都要找各种工具，很麻烦。所以我决定用 AI Agent 自动生成一个。

### 功能特点
{chr(10).join([f"- **{f}**" for f in brief.core_features[:3]])}

### 技术实现
- 纯前端实现，无需后端
- 由 Auto SaaS Agent 自动完成设计、编码、部署
- 支持多种格式处理

### 使用方式
直接访问: {product_url}

欢迎大家试用并反馈意见！

---

## 📸 小红书文案

### 标题
🔥程序员必备！{brief.tagline}

### 正文
姐妹们！发现一个超好用的{brief.name}工具！

🌟 功能亮点：
{chr(10).join([f"- {f}" for f in brief.core_features[:3]])}

💻 使用方法：
直接打开浏览器访问：{product_url}

✨ 完全免费，无需注册，即用即走！

#程序员 #工具推荐 #效率工具 #前端开发

---

## 📖 产品信息

- 名称: {brief.name}
- 标语: {brief.tagline}
- 描述: {brief.description[:100]}...
- 目标用户: {', '.join(brief.target_users)}
"""
    return content


def _inject_tracking_js(html_content: str, slug: str) -> str:
    """把一个小 JS 注入到 </body> 之前，上报 pageview 和购买按钮点击。
    JS 行为: 如果 fetch 失败 (面板没起) 也完全不影响页面展示。
    """
    panel_url = getattr(config, "AGENT_PANEL_URL", "http://localhost:8766").rstrip("/")
    js = f"""
<!-- Auto SaaS Agent tracking -->
<script>(function(){{
  var HOST = "{panel_url}";
  var SLUG = "{slug}";
  function ping(kind, extra){{
    try {{
      var body = Object.assign({{ slug: SLUG, kind: kind }}, extra || {{}});
      if (typeof navigator !== 'undefined' && navigator.sendBeacon) {{
        var blob = new Blob([JSON.stringify(body)], {{ type: 'application/json' }});
        navigator.sendBeacon(HOST + '/api/ping', blob);
      }} else {{
        fetch(HOST + '/api/ping', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify(body),
          mode: 'no-cors',
          keepalive: true,
        }}).catch(function(){{}});
      }}
    }} catch (e) {{}}
  }}
  ping('pageview', {{ ref: document.referrer || '' }});
  function attachClick(selector){{
    try {{
      document.querySelectorAll(selector).forEach(function(el){{
        el.addEventListener('click', function(){{ ping('click_buy'); }});
      }});
    }} catch(e) {{}}
  }}
  // 页面加载完成后再绑定购买按钮
  if (document.readyState === 'loading') {{
    document.addEventListener('DOMContentLoaded', function(){{
      attachClick('a[href*="gumroad"], a[href*="buy"], a.buy, button.buy, a[class*="buy"], button[class*="buy"]');
    }});
  }} else {{
    attachClick('a[href*="gumroad"], a[href*="buy"], a.buy, button.buy, a[class*="buy"], button[class*="buy"]');
  }}
}})();
</script>
"""
    # 插到 </body> 之前
    idx = html_content.lower().rfind("</body>")
    if idx != -1:
        return html_content[:idx] + js + html_content[idx:]
    # 没有 body 标签就直接拼在末尾
    return html_content + js
