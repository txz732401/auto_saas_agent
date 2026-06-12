"""AI 模型路由层
策略:
- 优先用本地 Ollama (完全免费)
- 其次用已填 API Key 的远程服务 (DeepSeek / 智谱 / 通义, 兼容 OpenAI chat completions 协议)
- 按任务复杂度选模型: 
    * 简单总结/文本 → 便宜的小模型
    * 代码/推理/规划 → 强模型
- 所有调用返回统一格式: {text, provider, model, cost_estimate}
"""
from __future__ import annotations
import json
import time
import requests
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

import config


@dataclass
class ModelResponse:
    text: str
    provider: str
    model: str
    cost_estimate: float  # 估算的美元成本 (免费为 0)
    raw: Any = None


MODEL_REGISTRY = {
    "deepseek": {"chat": "deepseek-chat", "reasoner": "deepseek-reasoner"},
    "zhipu": {"chat": "glm-4-flash", "strong": "glm-4"},
    "dashscope": {"chat": "qwen-turbo", "strong": "qwen-plus"},
    "agnes": {"chat": "agnes-2.0-flash", "strong": "agnes-2.0-flash"},
    "ollama": {"chat": None, "strong": None},  # 模型名从 OLLAMA_MODEL 取
}


class ModelRouter:
    def __init__(self):
        self.available_providers = self._detect_providers()
        self.cost_tracker = 0.0

    # ---------- 探测 ----------
    def _detect_providers(self) -> List[str]:
        providers = []
        # 本地优先
        try:
            r = requests.get(f"{config.OLLAMA_BASE_URL}/api/tags", timeout=3)
            if r.status_code == 200 and r.json().get("models"):
                providers.append("ollama")
        except Exception:
            pass
        if config.DEEPSEEK_API_KEY:
            providers.append("deepseek")
        if config.ZHIPU_API_KEY:
            providers.append("zhipu")
        if config.DASHSCOPE_API_KEY:
            providers.append("dashscope")
        if config.AGNES_API_KEY:
            providers.append("agnes")
        return providers

    # ---------- 主入口 ----------
    def chat(
        self,
        prompt: str,
        system: str = "你是一个能自主赚钱的 AI 助手。思考要务实，回复要简洁，拒绝空泛。",
        task_type: str = "chat",  # chat | code | plan
        temperature: float = 0.7,
        max_tokens: int = 2048,
        json_mode: bool = False,
    ) -> Optional[ModelResponse]:
        if not self.available_providers:
            print("[ModelRouter] 没有可用的模型提供者，请在 .env 中至少填一个 API key 或启动 Ollama")
            return None

        for provider in list(self.available_providers):
            try:
                resp = self._call_provider(
                    provider, prompt, system, task_type, temperature, max_tokens, json_mode
                )
                if resp and resp.text:
                    self.cost_tracker += resp.cost_estimate
                    return resp
            except Exception as e:
                print(f"[ModelRouter] {provider} 调用失败: {e}，尝试下一个")
                continue
        return None

    # ---------- 各 Provider 实现 ----------
    def _call_provider(
        self, provider, prompt, system, task_type, temperature, max_tokens, json_mode
    ) -> Optional[ModelResponse]:
        if provider == "ollama":
            return self._call_ollama(prompt, system, temperature, max_tokens, json_mode)
        if provider == "deepseek":
            return self._call_openai_compatible(
                base_url=config.DEEPSEEK_BASE_URL,
                api_key=config.DEEPSEEK_API_KEY,
                model=MODEL_REGISTRY["deepseek"]["chat"] if task_type == "chat" else MODEL_REGISTRY["deepseek"]["reasoner"],
                provider="deepseek",
                prompt=prompt, system=system,
                temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
                cost_per_m_in=0.14, cost_per_m_out=0.28,
            )
        if provider == "zhipu":
            return self._call_openai_compatible(
                base_url=config.ZHIPU_BASE_URL,
                api_key=config.ZHIPU_API_KEY,
                model=MODEL_REGISTRY["zhipu"]["chat"] if task_type == "chat" else MODEL_REGISTRY["zhipu"]["strong"],
                provider="zhipu",
                prompt=prompt, system=system,
                temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
                cost_per_m_in=0.1, cost_per_m_out=0.1,
            )
        if provider == "dashscope":
            return self._call_openai_compatible(
                base_url=config.DASHSCOPE_BASE_URL,
                api_key=config.DASHSCOPE_API_KEY,
                model=MODEL_REGISTRY["dashscope"]["chat"] if task_type == "chat" else MODEL_REGISTRY["dashscope"]["strong"],
                provider="dashscope",
                prompt=prompt, system=system,
                temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
                cost_per_m_in=0.08, cost_per_m_out=0.12,
            )
        if provider == "agnes":
            # Agnes AI 无限期免费，成本计 0
            return self._call_openai_compatible(
                base_url=config.AGNES_BASE_URL,
                api_key=config.AGNES_API_KEY,
                model=config.AGNES_MODEL,  # 用配置里指定的模型名
                provider="agnes",
                prompt=prompt, system=system,
                temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
                cost_per_m_in=0.0, cost_per_m_out=0.0,
            )
        return None

    def _call_ollama(self, prompt, system, temperature, max_tokens, json_mode) -> Optional[ModelResponse]:
        model = config.OLLAMA_MODEL
        url = f"{config.OLLAMA_BASE_URL}/api/chat"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
            "format": "json" if json_mode else "",
        }
        # Ollama 的 format 如果传空字符串会报错，所以移除
        if not json_mode:
            payload.pop("format", None)
        r = requests.post(url, json=payload, timeout=300)
        r.raise_for_status()
        data = r.json()
        text = data.get("message", {}).get("content", "")
        return ModelResponse(text=text, provider="ollama", model=model, cost_estimate=0.0, raw=data)

    def _call_openai_compatible(
        self, base_url, api_key, model, provider, prompt, system,
        temperature, max_tokens, json_mode, cost_per_m_in, cost_per_m_out,
    ) -> Optional[ModelResponse]:
        url = f"{base_url.rstrip('/')}/chat/completions"
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        r = requests.post(url, json=payload, headers=headers, timeout=120)
        r.raise_for_status()
        data = r.json()
        text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        usage = data.get("usage", {})
        in_tok = usage.get("prompt_tokens", 0)
        out_tok = usage.get("completion_tokens", 0)
        cost = (in_tok * cost_per_m_in + out_tok * cost_per_m_out) / 1_000_000
        return ModelResponse(text=text, provider=provider, model=model, cost_estimate=cost, raw=data)


