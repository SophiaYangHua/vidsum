"use strict";

const $ = (id) => document.getElementById(id);

const els = {
  url: $("urlInput"),
  btn: $("analyzeBtn"),
  progress: $("progress"),
  stage: $("progressStage"),
  pct: $("progressPct"),
  bar: $("barFill"),
  log: $("log"),
  result: $("result"),
  list: $("cardList"),
  badge: $("modeBadge"),
  refresh: $("refreshBtn"),
};

// ---------------- 工具 ----------------
function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}
function setBar(pct) {
  els.bar.style.width = Math.max(0, Math.min(100, pct)) + "%";
}
function log(msg) {
  const li = document.createElement("li");
  li.textContent = "· " + msg;
  els.log.appendChild(li);
  els.log.scrollTop = els.log.scrollHeight;
}

// ---------------- 初始化 ----------------
async function init() {
  try {
    const r = await fetch("/api/health");
    const j = await r.json();
    els.badge.textContent = j.mock ? "演示模式（未配置 Key）" : "已连接大模型";
    els.badge.style.background = j.mock ? "rgba(255,255,255,0.18)" : "rgba(34,197,94,0.35)";
  } catch {
    els.badge.textContent = "离线";
  }
  await loadCards();
}

// ---------------- 分析（SSE） ----------------
async function analyze() {
  const url = els.url.value.trim();
  if (!url) {
    alert("请先粘贴视频链接");
    return;
  }
  els.btn.disabled = true;
  els.progress.classList.remove("hidden");
  els.log.innerHTML = "";
  setBar(5);
  els.stage.textContent = "提交任务…";

  try {
    const resp = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      throw new Error(err.detail || "请求失败");
    }
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\n\n")) >= 0) {
        const block = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        const line = block.split("\n").find((l) => l.startsWith("data:"));
        if (line) {
          const ev = JSON.parse(line.slice(5).trim());
          handleEvent(ev);
        }
      }
    }
  } catch (e) {
    renderError(e.message || String(e));
  } finally {
    els.btn.disabled = false;
  }
}

function handleEvent(ev) {
  const stage = ev.stage;
  if (stage === "extracting" || stage === "extracted") setBar(stage === "extracting" ? 12 : 22);
  else if (stage === "segmenting") setBar(32);
  else if (stage === "summarizing") {
    const pct = 32 + Math.round(60 * (ev.current / Math.max(1, ev.total)));
    setBar(pct);
  } else if (stage === "merging") setBar(94);
  else if (stage === "done") setBar(100);

  if (ev.message) {
    els.stage.textContent = ev.message;
    log(ev.message);
  }
  if (stage === "done") {
    els.pct.textContent = "100%";
    loadCard(ev.card_id);
    loadCards();
  } else if (stage === "error") {
    renderError(ev.message);
  }
}

// ---------------- 渲染卡片 ----------------
function renderCard(rec) {
  const sec = (title, icon, items, isOrdered) => {
    if (!items || !items.length) return "";
    const tag = isOrdered ? "ol" : "ul";
    const lis = items.map((x) => `<li>${esc(x)}</li>`).join("");
    return `<div class="kc-section"><h3>${icon} ${esc(title)}</h3><${tag} class="kc-list">${lis}</${tag}></div>`;
  };
  const timeline = (rec.timeline && rec.timeline.length)
    ? `<div class="kc-section"><h3>⏱ 时间线</h3><ul class="timeline">${rec.timeline
        .map((t) => `<li><span class="t">${esc(t.time)}</span><span>${esc(t.label)}</span></li>`)
        .join("")}</ul></div>`
    : "";

  const platformText = { bilibili: "B站", douyin: "抖音" }[rec.platform] || rec.platform;

  els.result.innerHTML = `
    <h2 class="kc-title">${esc(rec.title)}</h2>
    <div class="kc-meta">来源：${esc(platformText)} · ${esc(rec.source)} · ${esc(rec.created_at)}</div>
    <div class="kc-section"><h3>💡 一句话概述</h3><div class="kc-overview">${esc(rec.overview)}</div></div>
    ${sec("🔑 核心要点", "🔑", rec.key_points, false)}
    ${timeline}
    ${sec("✨ 金句 / 重要概念", "✨", rec.highlights, false)}
    ${sec("❓ 延伸思考", "❓", rec.questions, false)}
    ${rec.suggestions ? `<div class="kc-section"><h3>🚀 行动建议</h3><div class="kc-overview">${esc(rec.suggestions)}</div></div>` : ""}
    <div class="kc-actions">
      <button class="primary" onclick="exportMarkdown(${rec.id})">⬇ 导出 Markdown</button>
      <button onclick="exportJson(${rec.id})">⬇ 导出 JSON</button>
      <button onclick="printPdf()">🖨 打印 / 导出 PDF</button>
    </div>`;
}

function renderError(msg) {
  els.result.innerHTML = `<div class="placeholder"><div class="big">⚠️</div><p style="color:#dc2626">${esc(msg)}</p></div>`;
}

async function loadCard(id) {
  const r = await fetch(`/api/cards/${id}`);
  if (r.ok) renderCard(await r.json());
}

// ---------------- 我的卡片列表 ----------------
async function loadCards() {
  const r = await fetch("/api/cards");
  const list = await r.json();
  if (!list.length) {
    els.list.innerHTML = `<li class="empty">暂无保存的卡片</li>`;
    return;
  }
  els.list.innerHTML = list
    .map(
      (c) => `<li class="item" data-id="${c.id}">
        <div class="ci-title">${esc(c.title)}</div>
        <div class="ci-meta"><span>${({bilibili:"B站",douyin:"抖音"}[c.platform]||c.platform)}</span>
        <button class="del" data-del="${c.id}">删除</button></div>
      </li>`
    )
    .join("");
  els.list.querySelectorAll("li.item").forEach((li) => {
    li.addEventListener("click", (e) => {
      if (e.target.dataset.del) return;
      loadCard(li.dataset.id);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });
  els.list.querySelectorAll("button.del").forEach((b) => {
    b.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm("确定删除这张卡片？")) return;
      await fetch(`/api/cards/${b.dataset.del}`, { method: "DELETE" });
      loadCards();
    });
  });
}

// ---------------- 导出 ----------------
function exportMarkdown(id) {
  window.open(`/api/export/${id}?format=markdown`, "_blank");
}
function exportJson(id) {
  window.open(`/api/export/${id}?format=json`, "_blank");
}
function printPdf() {
  window.print();
}

// ---------------- 事件绑定 ----------------
els.btn.addEventListener("click", analyze);
els.url.addEventListener("keydown", (e) => {
  if (e.key === "Enter") analyze();
});
els.refresh.addEventListener("click", loadCards);

init();
