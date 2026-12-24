const state = {
  folder: "",
  candidates: [],
  searchQuery: "",
  reasonFilter: "all",
  activeTab: "matches",
  logCount: 0,
  theme: document.documentElement.dataset.theme === "dark" ? "dark" : "light",
};

const folderInput = document.getElementById("folderInput");
const browseBtn = document.getElementById("browseBtn");
const openFolderBtn = document.getElementById("openFolderBtn");
const languageSelect = document.getElementById("languageSelect");
const themeToggleBtn = document.getElementById("themeToggleBtn");
const themeToggleLabel = document.getElementById("themeToggleLabel");
const policyPreset = document.getElementById("policyPreset");
const presetButtons = Array.from(document.querySelectorAll("#presetGrid .seg-btn"));
const ruleSummaryText = document.getElementById("ruleSummaryText");
const toggleSettingsBtn = document.getElementById("toggleSettingsBtn");
const advancedPanel = document.getElementById("advancedPanel");
const introHint = document.getElementById("introHint");
const statsBand = document.getElementById("statsBand");
const resultsCard = document.getElementById("resultsCard");
const tabMatchesBtn = document.getElementById("tabMatchesBtn");
const tabLogBtn = document.getElementById("tabLogBtn");
const matchesPanel = document.getElementById("matchesPanel");
const logPanel = document.getElementById("logPanel");
const tableToolbar = document.getElementById("tableToolbar");
const logToolbar = document.getElementById("logToolbar");
const tableCountBadge = document.getElementById("tableCountBadge");
const logCountBadge = document.getElementById("logCountBadge");
const resultSearchInput = document.getElementById("resultSearchInput");
const reasonFilterChips = Array.from(document.querySelectorAll("#reasonFilterChips .chip"));
const sizeFilterEnabled = document.getElementById("sizeFilterEnabled");
const thresholdInput = document.getElementById("thresholdInput");
const emptyFilterEnabled = document.getElementById("emptyFilterEnabled");
const retentionFilterEnabled = document.getElementById("retentionFilterEnabled");
const retentionDaysInput = document.getElementById("retentionDaysInput");
const staticFilterEnabled = document.getElementById("staticFilterEnabled");
const staticThresholdInput = document.getElementById("staticThresholdInput");
const organizeGranularity = document.getElementById("organizeGranularity");
const extensionInput = document.getElementById("extensionInput");
const protectedKeywordsInput = document.getElementById("protectedKeywordsInput");
const analyzeBtn = document.getElementById("analyzeBtn");
const organizeBtn = document.getElementById("organizeBtn");
const candidateTable = document.getElementById("candidateTable");
const logList = document.getElementById("logList");
const clearLogBtn = document.getElementById("clearLogBtn");
const healthDot = document.getElementById("healthDot");
const healthText = document.getElementById("healthText");
const progressBand = document.getElementById("progressBand");
const progressTitle = document.getElementById("progressTitle");
const progressTime = document.getElementById("progressTime");
const progressBar = document.getElementById("progressBar");
const progressProcessed = document.getElementById("progressProcessed");
const progressRemaining = document.getElementById("progressRemaining");
const progressCandidates = document.getElementById("progressMatches");
const progressFile = document.getElementById("progressFile");
const pauseAnalyzeBtn = document.getElementById("pauseAnalyzeBtn");
const stopAnalyzeBtn = document.getElementById("stopAnalyzeBtn");

const metrics = {
  videos: document.getElementById("metricVideos"),
  candidates: document.getElementById("metricMatches"),
  organize: document.getElementById("metricOrganize"),
  candidateSize: document.getElementById("metricCandidateSize"),
  protected: document.getElementById("metricProtected"),
  formats: document.getElementById("metricFormats"),
};