# 单例
router = ModelRouter()


def chat(prompt: str, **kwargs) -> Optional[ModelResponse]:
    """模块级便捷函数"""
    return router.chat(prompt, **kwargs)


def parse_json(text: str) -> Any:
    """容错的 JSON 解析: 先试 ```json ... ```，再试整串，最后兜底"""
    if not text:
        return {}
    cleaned = text.strip()
    # 提取 ```json ... ```
    if "```json" in cleaned:
        start = cleaned.find("```json") + 7
        end = cleaned.find("```", start)
        if end != -1:
            cleaned = cleaned[start:end].strip()
    elif cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # 试着截取第一个 {...} 或 [...]
        for opener, closer in [("{", "}"), ("[", "]")]:
            if opener in cleaned:
                start = cleaned.index(opener)
                depth = 0
                for i in range(start, len(cleaned)):
                    if cleaned[i] == opener:
                        depth += 1
                    elif cleaned[i] == closer:
                        depth -= 1
                        if depth == 0:
                            try:
                                return json.loads(cleaned[start : i + 1])
                            except json.JSONDecodeError:
                                break
        return {"_raw": cleaned}


# 启动时打印可用提供者
if __name__ == "__main__":
    print("可用提供者:", router.available_providers)
    print("累计成本: $", round(router.cost_tracker, 6))
