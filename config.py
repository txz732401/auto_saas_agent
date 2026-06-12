"""全局配置"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

OUTPUT_DIR = BASE_DIR / "output"
LOG_DIR = BASE_DIR / "logs"
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "agent_memory.db"

MAX_TOKENS_PER_CYCLE = 20000
PREFERRED_MODEL = "auto"

# 每轮最大 Token 成本（美元），超预算后跳过 AI 调用降级为规则生成
MAX_COST_PER_CYCLE = float(os.getenv("MAX_COST_PER_CYCLE", "1.0"))

for d in (OUTPUT_DIR, LOG_DIR, DATA_DIR):
    d.mkdir(parents=True, exist_ok=True)

try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY", "")
ZHIPU_BASE_URL = os.getenv("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
DASHSCOPE_BASE_URL = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
# Agnes AI: 新加坡实验室，文本/图像/视频全模态 API 无限期免费
AGNES_API_KEY = os.getenv("AGNES_API_KEY", "")
AGNES_BASE_URL = os.getenv("AGNES_BASE_URL", "https://apihub.agnes-ai.com/v1")
AGNES_MODEL = os.getenv("AGNES_MODEL", "agnes-2.0-flash")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")

# 上报用的面板 URL，生成的 HTML 里的 JS 会 POST 到这里
# 本地开发: http://localhost:8766
# 部署后: https://your-app.onrender.com (不要末尾斜杠)
AGENT_PANEL_URL = os.getenv("AGENT_PANEL_URL", "http://localhost:8766")

# Gumroad API key (用于自动上架数字产品)
# 获取方式: Gumroad 后台 -> Settings -> Advanced -> API
GUMROAD_API_KEY = os.getenv("GUMROAD_API_KEY", "")

# Gitee Pages 自动部署（Agent 生成产品后自动推到公网）
# 申请地址: gitee.com -> 个人设置 -> 私人令牌 -> 生成新令牌（勾 projects 权限）
GITEE_USER = os.getenv("GITEE_USER", "txz600")
GITEE_REPO = os.getenv("GITEE_REPO", "auto-products")
GITEE_TOKEN = os.getenv("GITEE_TOKEN", "")

# GitHub Pages 自动部署（Gitee 打不开时的备选方案）
# 申请地址: github.com -> Settings -> Developer settings -> Personal access tokens -> Tokens (classic) -> Generate（勾 repo 权限）
GITHUB_USER = os.getenv("GITHUB_USER", "")
GITHUB_REPO = os.getenv("GITHUB_REPO", "auto-products")
GITHUB_DEPLOY_TOKEN = os.getenv("GITHUB_DEPLOY_TOKEN", "")

# 部署目标: "github" 或 "gitee" 或 "both"
DEPLOY_TARGET = os.getenv("DEPLOY_TARGET", "github")