const translations = {
  zh: {
    "app.title": "监控视频整理台",
    "nav.safeMode": "只读模式",
    "health.checking": "检测中",
    "health.connected": "服务正常",
    "health.unavailable": "服务未连接",
    "theme.dark": "深色",
    "theme.light": "浅色",
    "field.folderPlaceholder": "输入或选择监控录像目录，例如 /Volumes/TV_Shows/监控视频/卧室",
    "field.granularity": "归档方式",
    "field.extensions": "视频格式",
    "field.protectedKeywords": "保护关键词",
    "field.protectedHint": "逗号分隔，内置保护词始终生效",
    "button.browse": "选择目录",
    "button.openFolder": "在访达中打开目录",
    "button.analyze": "开始分析",
    "button.organize": "预览归档",
    "button.settings": "筛选设置",
    "button.pause": "暂停",
    "button.resume": "继续",
    "button.stop": "停止",
    "button.clearLog": "清空记录",
    "note.readonly": "仅做只读扫描与归档预演，不会移动、修改或删除任何原片。",
    "section.rules": "命中规则（满足任一即可）",
    "section.scope": "归档与保护",
    "preset.balanced": "均衡",
    "preset.careful": "谨慎",
    "preset.storage": "省空间",
    "preset.archive": "仅归档",
    "preset.custom": "自定义",
    "summary.size": "≤ {value} MB",
    "summary.empty": "空文件",
    "summary.retention": "超 {days} 天",
    "summary.static": "静止画面",
    "summary.archiveOnly": "不标记清理",
    "summary.granularityDay": "按日归档",
    "summary.granularityMonth": "按月归档",
    "summary.customTag": "自定义",
    "rule.size": "小文件（小于等于阈值）",
    "rule.empty": "空文件（0 B / 录制失败）",
    "rule.retention": "超过保留天数",
    "rule.static": "首尾帧静止（需 ffmpeg）",
    "ruleReason.empty": "空文件",
    "ruleReason.old": "过期",
    "ruleReason.size": "小文件",
    "ruleReason.static": "静止",
    "unit.days": "天",
    "granularity.day": "按日（年 / 年月 / 年月日）",
    "granularity.month": "按月（年 / 年月）",
    "progress.ready": "准备分析",
    "progress.processed": "已分析",
    "progress.remaining": "剩余",
    "progress.candidates": "命中",
    "progress.waitingStart": "等待开始",
    "phase.queued": "等待分析",
    "phase.collecting": "正在统计视频",
    "phase.analyzing": "正在分析视频",
    "phase.pausing": "正在暂停",
    "phase.paused": "已暂停",
    "phase.stopping": "正在停止",
    "phase.stopped": "已停止",
    "phase.done": "分析完成",
    "phase.error": "分析失败",
    "file.done": "分析完成",
    "file.stopped": "分析已停止",
    "file.paused": "等待继续",
    "file.waiting": "等待文件",
    "metric.videos": "视频总数",
    "metric.candidates": "命中待看",
    "metric.organize": "待归档",
    "metric.candidateSize": "命中体积",
    "metric.protected": "已受保护",
    "metric.formats": "格式数",
    "panel.candidatesTitle": "命中视频",
    "panel.candidatesDesc": "结果仅供只读核对。正式归档或清理需按 docs/guides/batches.md 冻结并单独授权。",
    "panel.logTitle": "操作记录",
    "filter.searchPlaceholder": "搜索文件名或日期...",
    "filter.all": "全部",
    "table.file": "文件",
    "table.size": "大小",
    "table.rule": "原因",
    "table.date": "日期",
    "table.suggestedFolder": "建议归档目录",
    "table.empty": "当前规则下没有命中任何视频。",
    "table.analyzing": "正在扫描目录…",
    "table.noFilter": "当前筛选条件下没有匹配项。",
    "log.waiting": "暂无操作记录",
    "log.needAnalyzeFolder": "请先输入或选择要分析的视频目录",
    "log.analyzeStarted": "已开始只读分析",
    "log.analyzeDone": "分析完成：共 {video_count} 个视频，命中 {match_count} 项。",
    "log.analyzeFailed": "分析失败",
    "log.reconnecting": "连接中断，正在重连原分析任务。",
    "log.analyzeStopped": "分析已停止：已分析 {processed}/{total} 个视频，当前命中 {match_count} 项。",
    "log.pauseRequested": "已请求暂停，当前视频处理完后会停住。",
    "log.resumed": "分析已继续。",
    "log.stopRequested": "已请求停止，当前视频处理完后结束。",
    "log.needOrganizeFolder": "请先输入或选择要预览归档的视频目录",
    "log.organizeDone": "归档预演完成：计划 {planned_count} 个，跳过 {skipped_count} 个，冲突 {conflict_count} 个（未移动文件）。",
    "log.organizePreviewToggle": "查看 {count} 条预演路径",
    "log.folderPicked": "已选择目录：{folder}",
    "log.needFolderToOpen": "请先输入或选择视频目录",
    "log.folderOpened": "已打开目录：{folder}",
    "device.generic": "通用",
    "error.requestFailed": "请求失败",
  },
  en: {
    "app.title": "Surveillance Cleanup",
    "nav.safeMode": "Read-only",
    "health.checking": "Checking",
    "health.connected": "Ready",
    "health.unavailable": "Offline",
    "theme.dark": "Dark",
    "theme.light": "Light",
    "field.folderPlaceholder": "Enter or choose a folder, e.g. /Volumes/TV_Shows/监控视频/卧室",
    "field.granularity": "Archive structure",
    "field.extensions": "Video formats",
    "field.protectedKeywords": "Protected keywords",
    "field.protectedHint": "Comma-separated (built-in rules always apply)",
    "button.browse": "Choose Folder",
    "button.openFolder": "Open folder in Finder",
    "button.analyze": "Analyze",
    "button.organize": "Preview Archive",
    "button.settings": "Rules",
    "button.pause": "Pause",
    "button.resume": "Resume",
    "button.stop": "Stop",
    "button.clearLog": "Clear",
    "note.readonly": "Read-only scan and archive preview. Original files are never modified or deleted.",
    "section.rules": "Matching rules (any match triggers)",
    "section.scope": "Archive & protection",
    "preset.balanced": "Balanced",
    "preset.careful": "Careful",
    "preset.storage": "Storage",
    "preset.archive": "Archive Only",
    "preset.custom": "Custom",
    "summary.size": "≤ {value} MB",
    "summary.empty": "Empty",
    "summary.retention": "> {days}d",
    "summary.static": "Static",
    "summary.archiveOnly": "No cleanup flags",
    "summary.granularityDay": "By day",
    "summary.granularityMonth": "By month",
    "summary.customTag": "Custom",
    "rule.size": "Small files (at or below limit)",
    "rule.empty": "Empty files (0 B / failed)",
    "rule.retention": "Older than retention days",
    "rule.static": "Static first/last frame (ffmpeg)",
    "ruleReason.empty": "Empty",
    "ruleReason.old": "Expired",
    "ruleReason.size": "Small",
    "ruleReason.static": "Static",
    "unit.days": "days",
    "granularity.day": "By Day (YYYY / YYYYMM / YYYYMMDD)",
    "granularity.month": "By Month (YYYY / YYYYMM)",
    "progress.ready": "Ready",
    "progress.processed": "Processed",
    "progress.remaining": "Remaining",
    "progress.candidates": "Matches",
    "progress.waitingStart": "Waiting to start",
    "phase.queued": "Queued",
    "phase.collecting": "Counting videos",
    "phase.analyzing": "Analyzing videos",
    "phase.pausing": "Pausing",
    "phase.paused": "Paused",
    "phase.stopping": "Stopping",
    "phase.stopped": "Stopped",
    "phase.done": "Done",
    "phase.error": "Failed",
    "file.done": "Analysis complete",
    "file.stopped": "Analysis stopped",
    "file.paused": "Paused",
    "file.waiting": "Waiting for file",
    "metric.videos": "Total",
    "metric.candidates": "Matches",
    "metric.organize": "To Archive",
    "metric.candidateSize": "Matched Size",
    "metric.protected": "Protected",
    "metric.formats": "Formats",
    "panel.candidatesTitle": "Matches",
    "panel.candidatesDesc": "Read-only preview. Real file changes require a separately approved batch (docs/guides/batches.md).",
    "panel.logTitle": "Activity",
    "filter.searchPlaceholder": "Search filename or date...",
    "filter.all": "All",
    "table.file": "File",
    "table.size": "Size",
    "table.rule": "Reason",
    "table.date": "Date",
    "table.suggestedFolder": "Suggested Folder",
    "table.empty": "No videos matched the current rules.",
    "table.analyzing": "Scanning folder…",
    "table.noFilter": "No items match this filter.",
    "log.waiting": "No activity yet",
    "log.needAnalyzeFolder": "Enter or choose a video folder first",
    "log.analyzeStarted": "Read-only analysis started",
    "log.analyzeDone": "Analysis complete: {video_count} videos, {match_count} matches.",
    "log.analyzeFailed": "Analysis failed",
    "log.reconnecting": "Connection lost. Reconnecting to the same job.",
    "log.analyzeStopped": "Analysis stopped: processed {processed}/{total} videos, {match_count} matches so far.",
    "log.pauseRequested": "Pause requested; will pause after the current video.",
    "log.resumed": "Analysis resumed.",
    "log.stopRequested": "Stop requested; will finish the current video and stop.",
    "log.needOrganizeFolder": "Enter or choose a video folder to preview archiving",
    "log.organizeDone": "Archive preview complete: planned {planned_count}, skipped {skipped_count}, conflicts {conflict_count} (no files moved).",
    "log.organizePreviewToggle": "Show {count} planned paths",
    "log.folderPicked": "Selected folder: {folder}",
    "log.needFolderToOpen": "Enter or choose a video folder first",
    "log.folderOpened": "Opened folder: {folder}",
    "device.generic": "Generic",
    "error.requestFailed": "Request failed",
  },
};

