// Cloudflare Worker 免费精准定时触发器（每 5 分钟触发一次 GitHub Actions，避免 GitHub 自身 cron 丢弃）
// 在 Cloudflare Dashboard -> Workers -> Settings -> Variables 添加 Secret: GH_TOKEN (仅需本仓库 Actions: Read & Write 权限)
export default {
  async scheduled(event, env, ctx) {
    const resp = await fetch(
      "https://api.github.com/repos/alexguoinbj/btc-copy-trade-monitor/actions/workflows/copy_trade_monitor.yml/dispatches",
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GH_TOKEN}`,
          Accept: "application/vnd.github+json",
          "User-Agent": "cf-worker-btc-monitor-cron",
          "X-GitHub-Api-Version": "2022-11-28",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          ref: "main",
          inputs: {
            force_notify: "false",
            loops: "5",
            traders: "aoying,xingchen",
          },
        }),
      }
    );
    if (!resp.ok) {
      const txt = await resp.text();
      throw new Error(`GitHub dispatch failed: ${resp.status} ${txt}`);
    }
  },
};
