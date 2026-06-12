"""快速烟雾测试: 验证搜索 + GitHub 搜索 + 记忆层可用"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tools.search_tools import web_search, github
from memory import memory

print("=== 网页搜索测试...")
hits = web_search.search("developer tools github trending 2025", num=5)
print(f"  搜到 {len(hits)} 条")
for h in hits[:3]:
    print(f"    - {h.title[:60]}")

print("\n=== GitHub 搜索测试...")
repos = github.search_repos("json formatter tool", limit=5)
print(f"  搜到 {len(repos)} 个仓库")
for r in repos[:5]:
    print(f"    - {r.get('full_name')} ★{r.get('stars')}")

print("\n=== 记忆层测试...")
memory.log_cycle(cycle_no=0, stage="smoke_test", input="test", decision="Smoke test passed", notes="ok")
print(f"  累计成本:", memory.total_cost())
print("\n全部通过 ✅")