const serverErrorTranslations = {
  "请输入文件夹路径": "Enter a folder path",
  "文件夹不存在": "Folder does not exist",
  "输入路径不是文件夹": "The path is not a folder",
  "当前只支持在 macOS 上选择目录": "Folder picking is currently supported only on macOS",
  "找不到 osascript，无法打开目录选择器": "osascript was not found, so the folder picker cannot open",
  "已取消选择目录": "Folder selection was canceled",
  "当前系统不支持打开目录": "This system cannot open folders from the app",
  "视频格式列表无效": "Invalid video format list",
  "至少保留一种视频格式": "Keep at least one video format",
  "保护关键词格式无效": "Invalid protected keyword list",
  "整理粒度无效": "Invalid archive grouping",
  "首尾帧检测需要安装 ffmpeg 和 ffprobe": "First/last frame detection requires ffmpeg and ffprobe",
  "分析任务不存在": "Analysis job does not exist",
  "分析控制命令无效": "Invalid analysis control command",
  "阈值必须大于 0": "Threshold must be greater than 0",
  "保留天数必须大于 0": "Retention days must be greater than 0",
  "静态差异阈值不能小于 0": "Static difference threshold cannot be negative",
  "请求数据不是合法 JSON": "Request body is not valid JSON",
  "分析任务 ID 无效": "Invalid analysis job ID",
  "删除列表格式不正确": "Invalid delete list",
  "删除模式无效": "Invalid delete mode",
  "未找到接口": "API endpoint not found",
  "请选择 /Volumes 下的具体目录": "Please select a specific folder under /Volumes",
  "outside authorized camera directories": "Selected folder is outside authorized camera directories (only /Volumes/Videos/监控视频/客厅, /Volumes/TV_Shows/监控视频/卧室, their subfolders, or local folders are allowed)",
  "expected NAS mount missing": "Expected NAS mount is missing; please mount the share first",
  "unexpected SMB mount or share": "Unexpected SMB mount or share detected; access blocked",
  "camera root unavailable": "Authorized camera root directory is unavailable",
  "symlink or unexpected mount in path": "Path contains a symlink or unexpected mount point",
  "local output required": "Only local directories or authorized camera directories are allowed",
  "parent traversal is forbidden": "Parent directory traversal (..) is not allowed",
};

