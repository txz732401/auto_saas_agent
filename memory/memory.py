"""记忆层: SQLite 存所有决策日志 + 轻量 RAG + 产品/事件表

核心表:
  cycles   - 每次主循环摘要 (需求、方向、成本、产出路径)
  actions  - 每次具体工具调用/AI 调用 (输入输出、耗时、花费)
  products - 每个上架过的产品 (状态、价格、外部ID)
  events   - 产品行为事件 (访问/点击/付款/退款/反馈)
  knowledge- 知识库 (给 Agent 做 RAG 用)
"""
from __future__ import annotations
import sqlite3
import json
import time
import re
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

import config


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")  # 允许并发读，写入不阻塞读
    conn.execute("PRAGMA synchronous=NORMAL")  # 平衡性能和安全
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = _connect()
    c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS cycles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cycle_no INTEGER,
        stage TEXT,
        input TEXT,
        decision TEXT,
        output_path TEXT,
        cost REAL DEFAULT 0,
        tokens INTEGER DEFAULT 0,
        created_at INTEGER,
        notes TEXT
    );
    CREATE TABLE IF NOT EXISTS actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cycle_id INTEGER,
        kind TEXT,
        provider TEXT,
        prompt_len INTEGER,
        output_len INTEGER,
        cost REAL DEFAULT 0,
        duration REAL,
        summary TEXT,
        meta TEXT,
        created_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS knowledge (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT UNIQUE,
        content TEXT,
        tags TEXT,
        created_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        slug TEXT UNIQUE,
        name TEXT,
        tagline TEXT,
        description TEXT,
        price_cents INTEGER DEFAULT 0,
        status TEXT DEFAULT 'active',
        lifecycle_stage TEXT DEFAULT 'launched',
        gumroad_id TEXT,
        num_pageviews INTEGER DEFAULT 0,
        num_buy_clicks INTEGER DEFAULT 0,
        num_sales INTEGER DEFAULT 0,
        revenue_cents INTEGER DEFAULT 0,
        review_score REAL DEFAULT 0,
        notes TEXT,
        created_at INTEGER,
        updated_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_slug TEXT,
        kind TEXT,
        value REAL DEFAULT 0,
        meta TEXT DEFAULT '{}',
        source TEXT DEFAULT 'onsite',
        sale_id TEXT,
        created_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS trend_signals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        keyword TEXT,
        source TEXT,
        score REAL DEFAULT 0,
        trend TEXT,
        volume INTEGER DEFAULT 0,
        meta TEXT DEFAULT '{}',
        created_at INTEGER
    );
    CREATE INDEX IF NOT EXISTS idx_actions_cycle ON actions(cycle_id);
    CREATE INDEX IF NOT EXISTS idx_cycles_stage ON cycles(stage);
    CREATE INDEX IF NOT EXISTS idx_products_status ON products(status);
    CREATE INDEX IF NOT EXISTS idx_events_product ON events(product_slug);
    CREATE INDEX IF NOT EXISTS idx_events_kind ON events(kind);
    CREATE INDEX IF NOT EXISTS idx_events_created ON events(created_at);
    CREATE INDEX IF NOT EXISTS idx_signals_keyword ON trend_signals(keyword);
    CREATE INDEX IF NOT EXISTS idx_signals_created ON trend_signals(created_at);
    """)
    conn.commit()
    conn.close()


init_db()


def log_cycle(cycle_no: int, stage: str, input: str = "", decision: str = "", output_path: str = "", cost: float = 0, tokens: int = 0, notes: str = "", **kwargs) -> int:
    input_text = input or kwargs.get("input_text", "")
    conn = _connect()
    c = conn.cursor()
    c.execute(
        "INSERT INTO cycles(cycle_no,stage,input,decision,output_path,cost,tokens,created_at,notes) VALUES (?,?,?,?,?,?,?,?,?)",
        (cycle_no, stage, input_text, decision, output_path, cost, tokens, int(time.time()), notes),
    )
    new_id = c.lastrowid
    conn.commit()
    conn.close()
    return new_id


def log_action(cycle_id: int, kind: str, provider: str = "", prompt_len: int = 0, output_len: int = 0,
               cost: float = 0, duration: float = 0, summary: str = "", meta: str = "") -> int:
    conn = _connect()
    c = conn.cursor()
    c.execute(
        "INSERT INTO actions(cycle_id,kind,provider,prompt_len,output_len,cost,duration,summary,meta,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (cycle_id, kind, provider, prompt_len, output_len, cost, duration, summary, meta or "{}", int(time.time())),
    )
    new_id = c.lastrowid
    conn.commit()
    conn.close()
    return new_id


def recent_cycles(limit: int = 20) -> List[Dict]:
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM cycles ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def recent_actions(limit: int = 30) -> List[Dict]:
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM actions ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def total_cost() -> float:
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT COALESCE(SUM(cost),0) FROM cycles")
    v = c.fetchone()[0]
    conn.close()
    return float(v)


# ---------- 简单 RAG ----------
def _tokenize(text: str) -> List[str]:
    """中文切字 + 英文切词的简易分 token"""
    text = (text or "").lower()
    tokens = set(re.findall(r"[a-z0-9]{2,}", text))
    # 中文: 取所有二字组合
    cn = re.findall(r"[\u4e00-\u9fff]+", text)
    for seg in cn:
        for i in range(len(seg) - 1):
            tokens.add(seg[i : i + 2])
        if len(seg) <= 4:
            tokens.add(seg)
    return [t for t in tokens if len(t) >= 2]


def upsert_knowledge(key: str, content: str, tags: str = ""):
    conn = _connect()
    c = conn.cursor()
    c.execute(
        "INSERT INTO knowledge(key,content,tags,created_at) VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE SET content=excluded.content, tags=excluded.tags",
        (key, content, tags, int(time.time())),
    )
    conn.commit()
    conn.close()


def get_knowledge(key: str) -> Optional[Dict]:
    """按 key 读取一条知识库记录，不存在返回 None。"""
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM knowledge WHERE key=?", (key,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None


def recall(query: str, top_k: int = 5) -> List[Dict]:
    """根据关键词重合度返回最相关的知识库条目"""
    q_tokens = set(_tokenize(query))
    if not q_tokens:
        return []
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM knowledge ORDER BY id DESC LIMIT 100")
    docs = [dict(r) for r in c.fetchall()]
    conn.close()
    scored = []
    for d in docs:
        doc_tokens = set(_tokenize(d["content"] + " " + d.get("tags", "") + " " + d["key"]))
        overlap = len(q_tokens & doc_tokens)
        if overlap > 0:
            scored.append((overlap, d))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [d for _, d in scored[:top_k]]


def summarize_memory_for_prompt() -> str:
    """用于喂给 AI 的记忆摘要: 最近几轮做了啥"""
    cycles = recent_cycles(5)
    if not cycles:
        return "暂无历史。"
    lines = ["[最近决策历史]"]
    for c in cycles:
        line = f"- 第{c['cycle_no']}轮 {c['stage']}: {c['decision'][:80]}"
        if c.get("output_path"):
            line += f" -> {Path(c['output_path']).name}"
        lines.append(line)
    return "\n".join(lines)


# ---------- 产品 / 事件 ----------

def register_product(slug: str, name: str, tagline: str = "", description: str = "",
                     price_cents: int = 0, status: str = "active", notes: str = "") -> int:
    """登记一个产品 (如果 slug 存在则更新时间戳)"""
    now = int(time.time())
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT id FROM products WHERE slug=?", (slug,))
    row = c.fetchone()
    if row:
        c.execute(
            "UPDATE products SET name=?, tagline=?, description=?, price_cents=?, status=?, notes=?, updated_at=? WHERE slug=?",
            (name, tagline, description, price_cents, status, notes, now, slug),
        )
        pid = row["id"]
    else:
        c.execute(
            "INSERT INTO products(slug,name,tagline,description,price_cents,status,lifecycle_stage,notes,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (slug, name, tagline, description, price_cents, status, "launched", notes, now, now),
        )
        pid = c.lastrowid
    conn.commit()
    conn.close()
    return pid


def record_event(product_slug: str, kind: str, value: float = 0,
                  meta: Dict = None, source: str = "onsite", sale_id: str = "") -> int:
    """写入一个产品事件，并更新 products 对应计数。
    kind in: pageview / click_buy / sale / refund / feedback
    """
    assert kind in {"pageview", "click_buy", "sale", "refund", "feedback"}, f"unknown kind: {kind}"
    now = int(time.time())
    meta_json = json.dumps(meta or {}, ensure_ascii=False)
    conn = _connect()
    c = conn.cursor()
    c.execute(
        "INSERT INTO events(product_slug,kind,value,meta,source,sale_id,created_at) VALUES (?,?,?,?,?,?,?)",
        (product_slug, kind, value, meta_json, source, sale_id, now),
    )
    eid = c.lastrowid
    # 更新 products 计数
    if kind == "pageview":
        c.execute("UPDATE products SET num_pageviews = COALESCE(num_pageviews,0)+1, updated_at=? WHERE slug=?", (now, product_slug))
    elif kind == "click_buy":
        c.execute("UPDATE products SET num_buy_clicks = COALESCE(num_buy_clicks,0)+1, updated_at=? WHERE slug=?", (now, product_slug))
    elif kind == "sale":
        c.execute("UPDATE products SET num_sales = COALESCE(num_sales,0)+1, revenue_cents = COALESCE(revenue_cents,0)+?, updated_at=? WHERE slug=?", (int(value), now, product_slug))
    elif kind == "refund":
        c.execute("UPDATE products SET num_sales = COALESCE(num_sales,0)-1, revenue_cents = COALESCE(revenue_cents,0)-?, updated_at=? WHERE slug=?", (int(value), now, product_slug))
    elif kind == "feedback":
        # 更新平均评分
        c.execute(
            "SELECT review_score, id FROM products WHERE slug=?", (product_slug,))
        row = c.fetchone()
        if row:
            c.execute(
                "SELECT COUNT(*) n, AVG(value) v FROM events WHERE product_slug=? AND kind='feedback' AND value>0",
                (product_slug,),
            )
            stat = c.fetchone()
            avg = round(float(stat["v"] or 0), 2)
            c.execute("UPDATE products SET review_score=?, updated_at=? WHERE slug=?", (avg, now, product_slug))
    conn.commit()
    conn.close()
    return eid


def list_products(status: Optional[str] = None, limit: int = 100) -> List[Dict]:
    conn = _connect()
    c = conn.cursor()
    if status:
        c.execute("SELECT * FROM products WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit))
    else:
        c.execute("SELECT * FROM products ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def get_product(slug: str) -> Optional[Dict]:
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM products WHERE slug=?", (slug,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None


def recent_events(product_slug: Optional[str] = None, limit: int = 50) -> List[Dict]:
    conn = _connect()
    c = conn.cursor()
    if product_slug:
        c.execute("SELECT * FROM events WHERE product_slug=? ORDER BY id DESC LIMIT ?", (product_slug, limit))
    else:
        c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def update_product_status(slug: str, status: str, notes: str = "") -> bool:
    conn = _connect()
    c = conn.cursor()
    c.execute("UPDATE products SET status=?, notes=COALESCE(notes,'') || ? , updated_at=? WHERE slug=?",
              (status, f" [{int(time.time())}] {notes}; ", int(time.time()), slug))
    ok = c.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def product_health_report() -> List[Dict]:
    """每个产品一行，含点击率/转化率等指标。"""
    products = list_products()
    now = int(time.time())
    day_ago = now - 24 * 3600
    week_ago = now - 7 * 24 * 3600

    conn = _connect()
    c = conn.cursor()
    for p in products:
        slug = p["slug"]
        # 按时间范围做一次聚合
        c.execute(
            "SELECT kind, COUNT(*) n FROM events WHERE product_slug=? AND created_at>=? GROUP BY kind",
            (slug, week_ago),
        )
        weekly = {row["kind"]: row["n"] for row in c.fetchall()}
        c.execute(
            "SELECT kind, COUNT(*) n FROM events WHERE product_slug=? AND created_at>=? GROUP BY kind",
            (slug, day_ago),
        )
        daily = {row["kind"]: row["n"] for row in c.fetchall()}

        pv = max(int(p.get("num_pageviews") or 0), 1)
        clicks = int(p.get("num_buy_clicks") or 0)
        sales = int(p.get("num_sales") or 0)
        p["click_rate_pct"] = round(100.0 * clicks / pv, 1) if pv else 0.0
        p["conversion_pct"] = round(100.0 * sales / pv, 1) if pv else 0.0
        p["revenue_usd"] = round(int(p.get("revenue_cents") or 0) / 100.0, 2)
        p["events_24h"] = daily
        p["events_7d"] = weekly
        # 简单决策建议
        if sales == 0 and p["created_at"] and (now - p["created_at"]) > 14 * 24 * 3600:
            p["suggestion"] = "kill"  # 14天 0 销售 → 建议下架
        elif sales == 0 and clicks > 0:
            p["suggestion"] = "tweak_price_or_copy"  # 有人点但没人买 → 改文案/价格
        elif sales > 0 and (p.get("review_score") or 0) >= 4:
            p["suggestion"] = "expand"  # 有销售且反馈好 → 扩展
        elif sales > 0 and (p.get("review_score") or 0) and p["review_score"] < 3:
            p["suggestion"] = "review_quality"  # 差评多 → 审视产品质量
        else:
            p["suggestion"] = "observe"

        p["age_days"] = int((now - (p.get("created_at") or now)) / 86400)
    conn.close()
    # 按"最值得关注"排序: 有销售的在前，其次点击率高的，最后零交互
    products.sort(key=lambda p: (-int(p.get("num_sales") or 0), -float(p.get("click_rate_pct") or 0), -int(p.get("num_pageviews") or 0)))
    return products


# ---------- 趋势信号 ----------

def save_trend_signals(signals: List[Dict]):
    """批量保存趋势信号。"""
    now = int(time.time())
    conn = _connect()
    c = conn.cursor()
    for sig in signals:
        c.execute(
            "INSERT INTO trend_signals(keyword,source,score,trend,volume,meta,created_at) VALUES (?,?,?,?,?,?,?)",
            (sig["keyword"], sig["source"], sig["score"], sig["trend"], sig["volume"],
             json.dumps(sig.get("meta", {}), ensure_ascii=False), now),
        )
    conn.commit()
    conn.close()


def recent_signals(hours: int = 24, limit: int = 100) -> List[Dict]:
    """获取最近一段时间的信号。"""
    since = int(time.time()) - hours * 3600
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM trend_signals WHERE created_at>=? ORDER BY score DESC LIMIT ?", (since, limit))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def top_trending_keywords(hours: int = 24, limit: int = 20) -> List[Dict]:
    """获取最近最热门的关键词（去重，取最高分）。"""
    since = int(time.time()) - hours * 3600
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT keyword, MAX(score) as max_score, GROUP_CONCAT(DISTINCT source) as sources, "
              "COUNT(DISTINCT source) as source_count, MAX(trend) as trend "
              "FROM trend_signals WHERE created_at>=? GROUP BY keyword ORDER BY max_score DESC LIMIT ?",
              (since, limit))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def get_signals_for_keyword(keyword: str, hours: int = 72) -> List[Dict]:
    """获取某个关键词的历史信号。"""
    since = int(time.time()) - hours * 3600
    conn = _connect()
    c = conn.cursor()
    c.execute("SELECT * FROM trend_signals WHERE keyword=? AND created_at>=? ORDER BY created_at DESC",
              (keyword, since))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows
