# 云端部署指南

让 Auto SaaS Agent 在云端 24h 自动运行，不需要开电脑。

---

## 安全须知：密钥保护

**所有 API key 都不能写进代码。** 项目已配置 `.gitignore`，`.env` 文件不会被提交到 GitHub。

**正确做法**：
1. **本地开发** — 把 `.env.example` 复制为 `.env`，在里面填 key
2. **GitHub Secrets** — GitHub Actions 用的是仓库 Secrets（Settings → Secrets），不是文件
3. **Render 环境变量** — Render 控制台设置，不是代码

**危险做法**（不要做）：
- ❌ 把 API key 直接写进 Python 代码
- ❌ 把 `.env` 提交到 GitHub
- ❌ 把 key 写进 GitHub Actions 的 yaml 文件里

---

## 方案一：GitHub Actions 定时任务（推荐，最简单）

**优点**：完全免费 · 无需服务器 · 5 分钟完成
**缺点**：最长延迟 12 小时才跑一次（免费版限制）

### 步骤

**1. 创建 GitHub 仓库**
```bash
# 如果还没有仓库
cd auto_saas_agent
git init
git add .
git commit -m "Initial commit"
gh repo create auto-saas-agent --private --push
# 或用 GitHub 网页手动创建
```

**2. 添加 API Key 作为 Secrets**
在 GitHub 仓库页面 → Settings → Secrets and variables → Actions → New repository secret:

| Secret 名称 | 内容 |
|---|---|
| `DEEPSEEK_API_KEY` | 你的 DeepSeek API Key（或其他模型 key） |
| `ZHIPU_API_KEY` | 智谱 API Key（可选） |
| `DASHSCOPE_API_KEY` | 通义 API Key（可选） |
| `GUMROAD_API_KEY` | Gumroad API Key（可选，用于自动上架） |
| `AGENT_PANEL_URL` | 你的面板 URL，例如 `https://auto-saas.onrender.com`（可选） |

**3. 推送代码**
```bash
git push origin main
```

**4. 检查运行结果**
GitHub → Actions 标签页 → 查看 "Auto SaaS Agent · 定时扫描" 的运行记录

---

## 方案二：Render 永久运行（推荐，可 24h 在线）

**优点**：有 Web 面板 · 随时可访问 · 可手动触发任务
**缺点**：免费版每月 750 小时（每天约 24h，刚好够）

### 步骤

**1. 注册 Render**
- 访问 https://render.com
- 用 GitHub 账号登录
- 免费注册

**2. 连接 GitHub 仓库**
- Dashboard → New → Web Service
- Connect a GitHub repository → 选择 `auto-saas-agent`

**3. 配置服务**

| 配置项 | 值 |
|---|---|
| Name | `auto-saas-agent` |
| Region | Oregon（美国西部）或 Singapore |
| Branch | `main` |
| Root Directory | （留空） |
| Runtime | `Python` |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python dashboard/app.py` |
| Plan | Free |

**4. 添加环境变量**
在 Environment → Environment Variables 添加：

```
DEEPSEEK_API_KEY   = 你的 API key
GUMROAD_API_KEY    = 你的 Gumroad API key（可选）
AGENT_PANEL_URL    = https://auto-saas-agent.onrender.com
FLASK_ENV          = production
```

**5. 部署**
- 点击 "Create Web Service"
- 等待构建完成（1-3 分钟）
- 访问 `https://auto-saas-agent.onrender.com`

### Render 免费版注意事项

- **每月 750 小时**（24h × 31 天 = 744 小时，刚好够）
- **休眠**：15 分钟无访问会休眠，唤醒需要 30 秒
- **唤醒方法**：GitHub Actions 每 12 小时触发一次，Render 会被自动唤醒

---

## 方案三：GitHub Actions + Render Webhook（最完整）

结合方案一和方案二：

1. **GitHub Actions** 每 12 小时触发定时任务（采集信号 + 生成产品）
2. **Render** 作为 Web 面板长期在线（查看数据 + 手动触发）

### 配置步骤

1. **Render** 部署完成后，在 Render 控制台获取 Webhook URL：
   - Web Service → Events → Copy Webhook URL

2. **在 GitHub Actions 里加一个步骤**，让定时任务完成后通知 Render：
```yaml
- name: 唤醒 Render 面板
  run: |
    curl -X POST https://api.render.com/v1/services/YOUR_SERVICE_ID/wake
    -H "Authorization: Bearer ${{ secrets.RENDER_API_KEY }}"
```

---

## 快速验证

部署完成后，运行一次测试：
```bash
# 本地测试信号采集
python _test_signals.py

# 本地测试完整流程（需要 API key）
python run.py --seed "json formatter" --cycles 1

# 本地测试面板
python dashboard/app.py
# 浏览器打开 http://localhost:8766
```

---

## 监控运行状态

| 平台 | 查看位置 |
|---|---|
| GitHub Actions | 仓库 → Actions → "Auto SaaS Agent · 定时扫描" |
| Render | Dashboard → auto-saas-agent → Logs |
| 数据 | Render 面板 → 产品健康度表格 |

---

## 常见问题

**Q: GitHub Actions 报 401 错误？**
A: API key 没配置或配置错误。在 GitHub → Settings → Secrets 检查。

**Q: Render 部署失败？**
A: 检查 Build Log，常见原因：
- Python 版本不对（用 3.11）
- 依赖安装失败（检查 requirements.txt）
- 端口没设置对（dashboard/app.py 默认 8766）

**Q: 定时任务没触发？**
A: GitHub Actions 免费版最短间隔是 5 分钟，cron `*/12 * * *` 是每 12 小时。

**Q: Token 消耗太高？**
A: 在 `config.py` 里设 `MAX_TOKENS_PER_CYCLE = 5000`，或在 `.env` 填预算限制。