const zhServerErrorTranslations = {
  "outside authorized camera directories": "所选目录不在已授权的监控目录范围内（仅支持 /Volumes/Videos/监控视频/客厅、/Volumes/TV_Shows/监控视频/卧室 及其子目录，或本机目录）",
  "expected NAS mount missing": "未检测到预期的 NAS 挂载卷，请先挂载后再试",
  "unexpected SMB mount or share": "检测到非预期的 SMB 挂载或共享来源，已阻止访问",
  "camera root unavailable": "授权监控根目录不可用或无法访问",
  "symlink or unexpected mount in path": "路径中包含符号链接或跨挂载点目录，已阻止扫描",
  "local output required": "仅允许访问本机目录或已授权的监控目录",
  "parent traversal is forbidden": "路径中不允许包含 .. 上级目录跳转",
};

const commonExtensions = [
  ".3g2", ".3gp", ".264", ".asf", ".avi", ".dav", ".flv", ".h264",
  ".h265", ".hevc", ".m2ts", ".m4v", ".mjpeg", ".mjpg", ".mkv", ".mp4",
  ".mpeg", ".mpg", ".mts", ".mov", ".ts", ".vob", ".webm",
].join(", ");

const presets = {
  careful: {
    size: true, threshold: 0.5, empty: true, retention: false,
    retentionDays: 365, static: false, staticThreshold: 1.2, granularity: "day",
  },
  balanced: {
    size: true, threshold: 1.0, empty: true, retention: false,
    retentionDays: 180, static: false, staticThreshold: 2.0, granularity: "day",
  },
  storage: {
    size: true, threshold: 3.0, empty: true, retention: true,
    retentionDays: 180, static: true, staticThreshold: 2.0, granularity: "month",
  },
  archive: {
    size: false, threshold: 1.0, empty: false, retention: false,
    retentionDays: 365, static: false, staticThreshold: 2.0, granularity: "day",
  },
};

function currentLanguage() {
  return normalizeLanguage(state.language);
}

function normalizeLanguage(language) {
  return translations[language] ? language : "zh";
}

function t(key, values = {}) {
  const catalog = translations[currentLanguage()] || translations.zh;
  let text = catalog[key] ?? translations.zh[key] ?? key;
  Object.entries(values).forEach(([name, value]) => {
    text = text.replaceAll(`{${name}}`, String(value));
  });
  return text;
}

function localizeServerError(message) {
  if (currentLanguage() === "zh") return zhServerErrorTranslations[message] || message;
  if (serverErrorTranslations[message]) return serverErrorTranslations[message];
  const invalidFormat = message.match(/^视频格式无效: (.+)$/);
  if (invalidFormat) return `Invalid video format: ${invalidFormat[1]}`;
  const openerMissing = message.match(/^找不到 (.+)，无法打开目录$/);
  if (openerMissing) return `${openerMissing[1]} was not found, so the folder cannot be opened`;
  const internalError = message.match(/^处理失败: (.+)$/);
  if (internalError) return `Processing failed: ${internalError[1]}`;
  return message;
}

function applyTheme(theme) {
  const next = theme === "dark" ? "dark" : "light";
  state.theme = next;
  document.documentElement.dataset.theme = next;
  themeToggleBtn.setAttribute("aria-checked", next === "dark" ? "true" : "false");
  themeToggleLabel.textContent = next === "dark" ? t("theme.light") : t("theme.dark");
}

function toggleTheme() {
  const next = state.theme === "dark" ? "light" : "dark";
  localStorage.setItem("videoCleanupTheme", next);
  applyTheme(next);
}

function revealResults() {
  introHint.hidden = true;
  resultsCard.hidden = false;
}

function switchTab(tab) {
  state.activeTab = tab === "log" ? "log" : "matches";
  const isMatches = state.activeTab === "matches";
  tabMatchesBtn.classList.toggle("is-active", isMatches);
  tabMatchesBtn.setAttribute("aria-selected", isMatches ? "true" : "false");
  tabLogBtn.classList.toggle("is-active", !isMatches);
  tabLogBtn.setAttribute("aria-selected", !isMatches ? "true" : "false");
  matchesPanel.hidden = !isMatches;
  logPanel.hidden = isMatches;
  tableToolbar.hidden = !isMatches || !state.candidates.length;
  logToolbar.hidden = isMatches;
}

