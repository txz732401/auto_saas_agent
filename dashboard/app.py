"""简单 Flask dashboard 查看 Agent 做了什么 + 一键触发新循环"""
from __future__ import annotations
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flask import Flask, render_template_string, request, redirect, url_for, jsonify
from memory import memory
from models.router import router

app = Flask(__name__, static_folder=str(Path(__file__).resolve().parent.parent / "output"))


PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>Auto SaaS Agent · Dashboard</title>
<script src="https://cdn.tailwindcss.com"></script>
<style>.mono{font-family: ui-monospace, SFMono-Regular, Menlo, monospace;} .pill{display:inline-block;padding:2px 8px;border-radius:9999px;font-size:11px;font-weight:600;}</style>
</head><body class="bg-slate-900 text-slate-100 min-h-screen">
<div class="max-w-6xl mx-auto p-6">
  <header class="flex items-center justify-between mb-8">
    <div>
      <h1 class="text-3xl font-bold">🤖 Auto SaaS Agent</h1>
      <p class="text-slate-400 mt-1">自动扫描市场 → 设计产品 → 整合开源库 → 生成工具站 → 复盘迭代</p>
    </div>
    <div class="text-right text-sm">
      <div>可用模型提供者: <span class="text-emerald-400 mono">{{ providers|join(', ') }}</span></div>
      <div>累计 API 成本: <span class="text-amber-400 mono">${{ "%.6f"|format(total_cost) }}</span></div>
    </div>
  </header>

  <section class="bg-slate-800 rounded-lg p-6 mb-8">
    <h2 class="text-xl font-semibold mb-4">🚀 启动新一轮</h2>
    <form method="post" action="/run" class="flex gap-3">
      <input name="seed" type="text" placeholder="想做的方向提示词 (可空，让 AI 自己选)"
             class="flex-1 bg-slate-700 rounded px-4 py-2 text-slate-100 placeholder-slate-400 outline-none focus:ring-2 focus:ring-emerald-500">
      <button class="bg-emerald-600 hover:bg-emerald-500 px-6 py-2 rounded font-semibold">跑一轮</button>
    </form>
    <p class="text-xs text-slate-400 mt-2">例子: json formatter, markdown to slide, 图片压缩, 密码生成器, API mock...</p>
  </section>

  <section class="bg-slate-800 rounded-lg p-6 mb-8">
    <h2 class="text-xl font-semibold mb-4">📊 产品健康度 · 共 {{ products|length }} 个</h2>
    {% if products %}
    <div class="overflow-x-auto">
      <table class="w-full text-sm">
        <thead>
          <tr class="text-left text-slate-400 border-b border-slate-700">
            <th class="py-2">产品</th>
            <th>状态</th>
            <th>PV</th>
            <th>点击购买</th>
            <th>销售</th>
            <th>收入 $</th>
            <th>点击/访问</th>
            <th>转化</th>
            <th>评分</th>
            <th>Age</th>
            <th>建议</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
        {% for p in products %}
          <tr class="border-b border-slate-700/50">
            <td class="py-3">
              <div class="font-semibold">{{ p.name }}</div>
              <div class="text-xs text-slate-400 mono">{{ p.slug }}</div>
            </td>
            <td><span class="pill" style="background:{% if p.status=='active' %}#10b981{% elif p.status=='paused' %}#f59e0b{% else %}#ef4444{% endif %};color:#0f172a">{{ p.status }}</span></td>
            <td class="mono">{{ p.num_pageviews or 0 }}</td>
            <td class="mono">{{ p.num_buy_clicks or 0 }}</td>
            <td class="mono">{{ p.num_sales or 0 }}</td>
            <td class="mono">${{ "%.2f"|format(p.revenue_usd) }}</td>
            <td class="mono">{{ p.click_rate_pct }}%</td>
            <td class="mono">{{ p.conversion_pct }}%</td>
            <td class="mono">{{ p.review_score or 0 }}</td>
            <td class="mono">{{ p.age_days }}d</td>
            <td class="mono text-emerald-400">{{ p.suggestion }}</td>
            <td class="text-right">
              {% if p.has_index %}
                <a href="{{ p.index_url }}" target="_blank" class="text-sky-400 hover:text-sky-300 text-xs">预览</a>
              {% endif %}
              <a href="/feedback/{{ p.slug }}" class="text-emerald-400 hover:text-emerald-300 text-xs ml-2">反馈页</a>
            </td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
    </div>
    {% else %}
      <p class="text-slate-400 text-sm">还没有登记产品。跑一轮后会自动登记。</p>
    {% endif %}
  </section>

  <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
    <section class="bg-slate-800 rounded-lg p-6">
      <h2 class="text-xl font-semibold mb-4">📒 最近循环 ({{ cycles|length }})</h2>
      <div class="space-y-3 max-h-[480px] overflow-y-auto">
        {% for c in cycles %}
          <div class="border border-slate-700 rounded p-3">
            <div class="flex justify-between text-sm">
              <span class="text-emerald-400 mono">#{{ c.cycle_no }} · {{ c.stage }}</span>
              <span class="text-slate-400">${{ "%.5f"|format(c.cost or 0) }}</span>
            </div>
            <div class="text-sm mt-2">{{ c.decision }}</div>
            {% if c.output_path %}
              <div class="text-xs text-slate-400 mt-1 mono">📁 {{ c.output_path }}</div>
            {% endif %}
          </div>
        {% else %}
          <p class="text-slate-400">还没有循环记录，点上面按钮跑第一次。</p>
        {% endfor %}
      </div>
    </section>

    <section class="bg-slate-800 rounded-lg p-6">
      <h2 class="text-xl font-semibold mb-4">⚡ 最近事件 ({{ actions|length }})</h2>
      <div class="space-y-2 max-h-[480px] overflow-y-auto text-sm">
        {% for a in actions %}
          <div class="flex justify-between items-center border-b border-slate-700 pb-2">
            <div>
              <span class="text-sky-400 mono">{{ a.kind }}</span>
              {% if a.product_slug %}<span class="text-slate-400"> · {{ a.product_slug }}</span>{% endif %}
              {% if a.provider %}<span class="text-slate-400"> · {{ a.provider }}</span>{% endif %}
              <div class="text-slate-300 mt-1 text-xs">{{ a.summary or '' }}</div>
            </div>
            <div class="text-right text-xs">
              <div class="text-slate-400">+{{ a.output_len or 0 }} tok</div>
              {% if a.cost %}<div class="text-amber-400 mono">${{ "%.5f"|format(a.cost) }}</div>{% endif %}
            </div>
          </div>
        {% else %}
          <p class="text-slate-400">暂无事件。</p>
        {% endfor %}
      </div>
    </section>
  </div>

  <footer class="text-center text-xs text-slate-500 mt-10 pb-4">
    数据目录: {{ data_dir }}
  </footer>
