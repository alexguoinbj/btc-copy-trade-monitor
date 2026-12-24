// Cloudflare Worker 免费精准定时触发器（每 5 分钟触发一次，避免 GitHub 自身 schedule 限流丢弃）
// 1. 每 5 分钟触发 alexguoinbj/btc-copy-trade-monitor (9 轮 × 28 秒 = 30 秒级监控熬鹰与Btc星辰带单+广场发帖)
// 2. 每 15 分钟 (:00, :15, :30, :45) 触发 alexguoinbj/btc-short-term-c3 / btc_vol_radar.yml (BTC 15m 波动概率雷达)
// 3. 每 15 分钟 (:05, :20, :35, :50) 触发 alexguoinbj/btc-eagle-radar (BTC 3x 双引擎策略雷达)
// Secret: GH_TOKEN（保存在 Cloudflare 加密环境变量中）

async function dispatchWorkflow(env, repo, workflowFile, inputs) {
  const url = `https://api.github.com/repos/${repo}/actions/workflows/${workflowFile}/dispatches`;
  const resp = await fetch(url, {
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
      inputs,
    }),
  });
  if (!resp.ok) {
    const txt = await resp.text();
    throw new Error(`Dispatch ${repo}/${workflowFile} failed: ${resp.status} ${txt}`);
  }
}

export default {
  async scheduled(event, env, ctx) {
    const tasks = [
      dispatchWorkflow(env, "alexguoinbj/btc-copy-trade-monitor", "copy_trade_monitor.yml", {
        force_notify: "false",
        loops: "7",
        interval: "24",
        traders: "aoying,xingchen,xianjige,fashao,shuangfantian,minhang,hongmo,jianbin",
      }),
    ];

    const scheduledDate = new Date(event.scheduledTime || Date.now());
    const minute = scheduledDate.getUTCMinutes();
    if (minute === 0 || minute === 15 || minute === 30 || minute === 45) {
      tasks.push(
        dispatchWorkflow(env, "alexguoinbj/btc-short-term-c3", "btc_vol_radar.yml", {
          notify_all: "false",
        })
      );
    }
    if (minute === 5 || minute === 20 || minute === 35 || minute === 50) {
      tasks.push(
        dispatchWorkflow(env, "alexguoinbj/btc-eagle-radar", "eagle_radar.yml", {
          force_notify: "false",
        })
      );
    }

    const results = await Promise.allSettled(tasks);
    const errors = results
      .filter((r) => r.status === "rejected")
      .map((r) => String(r.reason));
    if (errors.length > 0) {
      throw new Error(errors.join(" | "));
    }
  },
};
