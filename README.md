# 熬鹰资本 & Btc星辰 币安带单监控（GitHub Actions 版）

自动监控币安合约带单员 **熬鹰资本 (`5075281354358777856`)** 与 **Btc星辰 (`4751838302089254401`)** 的实盘动作，支持在 **GitHub Actions** 上定时巡检并通过 **微信（PushPlus / Server酱 / 企业微信）或钉钉** 推送增量异动。

## 监控能力
1. **实时开平仓成交追踪（`order-history`）**：即使交易员关闭了“公开当前持仓”（`positionShow=false`），币安最新成交记录仍会实时暴露每笔 **开多 / 平多 / 开空 / 平空**，脚本会自动将同一秒的市价拆单聚合为易读摘要（币种、方向、加权均价、总名义价值 U、已实现盈亏）。
2. **历史仓位结清结算（`position-history`）**：完整仓位平仓后，推送该段仓位的实际杠杆、开平仓均价、结算总盈亏（U）与 ROI。
3. **在途未平仓头寸还原**：当交易员隐藏当前持仓时，自动根据最近一次结清时间点之后的开平仓成交净额，推算当前疑似在途持仓方向、净数量与加权均价。
4. **公开实盘持仓比对（`positions`）**：若交易员重新开启公开持仓，自动切换展示官方实时持仓与浮盈亏变化。

---

## 快速上线 GitHub Actions（3 步）

### 第 1 步：初始化独立仓库并推送到 GitHub（建议设为 Private 私有仓库）
私有仓库每月有 2,000 分钟免费 GitHub Actions 额度（单次运行约 8~12 秒），公开仓库则完全不限时长。
```bash
git init
git add .
git commit -m "feat: add GitHub Actions copy-trade monitor for Aoying & Xingchen"
git branch -M main
git remote add origin https://github.com/<你的用户名>/<你的仓库名>.git
git push -u origin main
```

### 第 2 步：解决 GitHub Actions 美国机房 HTTP 451 封锁（二选一）
GitHub 官方 `ubuntu-latest` 位于美国机房，直连 `www.binance.com/bapi/` 会触发币安 HTTP 451 地区限制。任选下面一种方式即可：

- **方式 A（推荐，零成本免服务器）：一键部署 `vercel-proxy/` 到 Vercel 香港节点**
  1. 在 Vercel 导入本仓库，**Root Directory** 填 `vercel-proxy`（`vercel.json` 已锁定香港节点 `hkg1`，且白名单限制仅转发跟单只读接口）。
  2. （可选防盗刷）在 Vercel 环境变量添加 `PROXY_TOKEN=任意自定义密码`。
  3. 部署完成后拿到域名（如 `https://my-bapi-hk.vercel.app`），填入 GitHub 仓库 Secrets：
     - `BINANCE_BASE_URL` = `https://my-bapi-hk.vercel.app`
     - `BINANCE_PROXY_TOKEN` = 你在 Vercel 设置的 `PROXY_TOKEN`（没设可留空）

- **方式 B：直接填现有非美国代理**
  - 在 GitHub 仓库 Secrets 添加 `BINANCE_PROXY`，支持 HTTP 或 SOCKS5，例如：
    `http://user:pass@hk.example.com:8080` 或 `socks5h://user:pass@sg.example.com:1080`

### 第 3 步：配置推送 Secrets（与 `eagle_radar` 同款，任配其一或多个）
进入 GitHub 仓库 **Settings → Secrets and variables → Actions → New repository secret**：

| Secret 名称 | 说明 |
| --- | --- |
| `PUSHPLUS_TOKEN` | PushPlus 微信推送 Token |
| `SERVERCHAN_SENDKEY` | Server酱 微信推送 SendKey |
| `WECOM_WEBHOOK_URL` | 企业微信群机器人 Webhook URL |
| `DINGTALK_WEBHOOK_URL` | 钉钉群机器人 Webhook URL |
| `DINGTALK_SECRET` | 钉钉机器人加签密钥（`SEC...`，若使用加签安全设置） |
| `DINGTALK_KEYWORD` | 钉钉机器人自定义关键词（若使用关键词安全设置） |
| `BINANCE_BASE_URL` | 方式 A 的反代域名（如 `https://xxx.vercel.app`） |
| `BINANCE_PROXY_TOKEN` | 方式 A 的反代鉴权口令（可选） |
| `BINANCE_PROXY` | 方式 B 的 HTTP / SOCKS5 代理地址（可选） |

配置完成后，进入仓库 **Actions → Binance Copy-Trade Monitor → Run workflow**，勾选 `force_notify = true` 手动点一次运行，即可立即在微信/钉钉收到实时测试看板，同时完成首次去重基线缓存初始化！

---

## 本地运行与回测脚本
```bash
# 安装依赖
pip install -r requirements.txt

# 单次运行并打印看板（试运行不写状态）
python scripts/monitor_copy_trade.py --dry-run

# 本地每 60 秒持续轮询并在有新动作时推送
python scripts/monitor_copy_trade.py --watch 60 --notify

# 查看 backtest/ 目录下的止盈档位 x 杠杆回测汇总报告
python backtest/summarize.py
```