function updateRuleSummary() {
  const parts = [];
  if (policyPreset.value === "custom") {
    parts.push(t("summary.customTag"));
  }
  if (sizeFilterEnabled.checked) {
    parts.push(t("summary.size", { value: thresholdInput.value || "1.0" }));
  }
  if (emptyFilterEnabled.checked) {
    parts.push(t("summary.empty"));
  }
  if (retentionFilterEnabled.checked) {
    parts.push(t("summary.retention", { days: retentionDaysInput.value || "180" }));
  }
  if (staticFilterEnabled.checked) {
    parts.push(t("summary.static"));
  }
  if (!sizeFilterEnabled.checked && !emptyFilterEnabled.checked && !retentionFilterEnabled.checked && !staticFilterEnabled.checked) {
    parts.push(t("summary.archiveOnly"));
  }
  parts.push(organizeGranularity.value === "month" ? t("summary.granularityMonth") : t("summary.granularityDay"));
  ruleSummaryText.textContent = parts.join(" · ");
}

function syncPresetCards() {
  const active = policyPreset.value;
  presetButtons.forEach((btn) => {
    const selected = btn.dataset.preset === active;
    btn.classList.toggle("is-active", selected);
    btn.setAttribute("aria-checked", selected ? "true" : "false");
  });
}

function applyLanguage(language) {
  state.language = normalizeLanguage(language);
  document.documentElement.lang = state.language === "en" ? "en" : "zh-CN";
  document.title = t("app.title");
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
    node.setAttribute("placeholder", t(node.dataset.i18nPlaceholder));
  });
  document.querySelectorAll("[data-i18n-title]").forEach((node) => {
    node.setAttribute("title", t(node.dataset.i18nTitle));
  });
  applyTheme(state.theme);
  if (state.healthStatus) {
    healthText.textContent = t(`health.${state.healthStatus}`);
  }
  if (state.lastProgress) {
    renderProgress(state.lastProgress);
  } else {
    progressTime.textContent = formatElapsed(0);
  }
  if (state.hasAnalysis || state.candidates.length) {
    renderCandidates(state.candidates);
  } else if (state.candidateEmptyKey) {
    setCandidateEmpty(state.candidateEmptyKey);
  }
  if (!state.currentAnalyzeJob && !state.lastProgress) {
    pauseAnalyzeBtn.textContent = t("button.pause");
  }
  updateRuleSummary();
}

function changeLanguage(language) {
  const nextLanguage = normalizeLanguage(language);
  localStorage.setItem("videoCleanupLanguage", nextLanguage);
  applyLanguage(nextLanguage);
}

async function api(path, payload) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(localizeServerError(data.error || t("error.requestFailed")));
    error.status = response.status;
    throw error;
  }
  return data;
}

function formatClock() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
}

function addLog(text, isWarn = false, previewItems = null, openTab = false) {
  revealResults();
  if (logList.firstElementChild?.classList.contains("log-empty")) {
    logList.innerHTML = "";
  }
  const item = document.createElement("div");
  item.className = `log-item${isWarn ? " is-warn" : ""}`;

  const timeEl = document.createElement("span");
  timeEl.className = "log-time";
  timeEl.textContent = formatClock();

  const textEl = document.createElement("div");
  textEl.className = "log-text";
  textEl.textContent = text;

  item.appendChild(timeEl);
  item.appendChild(textEl);

  if (Array.isArray(previewItems) && previewItems.length > 0) {
    const details = document.createElement("details");
    details.className = "log-preview-details";
    details.open = true;
    const summary = document.createElement("summary");
    summary.textContent = t("log.organizePreviewToggle", { count: previewItems.length });
    const list = document.createElement("ul");
    list.className = "log-preview-list";
    previewItems.forEach((entry) => {
      const li = document.createElement("li");
      li.textContent = `${entry.from} → ${entry.to}`;
      list.appendChild(li);
    });
    details.appendChild(summary);
    details.appendChild(list);
    item.appendChild(details);
  }

  logList.prepend(item);
  state.logCount += 1;
  logCountBadge.textContent = String(state.logCount);
  logCountBadge.hidden = false;
  clearLogBtn.hidden = false;
  if (openTab) {
    switchTab("log");
  }
}

function clearLogs() {
  logList.innerHTML = `<div class="log-empty">${escapeHtml(t("log.waiting"))}</div>`;
  state.logCount = 0;
  logCountBadge.hidden = true;
  clearLogBtn.hidden = true;
}

function formatSize(sizeMb) {
  if (sizeMb === 0) return "0 B";
  if (sizeMb < 0.01) return `${Math.round(sizeMb * 1024)} KB`;
  return `${sizeMb.toFixed(2)} MB`;
}

function formatTotalSize(summary, matches = []) {
  const gb = Number(summary.match_size_gb || 0);
  if (gb > 0) return `${gb} GB`;
  const totalMb = matches.reduce((sum, item) => sum + Number(item.size_mb || 0), 0);
  if (totalMb <= 0) return "0 B";
  return formatSize(totalMb);
}

function splitPath(fullPath) {
  const normalized = String(fullPath || "");
  const slashIndex = Math.max(normalized.lastIndexOf("/"), normalized.lastIndexOf("\\"));
  if (slashIndex === -1) return { name: normalized, dir: "" };
  return {
    name: normalized.slice(slashIndex + 1),
    dir: normalized.slice(0, slashIndex),
  };
}

