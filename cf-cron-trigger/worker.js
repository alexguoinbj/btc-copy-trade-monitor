// Cloudflare Worker 免费精准定时触发器（每 5 分钟触发一次，避免 GitHub 自身 schedule 限流丢弃）
// 1. 每 5 分钟触发 alexguoinbj/btc-copy-trade-monitor (5 轮 × 60 秒 = 真 1 分钟监控熬鹰与Btc星辰带单+广场发帖)
// 2. 每小时第 05 / 35 分钟顺带触发 alexguoinbj/btc-eagle-radar (与原 5,35 * * * * 节奏一致)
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
        loops: "5",
        traders: "aoying,xingchen",
      }),
    ];

    const scheduledDate = new Date(event.scheduledTime || Date.now());
    const minute = scheduledDate.getUTCMinutes();
    if (minute === 5 || minute === 35) {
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