</div></body></html>
"""


def _list_products_with_health():
    """合并 数据库 products 表 + output 目录产物 + 健康度报告。"""
    products = memory.product_health_report()
    # 从磁盘补充路径和文件信息
    if config.OUTPUT_DIR.exists():
        by_slug = {p["slug"]: p for p in products}
        for pdir in sorted(config.OUTPUT_DIR.iterdir()):
            if not pdir.is_dir():
                continue
            slug = pdir.name
            info = by_slug.get(slug, {
                "slug": slug, "name": slug, "tagline": "", "status": "active",
                "num_pageviews": 0, "num_buy_clicks": 0, "num_sales": 0,
                "revenue_cents": 0, "review_score": 0, "age_days": 0,
                "click_rate_pct": 0, "conversion_pct": 0, "revenue_usd": 0,
                "suggestion": "observe",
            })
            info.setdefault("slug", slug)
            info.setdefault("name", slug)
            info["path"] = str(pdir)
            info["has_index"] = (pdir / "index.html").exists()
            info["index_url"] = f"/output/{slug}/index.html"
            # 读 meta.json 补标题和口号
            meta_path = pdir / "meta.json"
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    if info.get("name") == slug:
                        info["name"] = meta.get("name", slug)
                    info["tagline"] = meta.get("tagline", info.get("tagline", ""))
                except Exception:
                    pass
            if slug not in by_slug:
                products.append(info)
            else:
                by_slug[slug].update(info)
    return products


import config


# 简单的 1h / 10 per IP 节流 (用内置 dict，进程内)
_throttle = {}  # key "ip|slug|kind" -> list of timestamps

def _should_throttle(ip: str, key: str, window: int = 3600, limit: int = 10) -> bool:
    import time
    now = time.time()
    bucket = f"{ip}|{key}"
    ts = _throttle.setdefault(bucket, [])
    ts[:] = [t for t in ts if now - t < window]
    if len(ts) >= limit:
        return True
    ts.append(now)
    return False


@app.route("/")
def index():
    # 合并 events 和 actions 为统一列表显示
    events = memory.recent_events(limit=30)
    display_events = []
    for e in events:
        meta = {}
        try:
            meta = json.loads(e.get("meta") or "{}")
        except Exception:
            pass
        display_events.append({
            "kind": e.get("kind", ""),
            "product_slug": e.get("product_slug", ""),
            "summary": meta.get("ref") if isinstance(meta, dict) and meta.get("ref") else (meta.get("text") if isinstance(meta, dict) else ""),
            "output_len": e.get("value", 0),
            "cost": None,
        })
    return render_template_string(
        PAGE_TEMPLATE,
        providers=router.available_providers or ["(未配置)"],
        total_cost=memory.total_cost(),
        cycles=memory.recent_cycles(30),
        actions=display_events,
        products=_list_products_with_health(),
        data_dir=str(config.DATA_DIR),
    )


@app.route("/run", methods=["POST"])
def run():
    seed = (request.form.get("seed") or "").strip()
    from agents.saas_agent import run as run_cycle
    result = run_cycle(seed)
    if request.headers.get("Accept") == "application/json":
        return jsonify(result)
    print(f"[dashboard] 本轮结果: {result}")
    return redirect(url_for("index"))


@app.route("/api/run", methods=["POST"])
def api_run():
    data = request.get_json(force=True, silent=True) or {}
    seed = (data.get("seed") or "").strip()
    from agents.saas_agent import run as run_cycle
    return jsonify(run_cycle(seed))


@app.route("/api/ping", methods=["POST"])
def api_ping():
    """生成的产品页会 POST 到这里上报 pageview / click_buy。
    非常宽松: 只要 slug 在 products 表里就记录。
    带简单 IP 节流避免刷。
    """
    data = request.get_json(force=True, silent=True) or {}
    slug = (data.get("slug") or "").strip()
    kind = (data.get("kind") or "").strip()
    if kind not in {"pageview", "click_buy"}:
        return jsonify({"ok": False, "reason": "bad kind"}), 400
    if not slug:
        return jsonify({"ok": False, "reason": "no slug"}), 400
    # 确认这个 slug 存在 (既可以是数据库登记的，也可以是磁盘上的)
    p = memory.get_product(slug)
    if not p:
        # 也允许 output 目录里已存在但数据库没登记的 slug
        project_dir = config.OUTPUT_DIR / slug
        if not (project_dir.exists() and project_dir.is_dir()):
            return jsonify({"ok": False, "reason": "unknown slug"}), 404
    ip = request.remote_addr or "unknown"
    if _should_throttle(ip, f"{slug}|{kind}", window=3600, limit=20):
        return jsonify({"ok": False, "reason": "throttled"}), 429
    meta = {"ref": data.get("ref", ""), "ua": request.user_agent.string[:200] if request.user_agent else ""}
    memory.record_event(slug, kind, value=0, meta=meta, source="onsite")
    return jsonify({"ok": True})


FEEDBACK_PAGE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<title>反馈 · {{ product.name }}</title>
<script src="https://cdn.tailwindcss.com"></script>
</head><body class="bg-slate-900 text-slate-100 min-h-screen">
<div class="max-w-xl mx-auto p-6">
  <h1 class="text-2xl font-bold mb-2">🙏 {{ product.name }} · 你的反馈</h1>
  <p class="text-slate-400 mb-6">{{ product.tagline }}</p>
  {% if success %}
    <div class="bg-emerald-700/40 border border-emerald-500 rounded p-4 text-sm">
      已收到，谢谢！你的反馈会帮助 Agent 迭代这个产品。
    </div>
  {% else %}
    <form method="post" action="/api/feedback" class="space-y-4">
      <input type="hidden" name="slug" value="{{ product.slug }}">
      <div>
        <label class="block text-sm mb-1">你给这个产品打几分？(1 很差 → 5 超棒)</label>
        <div class="flex gap-2 text-2xl">
          {% for i in range(1,6) %}
            <label class="cursor-pointer">
              <input type="radio" name="score" value="{{ i }}" {% if i==5 %}checked{% endif %} class="sr-only peer">
              <span class="inline-block px-3 py-1 rounded border border-slate-700 peer-checked:bg-emerald-600 peer-checked:border-emerald-500">{{ i }}</span>
            </label>
          {% endfor %}
        </div>
      </div>
      <div>
        <label class="block text-sm mb-1">你最希望改进什么？(可选)</label>
        <textarea name="text" rows="4"
          class="w-full bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-emerald-500"
          placeholder="比如 '加 CSV 导出', '支持中文更友好', 'UI 可以更简洁'..."></textarea>
      </div>
      <button class="bg-emerald-600 hover:bg-emerald-500 px-6 py-2 rounded font-semibold">提交</button>
    </form>
  {% endif %}
  <p class="mt-6 text-xs text-slate-500">sale_id: {{ sale_id or 'n/a' }}</p>
  <a href="/" class="mt-4 text-sky-400 hover:text-sky-300 text-sm">← 回面板</a>
</div>
</body></html>
"""