function formatReasons(item) {
  const labels = {
    empty: t("ruleReason.empty"),
    old: t("ruleReason.old"),
    size: t("ruleReason.size"),
    static: t("ruleReason.static"),
  };
  const reasons = item.match_reasons || [];
  const tags = reasons
    .map((reason) => `<span class="tag">${labels[reason] || escapeHtml(reason)}</span>`)
    .join("");
  const staticScore = item.static_score == null ? "" : `<span class="subtle">diff ${item.static_score.toFixed(2)}</span>`;
  return `<div class="reason-stack">${tags}${staticScore}</div>`;
}

function updateMetrics(summary, matches = []) {
  statsBand.hidden = false;
  metrics.videos.textContent = summary.video_count;
  metrics.candidates.textContent = summary.match_count;
  metrics.organize.textContent = summary.organize_count;
  metrics.candidateSize.textContent = formatTotalSize(summary, matches);
  metrics.protected.textContent = summary.protected_count ?? 0;
  metrics.formats.textContent = Object.keys(summary.extension_counts || {}).length;
}

function analysisPayload(folder) {
  return {
    folder,
    threshold_mb: Number(thresholdInput.value),
    use_size_filter: sizeFilterEnabled.checked,
    use_empty_filter: emptyFilterEnabled.checked,
    use_retention_filter: retentionFilterEnabled.checked,
    retention_days: Number(retentionDaysInput.value),
    use_static_filter: staticFilterEnabled.checked,
    static_threshold: Number(staticThresholdInput.value),
    organize_granularity: organizeGranularity.value,
    extensions: extensionInput.value,
    protected_keywords: protectedKeywordsInput.value,
  };
}

function organizePayload(folder) {
  return {
    folder,
    dry_run: true,
    organize_granularity: organizeGranularity.value,
    extensions: extensionInput.value,
    protected_keywords: protectedKeywordsInput.value,
  };
}

function folderValue() {
  return folderInput.value.trim();
}

function updateActionState() {
  const busy = state.busy;
  const hasFolder = Boolean(folderValue());
  const analyzing = Boolean(state.currentAnalyzeJob);
  const canPause = analyzing && !["stopping", "stopped", "done", "error"].includes(state.analyzeState);
  const canStop = analyzing && !["stopping", "stopped", "done", "error"].includes(state.analyzeState);
  browseBtn.disabled = busy;
  openFolderBtn.disabled = busy || !hasFolder;
  analyzeBtn.disabled = busy || !hasFolder;
  organizeBtn.disabled = busy || !hasFolder;
  pauseAnalyzeBtn.disabled = !canPause;
  stopAnalyzeBtn.disabled = !canStop;
  thresholdInput.disabled = busy || !sizeFilterEnabled.checked;
  retentionDaysInput.disabled = busy || !retentionFilterEnabled.checked;
  staticThresholdInput.disabled = busy || !staticFilterEnabled.checked;
  extensionInput.disabled = busy;
  protectedKeywordsInput.disabled = busy;
  organizeGranularity.disabled = busy;
  policyPreset.disabled = busy;
  presetButtons.forEach((btn) => {
    btn.disabled = busy;
  });
  updateRuleSummary();
}

function setBusy(isBusy) {
  state.busy = isBusy;
  updateActionState();
}

function formatElapsed(seconds) {
  const total = Math.max(0, Math.floor(seconds || 0));
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  if (currentLanguage() === "en") {
    return minutes > 0 ? `${minutes}m ${rest}s` : `${rest}s`;
  }
  return minutes > 0 ? `${minutes}分${rest}秒` : `${rest}秒`;
}

function renderProgress(status) {
  state.lastProgress = status;
  progressBand.hidden = false;
  const phaseText = t(`phase.${status.phase}`) || t("phase.analyzing");
  const total = Number(status.total || 0);
  const processed = Number(status.processed || 0);
  const percent = total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : 0;
  progressTitle.textContent = total > 0 ? `${phaseText} · ${percent}%` : phaseText;
  progressTime.textContent = formatElapsed(status.elapsed_seconds);
  progressBar.style.width = `${percent}%`;
  progressProcessed.textContent = processed;
  progressRemaining.textContent = status.remaining ?? Math.max(total - processed, 0);
  progressCandidates.textContent = status.match_count || 0;
  const fallbackFileText = {
    done: t("file.done"),
    stopped: t("file.stopped"),
    paused: t("file.paused"),
  }[status.state] || t("file.waiting");
  progressFile.textContent = status.current_path || fallbackFileText;
  state.analyzeState = status.state;
  pauseAnalyzeBtn.textContent = status.state === "paused" ? t("button.resume") : t("button.pause");
  updateActionState();
}

function setCandidateEmpty(key) {
  state.candidateEmptyKey = key;
  if (key !== "table.noFilter") {
    state.candidates = [];
    tableToolbar.hidden = true;
    tableCountBadge.hidden = true;
  }
  candidateTable.innerHTML = `<tr class="empty-row"><td colspan="5">${escapeHtml(t(key))}</td></tr>`;
}

function filteredCandidates(items) {
  const query = state.searchQuery.trim().toLowerCase();
  const reason = state.reasonFilter;
  return items.filter((item) => {
    if (reason !== "all" && !(item.match_reasons || []).includes(reason)) {
      return false;
    }
    if (!query) return true;
    const haystack = `${item.path || ""} ${item.inferred_date || ""} ${item.suggested_folder || ""} ${item.device_hint || ""}`.toLowerCase();
    return haystack.includes(query);
  });
}

