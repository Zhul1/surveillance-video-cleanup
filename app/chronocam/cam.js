"use strict";
const $ = id => document.getElementById(id);
const put = (id, str) => { $(id).textContent = str; };
const video = $("video");
let page = 0, selected, timer, version = 0, ready = false;
const fmt = n => n == null ? "—" : n.toLocaleString("zh-CN");
function duration(s) {
  if (s == null) return "—";
  return [Math.floor(s/3600), Math.floor(s/60)%60, Math.floor(s%60)]
    .map(n => String(n).padStart(2,"0")).join(":");
}
function size(n) {
  if (!n) return "0 B";
  const i = Math.min(4, Math.floor(Math.log(n)/Math.log(1024)));
  return (n/1024**i).toFixed(1)+" "+["B","KiB","MiB","GiB","TiB"][i];
}
function stats(s) {
  const m = s.metrics || {};
  ready = ["完成","部分异常"].includes(s.phase);
  put("state", s.phase + (s.failed ? " · "+s.failed+" 条异常" : ""));
  $("progress").value = ((s.done || 0)+(s.failed || 0))/(s.total || 1);
  put("size",size(s.size));
  put("done",fmt((s.done || 0)+(s.failed || 0))+" / "+fmt(s.total));
  put("events",fmt(s.events));
  put("ratio",s.video_s ? (100*s.useful_s/s.video_s).toFixed(1)+"%" : "—");
  put("speed",m.processed ? m.speed+"×" : "—");
  put("eta",ready ? "已结束" : duration(m.eta_s));
  put("metrics",m.processed ? "本轮 "+m.workers+" 个进程 · 实耗 "+m.wall_s+" 秒 · 系统 CPU "+fmt(m.cpu_system_pct)+"% · "+(m.rss_scope || "内存")+"峰值 "+fmt(m.peak_rss_mb)+" MiB · 复用 "+fmt(s.cached)+" 条" : "复用 "+fmt(s.cached || 0)+" 条 · 事件占比按可读录像时长计算");
}
function jump(a) {
  video.currentTime = a;
  video.play().catch(() => put("feedback","请手动播放或使用本地播放器"));
}
function timeline(item) {
  $("track").replaceChildren();
  $("segments").replaceChildren();
  put("length", duration(item?.duration));
  if (!item) return;
  if (item.state==="pending") return;
  if (!item.parts.length) put("segments", item.error ? "分析异常，请保留原片" : "未标出事件，建议人工复核");
  for (const {a,b,event} of item.parts) {
    const label = "事件 "+event+" · "+a.toFixed(2)+"–"+b.toFixed(2)+" 秒";
    const bar = document.createElement("button");
    bar.style.left = (100*a/item.duration)+"%";
    bar.style.width = (100*(b-a)/item.duration)+"%";
    bar.title = label;
    bar.setAttribute("aria-label",label);
    const chip = document.createElement("button");
    chip.textContent = label;
    chip.onclick = bar.onclick = () => jump(a);
    $("track").append(bar);
    $("segments").append(chip);
  }
}
function choose(item) {
  if (selected?.id !== item?.id) {
    put("feedback","");
    video.pause();
    if (item) video.src = "/video/"+item.id;
    else video.removeAttribute("src");
    video.load();
    $("empty").hidden = !!item;
    put("empty","选择录像开始预览");
  }
  selected = item;
  for (const b of $("files").querySelectorAll("button")) b.setAttribute("aria-current",String(b.value===String(item?.id)));
  put("title",item ? item.camera+" / "+(item.start.slice(0,19).replace("T"," ") || "时间待确认") : "原片预览");
  put("codec",item?.codec?.toUpperCase() || "");
  put("notes",item ? [item.name,...item.labels,item.error].filter(Boolean).join(" · ") : "");
  timeline(item);
  for (const id of ["keep","later","undo"]) $(id).disabled = !ready || item?.state!=="done" || (id==="undo" && !item.review);
}
video.onerror = () => {
  if (!selected) return;
  $("empty").hidden = false;
  put("empty","无法预览，请检查原片连接或用本机播放器打开");
};
function files(data) {
  $("files").replaceChildren();
  $("prev").disabled = !page;
  $("next").disabled = !data.more;
  put("page","第 "+(page+1)+" 页");
  for (const item of data.items) {
    const button = document.createElement("button");
    button.value = item.id;
    const row = document.createElement("div");
    row.className = "row";
    const title = document.createElement("b"), tag = document.createElement("em");
    title.textContent = item.camera+" · "+(item.start.slice(11,19) || "时间未知");
    tag.textContent = {keep:"整段保留",later:"稍后复核"}[item.review] ||
      (item.error ? "异常保护" : item.state==="pending" ? "排队中" : item.parts.length ? item.parts.map(p=>"事件 "+p.event).slice(0,2).join("、")+(item.parts.length>2?"…":"") : "待复核");
    row.append(title,tag);
    const line = document.createElement("span");
    line.textContent = [item.start.slice(0,10),duration(item.duration),item.name].filter(Boolean).join(" · ");
    button.append(row,line);
    button.onclick = () => choose(item);
    $("files").append(button);
  }
  if (!data.items.length) {
    const p = document.createElement("p");
    p.textContent = data.status.total ? "此筛选下没有录像" : "当前任务尚未发现录像";
    $("files").append(p);
  }
  choose(data.items.find(x => x.id===selected?.id) || data.items[0]);
}
async function refresh(force=true) {
  clearTimeout(timer);
  const request = ++version;
  try {
    const r = await fetch("/api?page="+page+"&filter="+$("filter").value);
    if (!r.ok) throw Error();
    const data = await r.json();
    if (request!==version) return;
    $("warning").hidden = true;
    const key = JSON.stringify(data);
    if (force || key!==refresh.key) {
      stats(data.status);
      files(data);
      refresh.key = key;
    }
  } catch {
    $("warning").hidden = false;
    put("warning","本机连接中断，正在重试");
  } finally {
    if (request===version) timer = setTimeout(() => refresh(false),3000);
  }
}
for (const id of ["keep","later","undo"]) $(id).onclick = async () => {
  try {
    const r = await fetch("/review",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({id:selected.id,review:id==="undo"?"":id})});
    if (!r.ok) throw Error();
    await refresh();
    put("feedback","标记已更新");
  } catch { put("feedback","保存失败，请检查任务状态"); }
};
$("filter").onchange = () => { page=0; refresh(); };
$("prev").onclick = () => { page--; refresh(); };
$("next").onclick = () => { page++; refresh(); };
refresh();