@app.route("/feedback/<slug>")
def feedback_page(slug):
    product = memory.get_product(slug)
    if not product:
        # fallback: 从磁盘构造一条
        project_dir = config.OUTPUT_DIR / slug
        if not (project_dir.exists() and project_dir.is_dir()):
            return "not found", 404
        product = {"slug": slug, "name": slug, "tagline": ""}
    sale_id = request.args.get("sale_id", "")
    return render_template_string(FEEDBACK_PAGE, product=product, sale_id=sale_id, success=False)


@app.route("/api/feedback", methods=["POST"])
def api_feedback():
    form = request.form
    slug = (form.get("slug") or "").strip()
    score_raw = form.get("score") or "0"
    text = (form.get("text") or "").strip()
    if not slug:
        return "bad slug", 400
    try:
        score = int(score_raw)
    except ValueError:
        score = 0
    ip = request.remote_addr or "unknown"
    if _should_throttle(ip, f"{slug}|feedback", window=86400, limit=5):
        return "too many", 429
    meta = {"text": text[:500], "ua": request.user_agent.string[:200] if request.user_agent else ""}
    memory.record_event(slug, "feedback", value=float(score), meta=meta, source="onsite")
    product = memory.get_product(slug) or {"slug": slug, "name": slug, "tagline": ""}
    return render_template_string(FEEDBACK_PAGE, product=product, sale_id="", success=True)