function renderCandidates(items) {
  revealResults();
  state.candidates = items;
  if (!items.length) {
    setCandidateEmpty(state.hasAnalysis ? "table.empty" : state.candidateEmptyKey || "table.empty");
    return;
  }

  const visible = filteredCandidates(items);
  tableCountBadge.hidden = false;
  tableCountBadge.textContent = visible.length === items.length ? String(items.length) : `${visible.length}/${items.length}`;
  tableToolbar.hidden = state.activeTab !== "matches";

  if (!visible.length) {
    setCandidateEmpty("table.noFilter");
    return;
  }

  candidateTable.innerHTML = visible
    .map((item) => {
      const { name, dir } = splitPath(item.path);
      const ext = item.extension || "";
      const device = item.device_hint || t("device.generic");
      const meta = [ext, device, item.modified_at].filter(Boolean).join(" · ");
      return `
        <tr>
          <td>
            <div class="file-main">
              <div class="file-name">${escapeHtml(name)}</div>
              <div class="file-sub">${escapeHtml(meta)}${dir ? ` · ${escapeHtml(dir)}` : ""}</div>
            </div>
          </td>
          <td class="size-cell">${formatSize(item.size_mb)}</td>
          <td>${formatReasons(item)}</td>
          <td class="subtle">${escapeHtml(item.inferred_date)}</td>
          <td><span class="mono">${escapeHtml(item.suggested_folder)}</span></td>
        </tr>
      `;
    })
    .join("");
}

function applyPreset(name) {
  const preset = presets[name];
  if (!preset) return;
  state.applyingPreset = true;
  policyPreset.value = name;
  sizeFilterEnabled.checked = preset.size;
  thresholdInput.value = preset.threshold.toFixed(1);
  emptyFilterEnabled.checked = preset.empty;
  retentionFilterEnabled.checked = preset.retention;
  retentionDaysInput.value = preset.retentionDays;
  staticFilterEnabled.checked = preset.static;
  staticThresholdInput.value = preset.staticThreshold.toFixed(1);
  organizeGranularity.value = preset.granularity;
  state.applyingPreset = false;
  syncPresetCards();
  updateActionState();
}

