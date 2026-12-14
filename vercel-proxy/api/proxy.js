// 部署在 Vercel 香港节点 (hkg1) 的轻量币安跟单公开接口反代
// 仅允许转发 /bapi/futures/v1/friendly/future/copy-trade/ 公开只读路由，防止被滥用
export default async function handler(req, res) {
  const expectedToken = process.env.PROXY_TOKEN || "";
  if (expectedToken && req.headers["x-proxy-token"] !== expectedToken) {
    return res.status(403).json({ code: "403", message: "Forbidden: invalid X-Proxy-Token" });
  }

  let forwardPath = "";
  const rawUrl = req.url || "";
  if (rawUrl.startsWith("/bapi/")) {
    forwardPath = rawUrl;
  } else if (req.query && req.query.__bapi_path) {
    const sub = Array.isArray(req.query.__bapi_path)
      ? req.query.__bapi_path.join("/")
      : String(req.query.__bapi_path);
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(req.query)) {
      if (k === "__bapi_path") continue;
      if (Array.isArray(v)) {
        v.forEach((item) => params.append(k, String(item)));
      } else if (v !== undefined) {
        params.append(k, String(v));
      }
    }
    const qs = params.toString();
    forwardPath = `/bapi/${sub}${qs ? `?${qs}` : ""}`;
  }

  const allowedPrefixes = [
    "/bapi/futures/v1/friendly/future/copy-trade/",
    "/bapi/futures/v1/friendly/future/spot-copy-trade/",
    "/bapi/composite/v2/friendly/pgc/content/",
    "/bapi/composite/v3/friendly/pgc/user/",
  ];
  if (!allowedPrefixes.some((p) => forwardPath.startsWith(p))) {
    return res.status(404).json({ code: "404", message: "Route not allowed", path: forwardPath });
  }

  const targetUrl = `https://www.binance.com${forwardPath}`;
  const headers = {
    "User-Agent":
      req.headers["user-agent"] ||
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    Accept: "application/json",
    Origin: "https://www.binance.com",
    Referer: req.headers["referer"] || "https://www.binance.com/zh-CN/copy-trading",
  };
  if (req.headers["content-type"]) {
    headers["Content-Type"] = req.headers["content-type"];
  }
  if (req.headers["clienttype"]) {
    headers["clienttype"] = req.headers["clienttype"];
  }

  const init = {
    method: req.method,
    headers,
  };
  if (req.method !== "GET" && req.method !== "HEAD" && req.body !== undefined && req.body !== null) {
    init.body = typeof req.body === "string" ? req.body : JSON.stringify(req.body);
  }

  try {
    const upstream = await fetch(targetUrl, init);
    const text = await upstream.text();
    res.status(upstream.status);
    res.setHeader("Content-Type", upstream.headers.get("content-type") || "application/json; charset=utf-8");
    return res.send(text);
  } catch (err) {
    return res.status(502).json({ code: "502", message: String(err) });
  }
}