@app.route("/api/gumroad-webhook", methods=["POST"])
def gumroad_webhook():
    """Gumroad webhook 卖了 / 退款了之后会 POST 到这里。
    事件示例: {"sale": {"email":"...","product_id":"...","product_name":"...",
                "price": 199, "currency": "usd", "sale_id":"..."},
                "refunded": {类似结构} }
    当前实现: 只要 product_name / id 里能匹配到我们某个产品 slug / name，
    就把它登记到 events 表里，更新 sales/revenue。
    """
    data = request.get_json(force=True, silent=True) or request.form.to_dict()
    if not data:
        return "ok", 200
    is_refund = bool(data.get("refunded")) or "refund" in (data.get("event_type") or "").lower()
    payload = data.get("sale") or data
    product_name = str(payload.get("product_name") or payload.get("name") or "")
    product_id = str(payload.get("product_id") or payload.get("product_permalink") or "")
    # 找到匹配的产品
    matched = None
    for p in memory.list_products(status="active"):
        if p["slug"] in product_name or p["name"] in product_name or p["slug"] in product_id:
            matched = p
            break
    if not matched:
        return "ok", 200  # 不是我们管的产品就忽略
    try:
        price = int(float(payload.get("price") or 0))
    except Exception:
        price = 0
    kind = "refund" if is_refund else "sale"
    meta = {"email": str(payload.get("email", ""))[:100],
            "currency": str(payload.get("currency", "")),
            "sale_id": str(payload.get("id") or payload.get("sale_id", ""))[:80]}
    memory.record_event(matched["slug"], kind, value=float(price), meta=meta, source="gumroad",
                        sale_id=meta["sale_id"])
    return "ok", 200


def start(port: int = 8766):
    print(f"[dashboard] 启动在 http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)


if __name__ == "__main__":
    start()
