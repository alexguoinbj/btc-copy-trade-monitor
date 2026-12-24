#!/usr/bin/env python3
"""熬鹰资本 & Btc星辰 币安带单实时监控脚本（适配 GitHub Actions 与本地轮询）。

监控维度（每位交易员独立追踪与去重）：
1. 账户概览（lead-portfolio/detail）：带单保证金余额、跟单规模 AUM、是否隐藏实盘持仓（positionShow）。
2. 公开实盘持仓变动（lead-data/positions）：当交易员开启公开持仓时，检测新开仓 / 平仓 / 加减仓。
3. 最新开平仓成交明细（lead-portfolio/order-history）：实时捕获开多 / 平多 / 开空 / 平空成交（即便隐藏当前持仓，该接口仍实时暴露每笔成交），并自动聚合同币种同方向的拆单成交。
4. 历史仓位平仓结算（lead-portfolio/position-history）：捕获完整仓位平仓后的杠杆、开平仓均价、已实现盈亏（U）与收益率（ROI）。
5. 未平仓净头寸推算：当交易员隐藏持仓（positionShow=False）时，基于最近已平仓时间点之后的成交记录自动还原当前疑似在途持仓。

环境变量：
- BINANCE_BASE_URL    : 可选，自定义币安反代地址（如部署在 Vercel 香港 hkg1 / 新加坡 sin1 的反代域名，用于绕过 GitHub Actions 美国机房 HTTP 451 封锁）
- BINANCE_PROXY_TOKEN : 可选，配合自建反代的鉴权请求头 X-Proxy-Token
- BINANCE_PROXY       : 可选，HTTP/HTTPS/SOCKS5 代理地址（例如 socks5h://user:pass@host:port 或 http://host:port；未设置时自动读取系统 HTTPS_PROXY）
- PUSHPLUS_TOKEN      : 可选，PushPlus 微信推送 Token
- SERVERCHAN_SENDKEY  : 可选，Server酱 微信推送 SendKey
- WECOM_WEBHOOK_URL   : 可选，企业微信群机器人 Webhook URL
- DINGTALK_WEBHOOK_URL: 可选，钉钉群机器人 Webhook URL
- DINGTALK_SECRET     : 可选，钉钉群机器人加签密钥（SEC...）
- DINGTALK_KEYWORD    : 可选，钉钉群机器人自定义关键词
- BARK_URL            : 可选，iPhone Bark 推送地址（如 https://api.day.app/你的Key/）
- BARK_LEVEL          : 可选，Bark 提醒级别（默认 timeSensitive 穿透专注模式，可选 critical 穿透静音）
- BARK_CALL           : 可选，设为 1 时触发 30 秒持续响铃（仅真实交易异动时响铃）
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

BJ = timezone(timedelta(hours=8))
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

TRADERS: dict[str, dict[str, Any]] = {
    "aoying": {
        "key": "aoying",
        "label": "熬鹰资本",
        "tier": "🥇A级",
        "pid": "5075281354358777856",
        "mode": "futures",
        "square_username": "god_of_trader_tony",
        "square_uid": "n70e1z_XTlTlnAgaR6wqOw",
        "tp_pct": 0.015,
        "sl_pct": 0.05,
    },
    "xingchen": {
        "key": "xingchen",
        "label": "Btc星辰",
        "tier": "❌D级",
        "pid": "4751838302089254401",
        "mode": "futures",
        "square_username": "btc7873",
        "square_uid": "ZCZBFHnlDBlFH8hCGIgANw",
    },
    "xianjige": {
        "key": "xianjige",
        "label": "先及格",
        "tier": "👑S级",
        "pid": "5279472349303626752",
        "mode": "futures",
        "tp_pct": 0.02,
        "sl_pct": 0.06,
    },
    "fashao": {
        "key": "fashao",
        "label": "发烧好了呢",
        "tier": "🥇A级",
        "pid": "5271501457743196416",
        "mode": "futures",
        "tp_pct": 0.02,
        "sl_pct": 0.06,
    },
    "shuangfantian": {
        "key": "shuangfantian",
        "label": "爽翻天",
        "tier": "❌D级",
        "pid": "5170016259600335617",
        "mode": "futures",
        "square_username": "Square-Creator-7ce9d5cc2d7c1",
        "square_uid": "jkAMVHR4ct8ky82F0Z0VeA",
        "tp_pct": 0.015,
        "sl_pct": 0.05,
    },
    "minhang": {
        "key": "minhang",
        "label": "敏航量化基金",
        "tier": "🥈B级",
        "pid": "5341103471872612097",
        "mode": "futures",
        "square_username": "Square-Creator-19b7636ffacc0",
        "square_uid": "d3tLwANAXVWEMPvsrfHdBg",
        "tp_pct": 0.02,
        "sl_pct": 0.06,
    },
    "hongmo": {
        "key": "hongmo",
        "label": "红魔禁地封印",
        "tier": "🥇A级",
        "pid": "5341123433699765761",
        "mode": "futures",
        "square_username": "Square-Creator-ae2e3568530a0",
        "square_uid": "ZSUhwhZ-LjtsdyEpHFapug",
        "tp_pct": 0.02,
        "sl_pct": 0.06,
    },
    "jianbin": {
        "key": "jianbin",
        "label": "建斌论坛",
        "tier": "🥉C级",
        "pid": "5341106085177484800",
        "mode": "futures",
        "square_username": "Square-Creator-0775c4480df07",
        "square_uid": "CDbj_9Q8gFN_M8mibgu5jA",
        "tp_pct": 0.02,
        "sl_pct": 0.06,
    },
}

DEFAULT_TRADERS_STR = "aoying,xingchen,xianjige,fashao,shuangfantian,minhang,hongmo,jianbin"


def bj_now() -> datetime:
    return datetime.now(BJ)


def bj_str(ms: int | float | None) -> str:
    if not ms:
        return ""
    return datetime.fromtimestamp(float(ms) / 1000.0, BJ).strftime("%Y-%m-%d %H:%M:%S")


def fmt_u(val: float | str | None) -> str:
    try:
        v = float(val or 0.0)
    except (TypeError, ValueError):
        return "0 U"
    sign = "+" if v > 0 else ""
    if abs(v) >= 10000:
        return f"{sign}{v / 10000:.2f}万 U"
    return f"{sign}{v:,.2f} U"


def fmt_notional(val: float | str | None) -> str:
    try:
        v = abs(float(val or 0.0))
    except (TypeError, ValueError):
        return "0 U"
    if v >= 10000:
        return f"{v / 10000:.2f}万 U"
    return f"{v:,.2f} U"


def fmt_price(val: float | str | None) -> str:
    try:
        v = float(val or 0.0)
    except (TypeError, ValueError):
        return str(val or "-")
    if v >= 1000:
        return f"{v:,.2f}"
    if v >= 1:
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    return f"{v:.6f}".rstrip("0").rstrip(".")


class BinanceCopyTradeClient:
    """带速率限制退避、代理与自定义反代支持的币安跟单公开接口客户端。"""

    def __init__(self) -> None:
        base = os.getenv("BINANCE_BASE_URL", "https://www.binance.com").strip().rstrip("/")
        self.base_url = base or "https://www.binance.com"
        self.proxy_token = os.getenv("BINANCE_PROXY_TOKEN", "").strip()

        self.session = requests.Session()
        explicit_proxy = os.getenv("BINANCE_PROXY", "").strip()
        if explicit_proxy:
            self.session.proxies.update({"http": explicit_proxy, "https": explicit_proxy})

    def _headers(self, pid: str, is_post: bool = False) -> dict[str, str]:
        headers = {
            "User-Agent": UA,
            "Accept": "application/json",
            "Origin": "https://www.binance.com",
            "Referer": f"https://www.binance.com/zh-CN/copy-trading/lead-details/{pid}",
        }
        if is_post:
            headers["Content-Type"] = "application/json"
            headers["clienttype"] = "web"
        if self.proxy_token:
            headers["X-Proxy-Token"] = self.proxy_token
        return headers

    def _request_json(
        self,
        method: str,
        path: str,
        pid: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        for attempt in range(2):
            resp = self.session.request(
                method=method,
                url=url,
                params=params,
                json=json_body,
                headers=self._headers(pid, is_post=(method.upper() == "POST")),
                timeout=15,
            )
            if resp.status_code in (451, 403):
                snippet = resp.text[:180].replace("\n", " ")
                raise RuntimeError(
                    f"HTTP {resp.status_code} 访问受限 ({url})。"
                    "GitHub Actions 官方美国机房直连币安会触发地区/WAF拦截，"
                    "请在仓库 Secrets 中配置 BINANCE_BASE_URL（如 Vercel 香港/新加坡反代）或 BINANCE_PROXY。响应摘要: "
                    f"{snippet}"
                )
            resp.raise_for_status()
            payload = resp.json()
            # 币安跟单接口突发限流码 11012005：退避 5 秒重试一次
            if payload.get("code") == "11012005" and attempt == 0:
                time.sleep(5)
                continue
            if payload.get("code") != "000000":
                raise RuntimeError(f"币安接口返回非 000000 ({path}): code={payload.get('code')} msg={payload.get('message')}")
            return payload
        raise RuntimeError(f"请求重试后仍失败: {url}")

    def fetch_detail(self, pid: str) -> dict[str, Any]:
        res = self._request_json(
            "GET",
            "/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/detail",
            pid=pid,
            params={"portfolioId": pid},
        )
        d = res.get("data") or {}
        return {
            "nickname": d.get("nickname") or "",
            "status": d.get("status") or "",
            "position_show": bool(d.get("positionShow", False)),
            "margin_balance": float(d.get("marginBalance") or 0.0),
            "aum_amount": float(d.get("aumAmount") or 0.0),
            "copier_count": d.get("currentCopyCount"),
        }

    def fetch_positions(self, pid: str) -> list[dict[str, Any]]:
        res = self._request_json(
            "GET",
            "/bapi/futures/v1/friendly/future/copy-trade/lead-data/positions",
            pid=pid,
            params={"portfolioId": pid},
        )
        items = []
        for raw in res.get("data") or []:
            sym = raw.get("symbol") or ""
            amt = float(raw.get("positionAmount") or 0.0)
            notional = float(raw.get("notionalValue") or 0.0)
            if not sym or (amt == 0.0 and notional == 0.0):
                continue
            items.append(
                {
                    "symbol": sym,
                    "side": raw.get("positionSide") or "",
                    "amount": str(raw.get("positionAmount") or "0"),
                    "entry": str(raw.get("entryPrice") or raw.get("breakEvenPrice") or "0"),
                    "mark": str(raw.get("markPrice") or "0"),
                    "notional": str(raw.get("notionalValue") or "0"),
                    "upnl": str(raw.get("unrealizedProfit") or "0"),
                    "leverage": str(raw.get("leverage") or ""),
                }
            )
        items.sort(key=lambda x: f"{x['symbol']}|{x['side']}")
        return items

    def fetch_orders(self, pid: str, lookback_hours: int = 168, max_pages: int = 3) -> list[dict[str, Any]]:
        now_ms = int(time.time() * 1000)
        start_ms = now_ms - lookback_hours * 3600 * 1000
        raw_list: list[dict[str, Any]] = []

        for page in range(1, max_pages + 1):
            res = self._request_json(
                "POST",
                "/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/order-history",
                pid=pid,
                json_body={
                    "portfolioId": pid,
                    "startTime": start_ms,
                    "endTime": now_ms,
                    "pageNumber": page,
                    "pageSize": 100,
                },
            )
            data = res.get("data") or {}
            chunk = data.get("list") or []
            total = int(data.get("total") or 0)
            raw_list.extend(chunk)
            if not chunk or total <= page * 100:
                break
            time.sleep(0.3)

        entries = []
        seen_keys: set[str] = set()
        for o in raw_list:
            sym = o.get("symbol") or ""
            if not sym:
                continue
            pos_side = (o.get("positionSide") or "").upper()
            side = (o.get("side") or "").upper()
            if pos_side == "LONG":
                action = "开多" if side == "BUY" else "平多"
            elif pos_side == "SHORT":
                action = "开空" if side == "SELL" else "平空"
            else:
                action = f"{pos_side}_{side}".strip("_") or "其他"

            order_time = int(o.get("orderTime") or o.get("orderUpdateTime") or 0)
            qty = float(o.get("executedQty") or 0.0)
            avg_price = float(o.get("avgPrice") or 0.0)
            pnl = float(o.get("totalPnl") or 0.0)
            key = f"{order_time}|{sym}|{action}|{o.get('avgPrice')}|{o.get('executedQty')}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            entries.append(
                {
                    "key": key,
                    "order_time": order_time,
                    "time_bj": bj_str(order_time),
                    "symbol": sym,
                    "action": action,
                    "position_side": pos_side,
                    "side": side,
                    "type": o.get("type") or "",
                    "qty": qty,
                    "avg_price": avg_price,
                    "notional": round(qty * avg_price, 2),
                    "fill_pnl": pnl,
                }
            )
        entries.sort(key=lambda x: x["order_time"])
        return entries

    def fetch_segments(self, pid: str, lookback_days: int = 30) -> list[dict[str, Any]]:
        now_ms = int(time.time() * 1000)
        start_ms = now_ms - lookback_days * 86400 * 1000
        res = self._request_json(
            "POST",
            "/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/position-history",
            pid=pid,
            json_body={
                "portfolioId": pid,
                "startTime": start_ms,
                "endTime": now_ms,
                "pageNumber": 1,
                "pageSize": 50,
            },
        )
        data = res.get("data") or {}
        segs = []
        for s in data.get("list") or []:
            sym = s.get("symbol") or ""
            if not sym:
                continue
            qty = float(s.get("maxOpenInterest") or 0.0)
            cost = float(s.get("avgCost") or 0.0)
            opened_ms = int(s.get("opened") or 0)
            closed_ms = int(s.get("closed") or 0)
            segs.append(
                {
                    "id": str(s.get("id")),
                    "symbol": sym,
                    "side": s.get("side") or "",  # Long / Short
                    "status": s.get("status") or "",
                    "opened_ms": opened_ms,
                    "closed_ms": closed_ms,
                    "opened_bj": bj_str(opened_ms),
                    "closed_bj": bj_str(closed_ms),
                    "avg_cost": cost,
                    "avg_close_price": float(s.get("avgClosePrice") or 0.0),
                    "closing_pnl": float(s.get("closingPnl") or 0.0),
                    "max_open_interest": qty,
                    "closed_volume": float(s.get("closedVolume") or 0.0),
                    "notional_approx": round(qty * cost, 2),
                    "leverage": str(s.get("leverage") or ""),
                    "roi": float(s.get("roi") or 0.0),
                }
            )
        segs.sort(key=lambda x: x["closed_ms"] or x["opened_ms"])
        return segs

    def fetch_spot_detail(self, pid: str) -> dict[str, Any]:
        res = self._request_json(
            "GET",
            "/bapi/futures/v1/friendly/future/spot-copy-trade/lead-portfolio/detail",
            pid=pid,
            params={"portfolioId": pid},
        )
        d = res.get("data") or {}
        return {
            "nickname": d.get("nickname") or "",
            "status": d.get("status") or "",
            "position_show": bool(d.get("positionShow", False)),
            "margin_balance": float(d.get("walletBalanceAmount") or 0.0),
            "aum_amount": float(d.get("aumAmount") or 0.0),
            "copier_count": d.get("currentCopyCount"),
            "num_of_holdings": int(d.get("numOfHoldings") or 0),
        }

    def fetch_spot_orders(self, pid: str, max_pages: int = 2) -> list[dict[str, Any]]:
        raw_list: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            res = self._request_json(
                "POST",
                "/bapi/futures/v1/friendly/future/spot-copy-trade/lead-portfolio/get-trade-history-by-page",
                pid=pid,
                json_body={"portfolioId": pid, "pageNumber": page, "pageSize": 50},
            )
            data = res.get("data") or {}
            chunk = data.get("list") or []
            total = int(data.get("total") or 0)
            raw_list.extend(chunk)
            if not chunk or total <= page * 50:
                break
            time.sleep(0.25)

        entries = []
        seen_keys: set[str] = set()
        for o in raw_list:
            sym = o.get("symbol") or ""
            if not sym:
                continue
            side = (o.get("side") or "").upper()
            action = "现货买入" if side == "BUY" else ("现货卖出" if side == "SELL" else side or "其他")
            order_time = int(o.get("time") or 0)
            qty = float(o.get("executed") or 0.0)
            avg_price = float(o.get("price") or 0.0)
            notional = float(o.get("totalAmount") or (qty * avg_price))
            key = f"{order_time}|{sym}|{action}|{o.get('price')}|{o.get('executed')}|{o.get('totalAmount')}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            entries.append(
                {
                    "key": key,
                    "order_time": order_time,
                    "time_bj": bj_str(order_time),
                    "symbol": sym,
                    "action": action,
                    "position_side": "SPOT",
                    "side": side,
                    "type": o.get("role") or "",
                    "qty": qty,
                    "avg_price": avg_price,
                    "notional": round(notional, 2),
                    "fill_pnl": 0.0,
                }
            )
        entries.sort(key=lambda x: x["order_time"])
        return entries

    def fetch_spot_coin_pref(self, pid: str) -> list[dict[str, Any]]:
        try:
            res = self._request_json(
                "GET",
                "/bapi/futures/v1/friendly/future/spot-copy-trade/lead-portfolio/coin-preference",
                pid=pid,
                params={"portfolioId": pid, "timeRange": "90D"},
            )
            return ((res.get("data") or {}).get("data") or [])[:5]
        except Exception:  # noqa: BLE001
            return []

    def fetch_square_posts(self, square_uid: str, pid: str = "") -> list[dict[str, Any]]:
        """拉取币安广场指定作者的最新 20 条动态（公开接口，无需登录）。"""
        if not square_uid:
            return []
        res = self._request_json(
            "GET",
            "/bapi/composite/v2/friendly/pgc/content/queryUserProfilePageContentsWithFilter",
            pid=pid or square_uid,
            params={"targetSquareUid": square_uid, "timeOffset": -1, "filterType": "ALL"},
        )
        contents = (res.get("data") or {}).get("contents") or []
        posts: list[dict[str, Any]] = []
        seen: set[str] = set()
        for c in contents:
            post_id = str(c.get("id") or "").strip()
            if not post_id or post_id in seen:
                continue
            seen.add(post_id)
            create_ms = int(c.get("createTime") or 0)
            title = (c.get("title") or "").strip()
            raw_body = (c.get("bodyTextOnly") or c.get("body") or "").strip()
            clean_body = " ".join(raw_body.split())
            # 过滤币安系统自动生成的晒单模板帖（避免每笔交易在交易记录和广场里重复刷屏）
            if not title and clean_body.startswith("我刚刚完成了一笔新交易"):
                continue
            images = c.get("imageList") or []
            web_link = c.get("webLink") or f"https://www.binance.com/zh-CN/square/post/{post_id}"
            posts.append(
                {
                    "id": post_id,
                    "create_ms": create_ms,
                    "time_bj": bj_str(create_ms),
                    "is_pinned": bool(c.get("isStickyToTop", False)),
                    "title": title,
                    "body": clean_body,
                    "image_count": len(images),
                    "web_link": web_link,
                }
            )
        posts.sort(key=lambda x: x["create_ms"])
        return posts


def diff_positions(prev_list: list[dict[str, Any]], cur_list: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """比对公开实盘持仓变化（忽略标记价格与未实现浮盈波动，仅比较币种+方向+持仓量）。"""
    prev_map = {f"{p['symbol']}|{p['side']}": p for p in prev_list}
    cur_map = {f"{p['symbol']}|{p['side']}": p for p in cur_list}

    opened = [v for k, v in cur_map.items() if k not in prev_map]
    closed = [v for k, v in prev_map.items() if k not in cur_map]
    changed = []
    for k, cur in cur_map.items():
        if k not in prev_map:
            continue
        prev = prev_map[k]
        amt_prev = round(float(prev.get("amount") or 0.0) * 1_000_000)
        amt_cur = round(float(cur.get("amount") or 0.0) * 1_000_000)
        if amt_prev != amt_cur:
            changed.append(
                {
                    "symbol": cur["symbol"],
                    "side": cur["side"],
                    "amount_before": prev.get("amount"),
                    "amount_after": cur.get("amount"),
                    "entry": cur.get("entry"),
                    "notional": cur.get("notional"),
                    "upnl": cur.get("upnl"),
                    "leverage": cur.get("leverage"),
                }
            )
    return {"opened": opened, "closed": closed, "changed": changed}


def aggregate_orders(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """将同币种、同动作的连续拆单聚合成易读摘要（避免一笔市价单拆成 6 条刷屏）。"""
    grouped: dict[str, dict[str, Any]] = {}
    order_seq: list[str] = []
    for o in orders:
        gk = f"{o['symbol']}|{o['action']}"
        if gk not in grouped:
            grouped[gk] = {
                "symbol": o["symbol"],
                "action": o["action"],
                "fills": 0,
                "total_qty": 0.0,
                "total_notional": 0.0,
                "total_pnl": 0.0,
                "first_time_bj": o["time_bj"],
                "last_time_bj": o["time_bj"],
                "last_order_time": o["order_time"],
            }
            order_seq.append(gk)
        g = grouped[gk]
        g["fills"] += 1
        g["total_qty"] += float(o["qty"])
        g["total_notional"] += float(o["notional"])
        g["total_pnl"] += float(o["fill_pnl"])
        g["last_time_bj"] = o["time_bj"]
        g["last_order_time"] = max(g["last_order_time"], o["order_time"])

    result = []
    for gk in order_seq:
        g = grouped[gk]
        avg_p = (g["total_notional"] / g["total_qty"]) if g["total_qty"] > 0 else 0.0
        g["weighted_avg_price"] = avg_p
        result.append(g)
    return result


def infer_open_positions(orders: list[dict[str, Any]], segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """当 positionShow=False 时，用最新已平仓时间戳之后的成交记录还原疑似未平仓头寸。"""
    last_closed_ms: dict[tuple[str, str], int] = {}
    for s in segments:
        if (s.get("status") or "").lower() == "all closed" and s.get("closed_ms"):
            pos_side = "LONG" if (s.get("side") or "").lower() == "long" else "SHORT"
            key = (s["symbol"], pos_side)
            last_closed_ms[key] = max(last_closed_ms.get(key, 0), int(s["closed_ms"]))

    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for o in orders:
        pos_side = o["position_side"]
        if pos_side not in ("LONG", "SHORT"):
            continue
        key = (o["symbol"], pos_side)
        cutoff = last_closed_ms.get(key, 0)
        if int(o["order_time"]) <= cutoff:
            continue

        b = buckets.setdefault(
            key,
            {
                "symbol": o["symbol"],
                "position_side": pos_side,
                "net_qty": 0.0,
                "open_qty_accum": 0.0,
                "open_cost_accum": 0.0,
                "first_bj": o["time_bj"],
                "last_bj": o["time_bj"],
            },
        )
        qty = float(o["qty"])
        is_open = (pos_side == "LONG" and o["side"] == "BUY") or (pos_side == "SHORT" and o["side"] == "SELL")
        if is_open:
            b["net_qty"] += qty
            b["open_qty_accum"] += qty
            b["open_cost_accum"] += qty * float(o["avg_price"])
        else:
            b["net_qty"] -= qty
        b["last_bj"] = o["time_bj"]

    inferred = []
    for b in buckets.values():
        if b["net_qty"] <= 1e-8:
            continue
        avg_entry = (b["open_cost_accum"] / b["open_qty_accum"]) if b["open_qty_accum"] > 0 else 0.0
        notional = b["net_qty"] * avg_entry
        if notional < 50.0:  # 过滤极小精度残差
            continue
        inferred.append(
            {
                "symbol": b["symbol"],
                "side": "做多(LONG)" if b["position_side"] == "LONG" else "做空(SHORT)",
                "net_qty": round(b["net_qty"], 6),
                "avg_entry": avg_entry,
                "notional": round(notional, 2),
                "last_bj": b["last_bj"],
            }
        )
    inferred.sort(key=lambda x: x["notional"], reverse=True)
    return inferred


def _strip_markdown(md_text: str) -> str:
    """将 Markdown 精简为适合 iPhone 锁屏弹窗阅读的纯文本，保留空行分段与 --- 分割线。"""
    import re

    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md_text)
    text = text.replace("**", "").replace("`", "")
    out_lines: list[str] = []
    prev_blank = True
    for raw_ln in text.splitlines():
        ln = raw_ln.lstrip("# ").strip()
        if not ln:
            if not prev_blank:
                out_lines.append("")
                prev_blank = True
            continue
        out_lines.append(ln)
        prev_blank = False
    return "\n".join(out_lines).strip()[:2000]


def _normalize_bark_endpoint(raw_url: str) -> str:
    """兼容用户直接粘贴的任意 Bark 地址格式（带默认后缀、末尾斜杠或纯 Key）。"""
    raw = raw_url.strip()
    if not raw.startswith(("http://", "https://")):
        return f"https://api.day.app/{raw.strip('/')}"
    parsed = urllib.parse.urlparse(raw)
    segs = [s for s in parsed.path.split("/") if s]
    if not segs:
        return raw.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}/{segs[0]}"


def send_notifications(
    title: str,
    markdown_body: str,
    is_urgent: bool = False,
    bark_link: str = "",
    bark_group: str = "实时交易记录",
) -> list[str]:
    """多渠道消息推送（PushPlus / Server酱 / 企业微信 / 钉钉 / iPhone Bark）。"""
    sent: list[str] = []

    pushplus_token = os.getenv("PUSHPLUS_TOKEN", "").strip()
    if pushplus_token:
        try:
            r = requests.post(
                "https://www.pushplus.plus/send",
                json={
                    "token": pushplus_token,
                    "title": title[:100],
                    "content": markdown_body,
                    "template": "markdown",
                },
                timeout=15,
            )
            r.raise_for_status()
            js = r.json()
            if js.get("code") == 200:
                sent.append("PushPlus(OK)")
            else:
                print(f"[WARN] PushPlus 返回非200 ({js.get('code')}): {js.get('msg')}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] PushPlus 推送失败: {exc}", flush=True)

    serverchan_key = os.getenv("SERVERCHAN_SENDKEY", "").strip()
    if serverchan_key:
        try:
            r = requests.post(
                f"https://sctapi.ftqq.com/{serverchan_key}.send",
                data={"title": title[:100], "desp": markdown_body},
                timeout=15,
            )
            r.raise_for_status()
            js = r.json()
            if js.get("code") == 0:
                sent.append("ServerChan(OK)")
            else:
                print(f"[WARN] Server酱 返回异常 ({js.get('code')}): {js.get('message')}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] Server酱 推送失败: {exc}", flush=True)

    wecom_url = os.getenv("WECOM_WEBHOOK_URL", "").strip()
    if wecom_url:
        try:
            r = requests.post(
                wecom_url,
                json={"msgtype": "markdown", "markdown": {"content": f"### {title}\n{markdown_body}"}},
                timeout=15,
            )
            r.raise_for_status()
            js = r.json()
            if js.get("errcode") == 0:
                sent.append("WeComWebhook(OK)")
            else:
                print(f"[WARN] 企业微信 Webhook 返回异常 ({js.get('errcode')}): {js.get('errmsg')}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] 企业微信 Webhook 推送失败: {exc}", flush=True)

    ding_url = os.getenv("DINGTALK_WEBHOOK_URL", "").strip()
    if ding_url:
        try:
            target_url = ding_url
            ding_secret = os.getenv("DINGTALK_SECRET", "").strip()
            if ding_secret:
                ts_ms = str(round(time.time() * 1000))
                str_to_sign = f"{ts_ms}\n{ding_secret}".encode("utf-8")
                hmac_code = hmac.new(ding_secret.encode("utf-8"), str_to_sign, digestmod=hashlib.sha256).digest()
                sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
                sep = "&" if "?" in target_url else "?"
                target_url = f"{target_url}{sep}timestamp={ts_ms}&sign={sign}"

            ding_kw = os.getenv("DINGTALK_KEYWORD", "").strip()
            kw_prefix = f"【{ding_kw}】" if ding_kw and ding_kw not in title and ding_kw not in markdown_body else ""
            r = requests.post(
                target_url,
                json={
                    "msgtype": "markdown",
                    "markdown": {
                        "title": f"{kw_prefix}{title}",
                        "text": f"### {kw_prefix}{title}\n\n{markdown_body}",
                    },
                },
                timeout=15,
            )
            r.raise_for_status()
            js = r.json()
            if js.get("errcode") == 0:
                sent.append("DingTalk(OK)")
            else:
                print(f"[WARN] 钉钉 Webhook 返回异常 ({js.get('errcode')}): {js.get('errmsg')}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] 钉钉 Webhook 推送失败: {exc}", flush=True)

    bark_raw = os.getenv("BARK_URL", "").strip()
    if bark_raw:
        try:
            bark_endpoint = _normalize_bark_endpoint(bark_raw)
            bark_level = os.getenv("BARK_LEVEL", "timeSensitive").strip() or "timeSensitive"
            payload: dict[str, Any] = {
                "title": title[:100],
                "body": _strip_markdown(markdown_body),
                "group": bark_group or "实时交易记录",
                "level": bark_level,
            }
            if is_urgent and os.getenv("BARK_CALL", "").strip() == "1":
                payload["call"] = "1"
            r = requests.post(bark_endpoint, json=payload, timeout=15)
            r.raise_for_status()
            js = r.json()
            if js.get("code") == 200:
                sent.append("Bark(OK)")
            else:
                print(f"[WARN] Bark 返回非200 ({js.get('code')}): {js.get('message')}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] Bark 推送失败: {exc}", flush=True)

    return sent


def _infer_typical_leverage(symbol: str, segments: list[dict[str, Any]]) -> tuple[float | None, str]:
    """从该交易员历史平仓记录中推断该币种常用杠杆（优先同币种最近一次，否则取全部历史中位数）。"""
    same_sym = [
        float(s["leverage"])
        for s in segments
        if s.get("symbol") == symbol and str(s.get("leverage") or "").replace(".", "", 1).isdigit() and float(s["leverage"]) > 0
    ]
    if same_sym:
        return same_sym[-1], f"同币历史{same_sym[-1]:g}x"
    all_levs = sorted(
        float(s["leverage"])
        for s in segments
        if str(s.get("leverage") or "").replace(".", "", 1).isdigit() and float(s["leverage"]) > 0
    )
    if all_levs:
        med = all_levs[len(all_levs) // 2]
        return med, f"历史中位{med:g}x"
    return None, ""


def _fmt_pos_ratio(
    notional: float | str | None,
    margin_balance: float | str | None,
    est_leverage: float | None = None,
    lev_tag: str = "",
) -> str:
    """格式化等效总杠杆与估算保证金占比（如 '总杠杆 1.34x｜保证金占比约 26.8%(按同币历史5x)'）。"""
    try:
        n = abs(float(notional or 0.0))
        m = float(margin_balance or 0.0)
    except (TypeError, ValueError):
        return ""
    if m <= 0 or n <= 0:
        return ""
    ratio = n / m
    parts = [f"总杠杆 {ratio:.2f}x"]
    if est_leverage and est_leverage > 0:
        eff_lev = est_leverage
        tag = f"按{lev_tag}" if lev_tag else f"按{est_leverage:g}x"
        if eff_lev <= ratio:
            # 历史杠杆不足以支撑当前总仓位（说明本次调高了杠杆），自动向上取最小可行标准杠杆
            for cand in (5.0, 10.0, 20.0, 25.0, 50.0, 75.0, 100.0):
                if cand > ratio:
                    eff_lev = cand
                    tag = f"按≥{cand:g}x估算"
                    break
        est_margin = n / eff_lev
        margin_pct = est_margin / m * 100.0
        parts.append(f"保证金约 {fmt_notional(est_margin)} / 占总资金 {margin_pct:.1f}%({tag})")
    return "｜".join(parts)


def _fmt_ratio_short(notional: float | str | None, margin_balance: float | str | None) -> str:
    """用于标题的简短仓位倍率（如 '0.55x' 或 '3.5x'）。"""
    try:
        n = abs(float(notional or 0.0))
        m = float(margin_balance or 0.0)
    except (TypeError, ValueError):
        return ""
    if m <= 0 or n <= 0:
        return ""
    ratio = n / m
    return f"{ratio:.1f}x" if ratio >= 10 else f"{ratio:.2f}x"


def _short_tier(trader_key: str) -> str:
    """将级别简化为紧凑格式（如 '🥈B级' -> '🥈B'）。"""
    tier = TRADERS.get(trader_key, {}).get("tier", "")
    return tier.rstrip("级") if tier else ""


def build_trade_report(
    now_str: str,
    snapshots: list[dict[str, Any]],
    force_notify: bool,
) -> tuple[bool, str, str, str]:
    """仅构建「实时交易记录」推送标题与正文（不含广场动态）。"""
    event_tags: list[str] = []
    event_snaps: list[dict[str, Any]] = []
    has_events = False
    primary_url = ""
    event_time_str = now_str[5:]  # MM-DD HH:MM:SS

    for snap in snapshots:
        if snap.get("error") or snap.get("baseline_init"):
            continue
        label = snap["label"]
        tier_s = _short_tier(snap["key"])
        t_label = f"{tier_s} {label}" if tier_s else label
        new_orders = snap["new_orders"]
        new_segs = snap["new_segments"]
        pos_diff = snap["pos_diff"]
        pos_changed = bool(pos_diff["opened"] or pos_diff["closed"] or pos_diff["changed"])

        if new_orders or new_segs or pos_changed:
            has_events = True
            event_snaps.append(snap)
            if not primary_url:
                primary_url = f"https://www.binance.com/zh-CN/copy-trading/lead-details/{snap['pid']}"
            if new_orders:
                agg = aggregate_orders(new_orders)
                top = agg[-1]
                if top.get("last_time_bj"):
                    event_time_str = top["last_time_bj"][5:]
                event_tags.append(f"{t_label}:{top['action']}{top['symbol']}")
            elif new_segs:
                s = new_segs[-1]
                if s.get("closed_bj"):
                    event_time_str = s["closed_bj"][5:]
                event_tags.append(f"{t_label}:平仓{s['symbol']}")
            else:
                if pos_diff["opened"]:
                    p = pos_diff["opened"][-1]
                    side_ch = "多" if p.get("side") == "LONG" else ("空" if p.get("side") == "SHORT" else "")
                    event_tags.append(f"{t_label}:新开{side_ch}{p['symbol']}")
                elif pos_diff["closed"]:
                    p = pos_diff["closed"][-1]
                    side_ch = "多" if p.get("side") == "LONG" else ("空" if p.get("side") == "SHORT" else "")
                    event_tags.append(f"{t_label}:平{side_ch}{p['symbol']}")
                elif pos_diff["changed"]:
                    p = pos_diff["changed"][-1]
                    b_amt = abs(float(p.get("amount_before") or 0.0))
                    a_amt = abs(float(p.get("amount_after") or 0.0))
                    verb = "加仓" if a_amt > b_amt else "减仓"
                    event_tags.append(f"{t_label}:{verb}{p['symbol']}")
                else:
                    event_tags.append(f"{t_label}:持仓变动")

    if has_events:
        title = f"{' / '.join(event_tags[:3])} 时间 {event_time_str}"
    elif force_notify:
        title = f"实时交易记录 时间 {now_str[5:]}"
    else:
        title = f"实时交易记录·巡检无新动作 时间 {now_str[5:]}"

    md: list[str] = [f"## 🦅 实时交易记录（北京时间 `{now_str}`）"]

    # 发生真实交易异动时仅展示有异动的当前带单员；强制查盘或无异动日志打印时展示全部带单员
    target_snaps = event_snaps if (has_events and not force_notify) else snapshots

    for idx, snap in enumerate(target_snaps):
        label = snap["label"]
        pid = snap["pid"]
        mode = snap.get("mode", "futures")
        link = (
            f"https://www.binance.com/zh-CN/copy-trading/lead-details/{pid}?isSpot=true"
            if mode == "spot"
            else f"https://www.binance.com/zh-CN/copy-trading/lead-details/{pid}"
        )
        mode_tag = "现货带单" if mode == "spot" else "合约带单"
        md.append("")
        if idx > 0:
            md.append("---")
            md.append("")
        if snap.get("error"):
            md.append(f"### ⚠️ {label}（{mode_tag}·抓取异常）")
            md.append(f"- 错误详情：`{snap['error']}`")
            continue

        detail = snap["detail"]
        tier = TRADERS.get(snap["key"], {}).get("tier", "")
        tier_badge = f"【{tier}】" if tier else ""
        vis_txt = "🟢 公开持仓" if detail["position_show"] else "🔒 隐藏持仓(成交追踪)"
        md.append(f"### 👤 [{label}]({link}){tier_badge}（{mode_tag}｜{vis_txt}）")
        bal_label = "带单余额" if mode == "spot" else "带单保证金"
        md.append(
            f"- **{bal_label}**：`{fmt_notional(detail['margin_balance'])}` ｜ "
            f"**跟单总规模(AUM)**：`{fmt_notional(detail['aum_amount'])}`"
        )

        if snap.get("baseline_init"):
            md.append(
                f"- ℹ️ *首次运行初始化基线（已记录最近 {len(snap['orders'])} 笔成交、"
                f"{len(snap['segments'])} 段历史仓位，下次轮询起推送增量异动）*"
            )

        # 0. 本次公开持仓实时变动明细（公开持仓接口比成交记录快 1~2 分钟，明确标出具体哪个币新开/平仓/加减仓）
        pos_diff = snap.get("pos_diff") or {"opened": [], "closed": [], "changed": []}
        margin_bal = float(detail.get("margin_balance") or 0.0)
        if not snap.get("baseline_init") and (pos_diff["opened"] or pos_diff["closed"] or pos_diff["changed"]):
            md.append("")
            md.append("- ⚡ **本次公开持仓实时变动**：")
            for p in pos_diff["opened"]:
                side_cn = "开多" if p.get("side") == "LONG" else ("开空" if p.get("side") == "SHORT" else p.get("side", ""))
                icon = "🟢" if p.get("side") == "LONG" else "🔴"
                p_lev = float(p["leverage"]) if str(p.get("leverage") or "").replace(".", "", 1).isdigit() else None
                p_ratio = _fmt_pos_ratio(p.get("notional"), margin_bal, p_lev, f"实盘{p['leverage']}x" if p_lev else "")
                p_ratio_part = f"（{p_ratio}）" if p_ratio else ""
                md.append(
                    f"  - {icon} **新{side_cn} `{p['symbol']}` {p['leverage']}x** ｜ 数量 `{p['amount']}` ｜ "
                    f"开仓价 `{fmt_price(p['entry'])}` ｜ 仓位 **`{fmt_notional(p['notional'])}`**{p_ratio_part}"
                )
            for p in pos_diff["changed"]:
                b_amt = abs(float(p.get("amount_before") or 0.0))
                a_amt = abs(float(p.get("amount_after") or 0.0))
                verb = "加仓" if a_amt > b_amt else "减仓"
                icon = "📈" if a_amt > b_amt else "📉"
                side_cn = "多单" if p.get("side") == "LONG" else ("空单" if p.get("side") == "SHORT" else p.get("side", ""))
                md.append(
                    f"  - {icon} **{verb} `{p['symbol']}` {side_cn} {p['leverage']}x** ｜ "
                    f"数量 `{p['amount_before']}` → `{p['amount_after']}` ｜ 均价 `{fmt_price(p['entry'])}` ｜ "
                    f"现仓位 **`{fmt_notional(p['notional'])}`**"
                )
            for p in pos_diff["closed"]:
                side_cn = "多单" if p.get("side") == "LONG" else ("空单" if p.get("side") == "SHORT" else p.get("side", ""))
                md.append(
                    f"  - 🟡 **已平仓 `{p['symbol']}` {side_cn} {p['leverage']}x** ｜ 原数量 `{p['amount']}` ｜ "
                    f"原开仓价 `{fmt_price(p['entry'])}` ｜ 原仓位 `{fmt_notional(p['notional'])}`"
                )

        # 1. 本次增量新成交
        new_orders = snap["new_orders"]
        hist_segs = snap.get("segments") or []
        if new_orders:
            agg_list = aggregate_orders(new_orders)
            md.append("")
            md.append(f"- 🔥 **新增实时成交（共 {len(new_orders)} 笔拆单，聚合为 {len(agg_list)} 组动作）**：")
            for g in agg_list:
                icon = "🟢" if ("开多" in g["action"] or "买入" in g["action"]) else ("🔴" if ("开空" in g["action"] or "卖出" in g["action"]) else "🟡")
                pnl_part = f" ｜ 已实现盈亏 `{fmt_u(g['total_pnl'])}`" if abs(g["total_pnl"]) > 1e-6 else ""
                # 优先使用实盘公开持仓的精确杠杆，其次再按历史常用杠杆估算
                live_pos = next(
                    (
                        p
                        for p in (snap.get("positions") or [])
                        if p.get("symbol") == g["symbol"]
                        and str(p.get("leverage") or "").replace(".", "", 1).isdigit()
                        and float(p.get("leverage") or 0) > 0
                    ),
                    None,
                )
                if live_pos:
                    est_lev = float(live_pos["leverage"])
                    lev_tag = f"实盘{live_pos['leverage']}x"
                else:
                    est_lev, lev_tag = _infer_typical_leverage(g["symbol"], hist_segs)
                ratio_txt = _fmt_pos_ratio(g["total_notional"], margin_bal, est_lev, lev_tag)
                ratio_part = f"，{ratio_txt}" if ratio_txt else ""
                md.append(
                    f"  - {icon} **{g['action']} `{g['symbol']}`** ｜ 均价 `{fmt_price(g['weighted_avg_price'])}` ｜ "
                    f"数量 `{g['total_qty']:g}`（仓位 **`{fmt_notional(g['total_notional'])}`**{ratio_part}，{g['fills']} 笔）"
                    f"{pnl_part} ｜ `{g['last_time_bj']}`"
                )
                meta_cfg = TRADERS.get(snap["key"], {})
                tp_pct = meta_cfg.get("tp_pct")
                sl_pct = meta_cfg.get("sl_pct")
                avg_p = float(g.get("weighted_avg_price") or 0.0)
                if tp_pct and sl_pct and avg_p > 0 and g["action"] in ("开多", "开空"):
                    if g["action"] == "开多":
                        tp_p = avg_p * (1.0 + tp_pct)
                        sl_p = avg_p * (1.0 - sl_pct)
                    else:
                        tp_p = avg_p * (1.0 - tp_pct)
                        sl_p = avg_p * (1.0 + sl_pct)
                    md.append(
                        f"    - 🎯 **3x参考挂单**：止盈 `+{tp_pct*100:.1f}%` → **`{fmt_price(tp_p)}`** ｜ "
                        f"硬止损 `-{sl_pct*100:.1f}%` → **`{fmt_price(sl_p)}`**（带单员平仓或满72h同步离场）"
                    )

        # 2. 本次新增已平仓结算段（仅合约）
        new_segs = snap["new_segments"]
        if new_segs:
            md.append("")
            md.append(f"- 🏁 **新增完整平仓结算（{len(new_segs)} 段）**：")
            for s in new_segs:
                side_cn = "做多" if s["side"].lower() == "long" else "做空"
                pnl_icon = "✅" if s["closing_pnl"] >= 0 else "❌"
                s_lev = float(s["leverage"]) if str(s.get("leverage") or "").replace(".", "", 1).isdigit() else None
                s_ratio = _fmt_pos_ratio(s.get("notional_approx"), margin_bal, s_lev, f"实盘{s['leverage']}x" if s_lev else "")
                notional_txt = f" ｜ 仓位 `{fmt_notional(s['notional_approx'])}`（{s_ratio}）" if s.get("notional_approx") else ""
                md.append(
                    f"  - {pnl_icon} **`{s['symbol']}` {side_cn} {s['leverage']}x**{notional_txt} ｜ "
                    f"开仓 `{fmt_price(s['avg_cost'])}` → 平仓 `{fmt_price(s['avg_close_price'])}` ｜ "
                    f"盈亏 **`{fmt_u(s['closing_pnl'])}`** (`{s['roi'] * 100:+.2f}%`) ｜ `{s['closed_bj']}`"
                )

        # 3. 持仓/资产偏好快照
        md.append("")
        if mode == "spot":
            holdings_cnt = detail.get("num_of_holdings", 0)
            prefs = snap.get("coin_pref") or []
            pref_str = " / ".join(f"{c['asset']} {float(c['volume']):.1f}%" for c in prefs[:4])
            if pref_str:
                md.append(f"- 🪙 **现货持仓概况**：共持有 `{holdings_cnt}` 个币种 ｜ 近90天偏好：`{pref_str}`")
            else:
                md.append(f"- 🪙 **现货持仓概况**：共持有 `{holdings_cnt}` 个币种")
        elif detail["position_show"] and snap["positions"]:
            total_notional = sum(abs(float(p.get("notional") or 0.0)) for p in snap["positions"])
            tot_ratio = _fmt_pos_ratio(total_notional, margin_bal)
            tot_suffix = f"（{tot_ratio}）" if tot_ratio else ""
            md.append(f"- 📌 **当前公开实盘持仓（{len(snap['positions'])} 个，总仓位 `{fmt_notional(total_notional)}`{tot_suffix}）**：")
            for p in snap["positions"]:
                p_lev = float(p["leverage"]) if str(p.get("leverage") or "").replace(".", "", 1).isdigit() else None
                p_ratio = _fmt_pos_ratio(p.get("notional"), margin_bal, p_lev, f"实盘{p['leverage']}x" if p_lev else "")
                p_ratio_part = f"（{p_ratio}）" if p_ratio else ""
                md.append(
                    f"  - `{p['symbol']}` {p['side']} {p['leverage']}x ｜ 数量 `{p['amount']}` ｜ "
                    f"开仓价 `{fmt_price(p['entry'])}` ｜ 仓位 **`{fmt_notional(p['notional'])}`**{p_ratio_part} ｜ 浮盈 `{fmt_u(p['upnl'])}`"
                )
        else:
            inferred = snap["inferred_positions"]
            if inferred:
                total_notional = sum(abs(float(ip.get("notional") or 0.0)) for ip in inferred)
                tot_ratio = _fmt_pos_ratio(total_notional, margin_bal)
                tot_suffix = f"（{tot_ratio}）" if tot_ratio else ""
                md.append(f"- 🧭 **当前在途仓位（推算 {len(inferred)} 个，合计 `{fmt_notional(total_notional)}`{tot_suffix}）**：")
                for ip in inferred:
                    est_lev, lev_tag = _infer_typical_leverage(ip["symbol"], hist_segs)
                    ip_ratio = _fmt_pos_ratio(ip.get("notional"), margin_bal, est_lev, lev_tag)
                    ip_ratio_part = f"（{ip_ratio}）" if ip_ratio else ""
                    md.append(
                        f"  - **`{ip['symbol']}` {ip['side']}** ｜ 净数量 `{ip['net_qty']:g}` ｜ "
                        f"推算均价 `{fmt_price(ip['avg_entry'])}` ｜ 仓位 **`{fmt_notional(ip['notional'])}`**{ip_ratio_part} "
                        f"（最近动作 `{ip['last_bj']}`）"
                    )
            else:
                md.append("- 💤 **当前在途持仓**：`0 U`（暂无公开持仓，且近 7 天成交均已平仓，疑似空仓观望）")

        # 4. 最近历史参考
        if not new_orders and snap["orders"]:
            recent_agg = aggregate_orders(snap["orders"][-15:])[-3:]
            md.append("")
            md.append("- 🕒 **最近成交回顾**：")
            for g in reversed(recent_agg):
                pnl_part = f" (盈亏 `{fmt_u(g['total_pnl'])}`)" if abs(g["total_pnl"]) > 1e-6 else ""
                r_short = _fmt_ratio_short(g["total_notional"], margin_bal)
                r_part = f"/{r_short}" if r_short else ""
                md.append(
                    f"  - `{g['last_time_bj']}` {g['action']} `{g['symbol']}` @ `{fmt_price(g['weighted_avg_price'])}` "
                    f"｜ 仓位 `{fmt_notional(g['total_notional'])}{r_part}`{pnl_part}"
                )

        if not new_segs and snap["segments"]:
            last_s = snap["segments"][-1]
            side_cn = "做多" if last_s["side"].lower() == "long" else "做空"
            md.append("")
            md.append(
                f"- 📊 **最近一笔结清仓位**：`{last_s['closed_bj']}` `{last_s['symbol']}` {side_cn} {last_s['leverage']}x "
                f"｜ `{fmt_price(last_s['avg_cost'])}` → `{fmt_price(last_s['avg_close_price'])}` "
                f"｜ 盈亏 **`{fmt_u(last_s['closing_pnl'])}`** (`{last_s['roi'] * 100:+.2f}%`)"
            )

    return has_events, title, "\n".join(md), primary_url


def build_square_report(
    now_str: str,
    snapshots: list[dict[str, Any]],
    force_notify: bool,
) -> tuple[bool, str, str, str]:
    """仅构建「广场发言记录」推送标题与正文（不含交易持仓）。"""
    event_tags: list[str] = []
    has_events = False
    primary_url = ""

    event_time_str = now_str[5:]
    for snap in snapshots:
        if snap.get("error"):
            continue
        new_posts = snap.get("new_posts") or []
        if new_posts:
            has_events = True
            tier_s = _short_tier(snap["key"])
            t_label = f"{tier_s} {snap['label']}" if tier_s else snap["label"]
            if new_posts[-1].get("time_bj"):
                event_time_str = new_posts[-1]["time_bj"][5:]
            event_tags.append(f"{t_label}:{len(new_posts)}条新帖")
            if not primary_url:
                primary_url = new_posts[-1]["web_link"]

    if has_events:
        title = f"{' / '.join(event_tags[:3])} 时间 {event_time_str}"
    elif force_notify:
        title = f"广场发言记录 时间 {now_str[5:]}"
    else:
        title = f"广场发言记录·巡检无新帖 时间 {now_str[5:]}"

    md: list[str] = [f"## 💬 广场发言记录（北京时间 `{now_str}`）"]

    # 发生真实新帖事件时仅展示发了新帖的博主；强制查盘时展示全部博主最新动态
    target_snaps = [s for s in snapshots if s.get("new_posts")] if (has_events and not force_notify) else snapshots

    for idx, snap in enumerate(target_snaps):
        label = snap["label"]
        uname = TRADERS.get(snap["key"], {}).get("square_username", "")
        profile_link = f"https://www.binance.com/zh-CN/square/profile/{uname}" if uname else "https://www.binance.com/zh-CN/square"
        md.append("")
        if idx > 0:
            md.append("---")
            md.append("")
        if snap.get("error"):
            md.append(f"### ⚠️ {label}（抓取异常）")
            md.append(f"- 错误详情：`{snap['error']}`")
            continue

        tier = TRADERS.get(snap["key"], {}).get("tier", "")
        tier_badge = f"【{tier}】" if tier else ""
        md.append(f"### 👤 [{label}]({profile_link}){tier_badge}")
        new_posts = snap.get("new_posts") or []
        if new_posts:
            md.append(f"- 🔥 **新增发帖（{len(new_posts)} 条）**：")
            for post in new_posts:
                img_tag = f" [含{post['image_count']}图]" if post["image_count"] > 0 else ""
                snippet = f"{post['title']} — {post['body']}" if post["title"] else post["body"]
                snippet = (snippet[:320] + "...") if len(snippet) > 320 else snippet
                md.append(f"  - 📢 `{post['time_bj']}`{img_tag}：{snippet}（[查看原帖]({post['web_link']})）")
        elif snap.get("posts"):
            non_pinned = [p for p in snap["posts"] if not p.get("is_pinned")]
            recent_posts = (non_pinned or snap["posts"])[-2:]
            for post in reversed(recent_posts):
                img_tag = f" [含{post['image_count']}图]" if post["image_count"] > 0 else ""
                snippet = f"{post['title']} — {post['body']}" if post["title"] else post["body"]
                snippet = (snippet[:160] + "...") if len(snippet) > 160 else snippet
                md.append(f"- 🕒 `{post['time_bj']}`{img_tag}：{snippet}（[原帖]({post['web_link']})）")
        else:
            md.append("- 暂无广场发言记录")

    return has_events, title, "\n".join(md), primary_url


def load_state(state_path: Path) -> dict[str, Any]:
    if not state_path.exists():
        return {"traders": {}}
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] 读取历史状态文件失败，将重新初始化 ({exc})", flush=True)
        return {"traders": {}}


def save_state(state_path: Path, state: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def run_once(
    trader_keys: list[str],
    state_path: Path,
    notify: bool = False,
    force_notify: bool = False,
    dry_run: bool = False,
) -> int:
    client = BinanceCopyTradeClient()
    state = load_state(state_path)
    traders_state = state.setdefault("traders", {})
    now_str = bj_now().strftime("%Y-%m-%d %H:%M:%S")

    snapshots: list[dict[str, Any]] = []
    any_fetch_error = False

    for tk in trader_keys:
        meta = TRADERS[tk]
        pid = meta["pid"]
        label = meta["label"]
        mode = meta.get("mode", "futures")
        coin_pref: list[dict[str, Any]] = []
        try:
            if mode == "spot":
                detail = client.fetch_spot_detail(pid)
                positions = []
                orders = client.fetch_spot_orders(pid, max_pages=2)
                segments = []
                coin_pref = client.fetch_spot_coin_pref(pid)
            else:
                detail = client.fetch_detail(pid)
                positions = client.fetch_positions(pid)
                orders = client.fetch_orders(pid, lookback_hours=168, max_pages=3)
                segments = client.fetch_segments(pid, lookback_days=30)
        except Exception as exc:  # noqa: BLE001
            any_fetch_error = True
            print(f"[ERROR] {label} ({pid}) 抓取失败: {exc}", flush=True)
            snapshots.append({"key": tk, "label": label, "pid": pid, "mode": mode, "error": str(exc)})
            continue

        inferred = [] if mode == "spot" else infer_open_positions(orders, segments)

        # 独立抓取币安广场帖子（容错隔离：广场接口偶发抖动不影响带单监控主流程）
        square_uid = meta.get("square_uid", "")
        posts: list[dict[str, Any]] = []
        if square_uid:
            try:
                posts = client.fetch_square_posts(square_uid, pid=pid)
            except Exception as exc:  # noqa: BLE001
                print(f"[WARN] {label} 币安广场帖子抓取失败（跳过本轮广场检测）: {exc}", flush=True)

        prev = traders_state.get(tk)

        now_ms = int(time.time() * 1000)
        now_sec = now_ms // 1000
        fresh_cutoff_ms = now_ms - 24 * 3600 * 1000
        cooldown_sec = int(os.getenv("ALERT_COOLDOWN_SEC", "600") or "600")
        prev_cooldowns: dict[str, int] = {
            k: int(v)
            for k, v in ((prev.get("alert_cooldowns") if prev else None) or {}).items()
            if now_sec - int(v) < 86400
        }
        updated_cooldowns = dict(prev_cooldowns)

        if prev is None:
            baseline_init = True
            new_orders: list[dict[str, Any]] = []
            new_segments: list[dict[str, Any]] = []
            pos_diff = {"opened": [], "closed": [], "changed": []}
        else:
            baseline_init = False
            prev_order_keys = set(prev.get("order_keys") or [])
            prev_seg_ids = set(prev.get("segment_ids") or [])
            prev_positions = prev.get("positions") or []

            raw_new_orders = [
                o for o in orders
                if o["key"] not in prev_order_keys and int(o.get("order_time") or 0) >= fresh_cutoff_ms
            ]
            # 同币种同方向动作（如连续分批平多/平空/网格加仓）在冷却窗口内只推首次，避免拆单刷屏轰炸
            new_orders = []
            suppressed_order_cnt = 0
            triggered_order_keys: set[str] = set()
            for o in raw_new_orders:
                ck = f"ord|{o['symbol']}|{o['action']}"
                if ck in triggered_order_keys or (now_sec - prev_cooldowns.get(ck, 0) >= cooldown_sec):
                    new_orders.append(o)
                    triggered_order_keys.add(ck)
                else:
                    suppressed_order_cnt += 1
            for ck in triggered_order_keys:
                updated_cooldowns[ck] = now_sec
            if suppressed_order_cnt:
                print(
                    f"[THROTTLE] {label} 冷却窗口({cooldown_sec}s)内合并静默了 {suppressed_order_cnt} 笔连续同向拆单。",
                    flush=True,
                )

            new_segments = [
                s for s in segments
                if s["id"] not in prev_seg_ids and int(s.get("closed_ms") or 0) >= fresh_cutoff_ms
            ]
            raw_pos_diff = diff_positions(prev_positions, positions)
            # 公开持仓的连续加减仓同样走冷却防刷屏；全新开仓(opened)与彻底清仓(closed)永不静默
            filtered_changed = []
            for p in raw_pos_diff["changed"]:
                b_amt = abs(float(p.get("amount_before") or 0.0))
                a_amt = abs(float(p.get("amount_after") or 0.0))
                verb = "add" if a_amt > b_amt else "reduce"
                ck = f"pos|{p['symbol']}|{p.get('side', '')}|{verb}"
                if now_sec - prev_cooldowns.get(ck, 0) >= cooldown_sec:
                    filtered_changed.append(p)
                    updated_cooldowns[ck] = now_sec
            pos_diff = {
                "opened": raw_pos_diff["opened"],
                "closed": raw_pos_diff["closed"],
                "changed": filtered_changed,
            }

        # 广场帖子双重防误报：
        # 1. 首次建基线不推送；
        # 2. 必须同时满足：未推送过 + 发布时间严格晚于历史最新水位线(防止博主删帖导致第21条旧帖顶进前20) + 24小时内发布
        cur_max_post_ms = max((int(p.get("create_ms") or 0) for p in posts), default=0)
        prev_last_post_ms = int(prev.get("last_post_ms") or 0) if prev else 0
        if prev is None or "post_ids" not in prev:
            new_posts: list[dict[str, Any]] = []
        else:
            prev_post_ids = set(prev.get("post_ids") or [])
            new_posts = [
                p for p in posts
                if p["id"] not in prev_post_ids
                and int(p.get("create_ms") or 0) > prev_last_post_ms
                and int(p.get("create_ms") or 0) >= fresh_cutoff_ms
            ]

        # 更新并裁剪状态集合，防止缓存无限膨胀
        merged_order_keys = list(dict.fromkeys((prev.get("order_keys") if prev else []) or []))
        for o in orders:
            if o["key"] not in merged_order_keys:
                merged_order_keys.append(o["key"])
        merged_seg_ids = list(dict.fromkeys((prev.get("segment_ids") if prev else []) or []))
        for s in segments:
            if s["id"] not in merged_seg_ids:
                merged_seg_ids.append(s["id"])
        merged_post_ids = list(dict.fromkeys((prev.get("post_ids") if prev else []) or []))
        for p in posts:
            if p["id"] not in merged_post_ids:
                merged_post_ids.append(p["id"])

        traders_state[tk] = {
            "updated_at_bj": now_str,
            "positions": positions,
            "order_keys": merged_order_keys[-600:],
            "segment_ids": merged_seg_ids[-300:],
            "post_ids": merged_post_ids[-200:],
            "last_post_ms": max(prev_last_post_ms, cur_max_post_ms),
            "alert_cooldowns": updated_cooldowns,
        }

        snapshots.append(
            {
                "key": tk,
                "label": label,
                "pid": pid,
                "mode": mode,
                "detail": detail,
                "positions": positions,
                "orders": orders,
                "segments": segments,
                "posts": posts,
                "coin_pref": coin_pref,
                "inferred_positions": inferred,
                "baseline_init": baseline_init,
                "new_orders": new_orders,
                "new_segments": new_segments,
                "new_posts": new_posts,
                "pos_diff": pos_diff,
            }
        )

    state["last_run_bj"] = now_str
    if not dry_run and not all(s.get("error") for s in snapshots):
        save_state(state_path, state)

    has_trade_events, trade_title, trade_md, trade_url = build_trade_report(now_str, snapshots, force_notify=force_notify)
    has_square_events, square_title, square_md, square_url = build_square_report(now_str, snapshots, force_notify=force_notify)

    print(f"\n{trade_title}\n{'=' * 72}\n{trade_md}\n{'=' * 72}", flush=True)
    print(f"\n{square_title}\n{'=' * 72}\n{square_md}\n{'=' * 72}", flush=True)

    summary_path = os.getenv("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        try:
            with Path(summary_path).open("a", encoding="utf-8") as f:
                f.write(trade_md + "\n\n" + square_md + "\n")
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] 写入 GITHUB_STEP_SUMMARY 失败: {exc}", flush=True)

    if notify or force_notify:
        pushed_any = False
        if has_trade_events and not force_notify:
            # 监控到交易异动时，按当前有异动的带单员逐人单独推送，不附带其他无动作带单员
            active_trade_snaps = [
                s
                for s in snapshots
                if not s.get("error")
                and not s.get("baseline_init")
                and (
                    s.get("new_orders")
                    or s.get("new_segments")
                    or bool(
                        (s.get("pos_diff") or {}).get("opened")
                        or (s.get("pos_diff") or {}).get("closed")
                        or (s.get("pos_diff") or {}).get("changed")
                    )
                )
            ]
            for s in active_trade_snaps:
                pushed_any = True
                _, one_title, one_md, one_url = build_trade_report(now_str, [s], force_notify=False)
                channels = send_notifications(
                    one_title,
                    one_md,
                    is_urgent=True,
                    bark_link=one_url,
                    bark_group="实时交易记录",
                )
                if channels:
                    print(f"[NOTIFY-交易:{s['label']}] 推送成功: {', '.join(channels)}", flush=True)
                else:
                    print(f"[NOTIFY-交易:{s['label']}] 未检测到推送渠道环境变量。", flush=True)
        elif force_notify:
            pushed_any = True
            channels = send_notifications(
                trade_title,
                trade_md,
                is_urgent=has_trade_events,
                bark_link=trade_url,
                bark_group="实时交易记录",
            )
            if channels:
                print(f"[NOTIFY-交易] 推送成功: {', '.join(channels)}", flush=True)
            else:
                print("[NOTIFY-交易] 未检测到推送渠道环境变量。", flush=True)

        if has_square_events or force_notify:
            pushed_any = True
            channels = send_notifications(
                square_title,
                square_md,
                is_urgent=has_square_events,
                bark_link=square_url,
                bark_group="广场发言记录",
            )
            if channels:
                print(f"[NOTIFY-广场] 推送成功: {', '.join(channels)}", flush=True)
            else:
                print("[NOTIFY-广场] 未检测到推送渠道环境变量。", flush=True)

        if not pushed_any:
            print("[NOTIFY] 本轮无新交易及新广场发言，静默跳过推送。", flush=True)

    # 如果所有交易员均因网络/451报错失败，返回非0退出码让 GitHub Actions 醒目提示失败原因
    if snapshots and all(s.get("error") for s in snapshots):
        return 1
    if any_fetch_error:
        print("[WARN] 部分交易员接口请求出现异常，请检查上方日志。", flush=True)
    return 0


def main() -> None:
    # 兼容 Windows 终端中文与 Emoji 输出，防止 cp936 编码报错
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    parser = argparse.ArgumentParser(description="币安带单多交易员实时监控")
    parser.add_argument(
        "--traders",
        type=str,
        default=DEFAULT_TRADERS_STR,
        help=f"要监控的交易员列表，逗号分隔（可选: {', '.join(TRADERS.keys())}）",
    )
    parser.add_argument(
        "--state-file",
        type=str,
        default=".monitor_state/copy_trade_state.json",
        help="去重状态持久化文件路径",
    )
    parser.add_argument("--notify", action="store_true", help="检测到新成交/平仓/持仓变化时发送推送")
    parser.add_argument("--force-notify", action="store_true", help="强制立即推送一次完整实时看板（用于测试绑定或手动查盘）")
    parser.add_argument("--dry-run", action="store_true", help="试运行模式，不写入状态文件")
    parser.add_argument("--watch", type=int, default=0, help="本地无限轮询间隔秒数（0 表示不无限循环）")
    parser.add_argument("--loops", type=int, default=1, help="单次启动执行的轮询次数（配合 GitHub Actions 突破 5 分钟 cron 限制，默认 1）")
    parser.add_argument("--interval", type=int, default=60, help="多次轮询之间的间隔秒数（默认 60 秒）")
    args = parser.parse_args()

    keys = [k.strip().lower() for k in args.traders.split(",") if k.strip()]
    invalid = [k for k in keys if k not in TRADERS]
    if invalid:
        parser.error(f"未知的交易员标识: {invalid}，支持: {list(TRADERS.keys())}")

    state_path = Path(args.state_file)
    if args.watch > 0:
        while True:
            try:
                run_once(
                    trader_keys=keys,
                    state_path=state_path,
                    notify=args.notify,
                    force_notify=args.force_notify,
                    dry_run=args.dry_run,
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[ERROR] 轮询异常: {exc}", flush=True)
            time.sleep(args.watch)

    loops = max(1, args.loops)
    last_code = 0
    for idx in range(1, loops + 1):
        if loops > 1:
            print(f"\n[LOOP {idx}/{loops}] 开始第 {idx} 轮巡检（北京时间 {bj_now().strftime('%H:%M:%S')}）...", flush=True)
        # 多轮循环中仅第一轮允许 force_notify，避免连续重复强推
        round_force = args.force_notify if idx == 1 else False
        try:
            last_code = run_once(
                trader_keys=keys,
                state_path=state_path,
                notify=args.notify,
                force_notify=round_force,
                dry_run=args.dry_run,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[ERROR] 第 {idx} 轮巡检异常: {exc}", flush=True)
            last_code = 1
        if idx < loops:
            time.sleep(max(1, args.interval))
    sys.exit(last_code)


if __name__ == "__main__":
    main()