function markCustom() {
  if (!state.applyingPreset) {
    policyPreset.value = "custom";
    syncPresetCards();
  }
  updateActionState();
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

async function checkHealth() {
  try {
    const response = await fetch("/api/health");
    if (!response.ok) throw new Error();
    healthDot.className = "status-dot ok";
    state.healthStatus = "connected";
    healthText.textContent = t("health.connected");
  } catch {
    healthDot.className = "status-dot bad";
    state.healthStatus = "unavailable";
    healthText.textContent = t("health.unavailable");
  }
}

async function analyze() {
  const folder = folderValue();
  if (!folder) {
    addLog(t("log.needAnalyzeFolder"), true, null, true);
    return;
  }

  if (state.analyzeTimer) {
    clearTimeout(state.analyzeTimer);
    state.analyzeTimer = null;
  }
  state.analyzePollFailures = 0;
  state.searchQuery = "";
  state.reasonFilter = "all";
  resultSearchInput.value = "";
  reasonFilterChips.forEach((chip) => {
    chip.classList.toggle("is-active", chip.dataset.reason === "all");
  });

  setBusy(true);
  try {
    state.hasAnalysis = false;
    state.candidates = [];
    revealResults();
    switchTab("matches");
    setCandidateEmpty("table.analyzing");
    addLog(t("log.analyzeStarted"));
    const status = await api("/api/analyze/start", analysisPayload(folder));
    state.folder = folder;
    state.currentAnalyzeJob = status.job_id;
    renderProgress(status);
    pollAnalyze(status.job_id);
  } catch (error) {
    addLog(error.message, true, null, true);
    state.currentAnalyzeJob = null;
    setBusy(false);
  }
}

async function pollAnalyze(jobId) {
  try {
    if (jobId !== state.currentAnalyzeJob) {
      return;
    }
    const status = await api("/api/analyze/status", { job_id: jobId });
    if (jobId !== state.currentAnalyzeJob) {
      return;
    }
    state.analyzePollFailures = 0;
    renderProgress(status);
    if (status.state === "done") {
      state.hasAnalysis = true;
      updateMetrics(status.result.summary, status.result.matches);
      renderCandidates(status.result.matches);
      addLog(t("log.analyzeDone", status.result.summary));
      state.currentAnalyzeJob = null;
      setBusy(false);
      return;
    }
    if (status.state === "error") {
      addLog(status.error ? localizeServerError(status.error) : t("log.analyzeFailed"), true);
      state.currentAnalyzeJob = null;
      setBusy(false);
      return;
    }
    if (status.state === "stopped") {
      state.hasAnalysis = true;
      updateMetrics(status.result.summary, status.result.matches);
      renderCandidates(status.result.matches);
      addLog(
        t("log.analyzeStopped", {
          processed: status.processed,
          total: status.total,
          match_count: status.result.summary.match_count,
        }),
        true
      );
      state.currentAnalyzeJob = null;
      setBusy(false);
      return;
    }
    state.analyzeTimer = window.setTimeout(() => pollAnalyze(jobId), 700);
  } catch (error) {
    if (jobId !== state.currentAnalyzeJob) return;
    if (error.status === 400) {
      // A missing or expired task cannot be recovered by polling.
      addLog(error.message, true);
      state.currentAnalyzeJob = null;
      setBusy(false);
      return;
    }
    state.analyzePollFailures += 1;
    const reconnecting = state.analyzePollFailures >= 3;
    if (state.analyzePollFailures === 3) addLog(t("log.reconnecting"), true);
    state.analyzeTimer = window.setTimeout(() => pollAnalyze(jobId), reconnecting ? 5000 : 1200);
  }
}

async function controlAnalyze(action) {
  const jobId = state.currentAnalyzeJob;
  if (!jobId) return;
  try {
    const status = await api("/api/analyze/control", { job_id: jobId, action });
    renderProgress(status);
    if (action === "pause") {
      addLog(t("log.pauseRequested"));
    } else if (action === "resume") {
      addLog(t("log.resumed"));
    } else {
      addLog(t("log.stopRequested"), true);
    }
  } catch (error) {
    addLog(error.message, true);
  }
}

async function organize() {
  const folder = folderValue();
  if (!folder) {
    addLog(t("log.needOrganizeFolder"), true, null, true);
    return;
  }
  setBusy(true);
  try {
    const result = await api("/api/organize", organizePayload(folder));
    addLog(t("log.organizeDone", result), false, result.preview, true);
  } catch (error) {
    addLog(error.message, true, null, true);
  } finally {
    setBusy(false);
  }
}

async function pickFolder() {
  setBusy(true);
  try {
    const result = await api("/api/pick-folder", {});
    folderInput.value = result.folder;
    state.folder = result.folder;
    addLog(t("log.folderPicked", { folder: result.folder }));
  } catch (error) {
    addLog(error.message, true, null, true);
  } finally {
    setBusy(false);
  }
}

async function openFolder() {
  const folder = folderValue();
  if (!folder) {
    addLog(t("log.needFolderToOpen"), true, null, true);
    return;
  }
  setBusy(true);
  try {
    const result = await api("/api/open-folder", { folder });
    addLog(t("log.folderOpened", { folder: result.opened }));
  } catch (error) {
    addLog(error.message, true, null, true);
  } finally {
    setBusy(false);
  }
}

themeToggleBtn.addEventListener("click", toggleTheme);
toggleSettingsBtn.addEventListener("click", () => {
  const opening = advancedPanel.hidden;
  advancedPanel.hidden = !opening;
  toggleSettingsBtn.setAttribute("aria-expanded", opening ? "true" : "false");
  toggleSettingsBtn.classList.toggle("is-open", opening);
});
tabMatchesBtn.addEventListener("click", () => switchTab("matches"));
tabLogBtn.addEventListener("click", () => switchTab("log"));
browseBtn.addEventListener("click", pickFolder);
openFolderBtn.addEventListener("click", openFolder);
folderInput.addEventListener("input", updateActionState);
languageSelect.addEventListener("change", (event) => changeLanguage(event.target.value));
policyPreset.addEventListener("change", () => applyPreset(policyPreset.value));
presetButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!btn.disabled) applyPreset(btn.dataset.preset);
  });
});
analyzeBtn.addEventListener("click", analyze);
pauseAnalyzeBtn.addEventListener("click", () => {
  controlAnalyze(state.analyzeState === "paused" ? "resume" : "pause");
});
stopAnalyzeBtn.addEventListener("click", () => controlAnalyze("stop"));
organizeBtn.addEventListener("click", organize);
clearLogBtn.addEventListener("click", clearLogs);

resultSearchInput.addEventListener("input", (event) => {
  state.searchQuery = event.target.value;
  if (state.candidates.length) renderCandidates(state.candidates);
});

reasonFilterChips.forEach((chip) => {
  chip.addEventListener("click", () => {
    state.reasonFilter = chip.dataset.reason;
    reasonFilterChips.forEach((btn) => {
      btn.classList.toggle("is-active", btn === chip);
    });
    if (state.candidates.length) renderCandidates(state.candidates);
  });
});

sizeFilterEnabled.addEventListener("change", markCustom);
staticFilterEnabled.addEventListener("change", markCustom);
emptyFilterEnabled.addEventListener("change", markCustom);
retentionFilterEnabled.addEventListener("change", markCustom);
thresholdInput.addEventListener("input", markCustom);
retentionDaysInput.addEventListener("input", markCustom);
staticThresholdInput.addEventListener("input", markCustom);
organizeGranularity.addEventListener("change", markCustom);
extensionInput.addEventListener("input", markCustom);
protectedKeywordsInput.addEventListener("input", markCustom);

extensionInput.value = commonExtensions;
const savedLanguage = normalizeLanguage(localStorage.getItem("videoCleanupLanguage") || "zh");
languageSelect.value = savedLanguage;
applyLanguage(savedLanguage);
applyPreset("balanced");
checkHealth();
updateActionState();
