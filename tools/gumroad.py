"""Gumroad API 封装: 自动上架数字产品。

Gumroad 是一个数字产品销售平台，支持：
  - 创建/更新产品 (名称、描述、价格、封面、文件)
  - 生成购买链接
  - 查询销售记录
  - Webhook 接收付款/退款通知

API 文档: https://gumroad.com/api文档

使用前需要在 .env 中配置 GUMROAD_API_KEY
获取方式: Gumroad 后台 -> Settings -> Advanced -> API
"""
from __future__ import annotations
import os
import json
import time
from typing import List, Dict, Optional
from dataclasses import dataclass

import requests


@dataclass
class GumroadProduct:
    """Gumroad 产品数据结构。"""
    id: str
    name: str
    description: str
    price_cents: int  # 价格（美分）
    url: str  # 购买链接
    short_url: str  # 短链接
    preview_url: str  # 预览链接
    published: bool
    customizable_price: bool  # 是否允许自定义价格
    require_shipping: bool  # 是否需要发货（数字产品为 False）
    created_at: str
    sales_count: int = 0
    sales_usd_cents: int = 0


class GumroadClient:
    """Gumroad API 客户端。"""

    BASE_URL = "https://api.gumroad.com/v2"

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("GUMROAD_API_KEY", "")
        self.mock_mode = not self.api_key
        if self.mock_mode:
            print("[Gumroad] 未配置 GUMROAD_API_KEY，使用模拟模式（不会真的上架）")

    def _request(self, method: str, path: str, data: Dict = None, params: Dict = None) -> Dict:
        """发送 API 请求。"""
        if self.mock_mode:
            return self._mock_response(method, path, data, params)

        url = f"{self.BASE_URL}{path}"
        headers = {}
        # Gumroad API 使用 form data 或 query parameter
        if method in ("POST", "PUT", "DELETE"):
            data = data or {}
            data["access_token"] = self.api_key
        else:
            params = params or {}
            params["access_token"] = self.api_key

        try:
            if method == "GET":
                resp = requests.get(url, params=params, timeout=30)
            elif method == "POST":
                resp = requests.post(url, data=data, timeout=30)
            elif method == "PUT":
                resp = requests.put(url, data=data, timeout=30)
            elif method == "DELETE":
                resp = requests.delete(url, data=data, timeout=30)
            else:
                raise ValueError(f"Unknown method: {method}")

            if resp.status_code == 401:
                print("[Gumroad] API key 无效，切换到模拟模式")
                self.mock_mode = True
                return self._mock_response(method, path, data, params)

            result = resp.json()
            if not result.get("success"):
                print(f"[Gumroad] API 错误: {result.get('message', 'unknown')}")
            return result
        except Exception as e:
            print(f"[Gumroad] 请求失败: {e}")
            return {"success": False, "message": str(e)}

    def _mock_response(self, method: str, path: str, data: Dict, params: Dict) -> Dict:
        """模拟 API 响应（无 API key 时使用）。"""
        mock_id = f"mock_{int(time.time())}"
        if "/products" in path and method == "POST":
            return {
                "success": True,
                "product": {
                    "id": mock_id,
                    "name": data.get("name", "Mock Product"),
                    "description": data.get("description", ""),
                    "price": data.get("price", 0),
                    "url": f"https://gum.co/{mock_id}",
                    "short_url": f"https://gum.co/{mock_id}",
                    "preview_url": f"https://gumroad.com/l/{mock_id}",
                    "published": data.get("published", False),
                    "customizable_price": data.get("customizable_price", False),
                    "require_shipping": False,
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            }
        elif "/products" in path and method == "GET":
            return {
                "success": True,
                "products": [],
            }
        elif "/sales" in path:
            return {
                "success": True,
                "sales": [],
            }
        return {"success": True}

    # ========== 产品操作 ==========

    def create_product(
        self,
        name: str,
        description: str = "",
        price_cents: int = 0,
        customizable_price: bool = True,
        published: bool = True,
        tags: List[str] = None,
        custom_permalink: str = None,
        preview_url: str = None,
    ) -> Optional[GumroadProduct]:
        """创建一个数字产品。

        Args:
            name: 产品名称
            description: 产品描述（支持 Markdown）
            price_cents: 价格（美分），0 表示免费
            customizable_price: 是否允许用户自定义价格（建议开启）
            published: 是否立即发布
            tags: 标签列表
            custom_permalink: 自定义链接后缀（如 "my-tool" -> gum.co/my-tool）
            preview_url: 预览图 URL

        Returns:
            GumroadProduct 或 None
        """
        data = {
            "name": name,
            "description": description,
            "price": price_cents,
            "customizable_price": "true" if customizable_price else "false",
            "published": "true" if published else "false",
            "require_shipping": "false",  # 数字产品不需要发货
        }
        if tags:
            data["tags"] = ",".join(tags)
        if custom_permalink:
            data["custom_permalink"] = custom_permalink
        if preview_url:
            data["preview_url"] = preview_url

        result = self._request("POST", "/products", data=data)
        if result.get("success") and "product" in result:
            p = result["product"]
            return GumroadProduct(
                id=p["id"],
                name=p["name"],
                description=p.get("description", ""),
                price_cents=int(p.get("price", 0)),
                url=p.get("url", ""),
                short_url=p.get("short_url", ""),
                preview_url=p.get("preview_url", ""),
                published=p.get("published", False),
                customizable_price=p.get("customizable_price", False),
                require_shipping=p.get("require_shipping", False),
                created_at=p.get("created_at", ""),
            )
        return None

    def update_product(
        self,
        product_id: str,
        name: str = None,
        description: str = None,
        price_cents: int = None,
        published: bool = None,
    ) -> bool:
        """更新产品信息。"""
        data = {}
        if name is not None:
            data["name"] = name
        if description is not None:
            data["description"] = description
        if price_cents is not None:
            data["price"] = price_cents
        if published is not None:
            data["published"] = "true" if published else "false"

        result = self._request("PUT", f"/products/{product_id}", data=data)
        return result.get("success", False)

    def get_product(self, product_id: str) -> Optional[GumroadProduct]:
        """获取单个产品信息。"""
        result = self._request("GET", f"/products/{product_id}")
        if result.get("success") and "product" in result:
            p = result["product"]
            return GumroadProduct(
                id=p["id"],
                name=p["name"],
                description=p.get("description", ""),
                price_cents=int(p.get("price", 0)),
                url=p.get("url", ""),
                short_url=p.get("short_url", ""),
                preview_url=p.get("preview_url", ""),
                published=p.get("published", False),
                customizable_price=p.get("customizable_price", False),
                require_shipping=p.get("require_shipping", False),
                created_at=p.get("created_at", ""),
                sales_count=p.get("sales_count", 0),
                sales_usd_cents=p.get("sales_usd_cents", 0),
            )
        return None

    def list_products(self) -> List[GumroadProduct]:
        """列出所有产品。"""
        result = self._request("GET", "/products")
        products = []
        if result.get("success"):
            for p in result.get("products", []):
                products.append(GumroadProduct(
                    id=p["id"],
                    name=p["name"],
                    description=p.get("description", ""),
                    price_cents=int(p.get("price", 0)),
                    url=p.get("url", ""),
                    short_url=p.get("short_url", ""),
                    preview_url=p.get("preview_url", ""),
                    published=p.get("published", False),
                    customizable_price=p.get("customizable_price", False),
                    require_shipping=p.get("require_shipping", False),
                    created_at=p.get("created_at", ""),
                    sales_count=p.get("sales_count", 0),
                    sales_usd_cents=p.get("sales_usd_cents", 0),
                ))
        return products

    def delete_product(self, product_id: str) -> bool:
        """删除产品。"""
        result = self._request("DELETE", f"/products/{product_id}")
        return result.get("success", False)

    # ========== 优惠码 ==========

    def create_offer_code(
        self,
        product_id: str,
        code: str,
        discount_percent: int = None,
        discount_cents: int = None,
        max_purchase_count: int = None,
        expires_at: str = None,
    ) -> Optional[Dict]:
        """创建优惠码。

        Args:
            product_id: 产品 ID
            code: 优惠码（如 "LAUNCH20"）
            discount_percent: 折扣百分比（如 20 表示 8 折）
            discount_cents: 固定折扣金额（美分）
            max_purchase_count: 最大使用次数
            expires_at: 过期时间（ISO 格式）
        """
        data = {"code": code}
        if discount_percent is not None:
            data["offer_type"] = "percentage"
            data["amount"] = discount_percent
        elif discount_cents is not None:
            data["offer_type"] = "cents"
            data["amount"] = discount_cents
        else:
            data["offer_type"] = "percentage"
            data["amount"] = 10  # 默认 9 折

        if max_purchase_count is not None:
            data["max_purchase_count"] = max_purchase_count
        if expires_at is not None:
            data["expires_at"] = expires_at

        result = self._request("POST", f"/products/{product_id}/offer_codes", data=data)
        if result.get("success"):
            return result.get("offer_code")
        return None

    # ========== 销售 ==========

    def list_sales(
        self,
        product_id: str = None,
        before: str = None,
        after: str = None,
        page: int = 1,
    ) -> List[Dict]:
        """查询销售记录。

        Args:
            product_id: 可选，筛选特定产品
            before: 可选，此时间之前的销售（ISO 格式）
            after: 可选，此时间之后的销售
            page: 页码
        """
        params = {"page": page}
        if product_id:
            params["product_id"] = product_id
        if before:
            params["before"] = before
        if after:
            params["after"] = after

        result = self._request("GET", "/sales", params=params)
        if result.get("success"):
            return result.get("sales", [])
        return []

    def get_sale(self, sale_id: str) -> Optional[Dict]:
        """获取单个销售详情。"""
        result = self._request("GET", f"/sales/{sale_id}")
        if result.get("success"):
            return result.get("sale")
        return None

    # ========== 便捷方法 ==========

    def quick_create(
        self,
        name: str,
        description: str = "",
        price_usd: float = 0,
        tags: List[str] = None,
    ) -> Dict:
        """快速创建一个产品并返回上架信息。

        Returns:
            {
                "success": bool,
                "product_id": str,
                "buy_url": str,  # 购买链接（放到产品页的按钮上）
                "preview_url": str,
                "mock": bool,  # 是否为模拟模式
            }
        """
        price_cents = int(price_usd * 100)
        product = self.create_product(
            name=name,
            description=description,
            price_cents=price_cents,
            customizable_price=True,
            published=True,
            tags=tags,
        )
        if product:
            return {
                "success": True,
                "product_id": product.id,
                "buy_url": product.url or product.short_url,
                "preview_url": product.preview_url,
                "mock": self.mock_mode,
            }
        return {"success": False, "mock": self.mock_mode}


# 全局客户端
_client: Optional[GumroadClient] = None


def get_client() -> GumroadClient:
    """获取全局 Gumroad 客户端。"""
    global _client
    if _client is None:
        _client = GumroadClient()
    return _client


def quick_create_product(name: str, description: str = "", price_usd: float = 0, tags: List[str] = None) -> Dict:
    """便捷函数：快速创建产品。"""
    return get_client().quick_create(name, description, price_usd, tags)


# ========== 测试 ==========
if __name__ == "__main__":
    print("[Gumroad] 测试 API 连接...")
    client = GumroadClient()

    # 测试创建产品
    result = client.quick_create(
        name="Test Tool - Auto Generated",
        description="这是一个测试产品，由 Auto SaaS Agent 自动生成。",
        price_usd=0,
        tags=["developer tool", "test"],
    )
    print(f"创建结果: {json.dumps(result, indent=2, ensure_ascii=False)}")

    # 列出现有产品
    products = client.list_products()
    print(f"现有产品数: {len(products)}")
