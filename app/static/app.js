const state = {
  folder: "",
  candidates: [],
  allEntries: [],
  diagnostics: null,
  entriesTruncated: false,
  lastResult: null,
  searchQuery: "",
  reasonFilter: "all",
  sortBy: "path",
  activeTab: "matches",
  selectedPaths: new Set(),
  visibleItems: [],
  previewIndex: -1,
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
const tabAllBtn = document.getElementById("tabAllBtn");
const tabLogBtn = document.getElementById("tabLogBtn");
const matchesPanel = document.getElementById("matchesPanel");
const logPanel = document.getElementById("logPanel");
const tableToolbar = document.getElementById("tableToolbar");
const logToolbar = document.getElementById("logToolbar");
const tableCountBadge = document.getElementById("tableCountBadge");
const allCountBadge = document.getElementById("allCountBadge");
const logCountBadge = document.getElementById("logCountBadge");
const diagnosticBanner = document.getElementById("diagnosticBanner");
const selectionBar = document.getElementById("selectionBar");
const selectionInfo = document.getElementById("selectionInfo");
const selectAllCheckbox = document.getElementById("selectAllCheckbox");
const clearSelectionBtn = document.getElementById("clearSelectionBtn");
const exportSelectionBtn = document.getElementById("exportSelectionBtn");
const batchDeletePlanBtn = document.getElementById("batchDeletePlanBtn");
const previewModal = document.getElementById("previewModal");
const previewTitle = document.getElementById("previewTitle");
const previewMeta = document.getElementById("previewMeta");
const previewVideo = document.getElementById("previewVideo");
const previewFallback = document.getElementById("previewFallback");
const previewFallbackOpenBtn = document.getElementById("previewFallbackOpenBtn");
const previewPath = document.getElementById("previewPath");
const previewPrevBtn = document.getElementById("previewPrevBtn");
const previewNextBtn = document.getElementById("previewNextBtn");
const previewCounter = document.getElementById("previewCounter");
const previewToggleSelectBtn = document.getElementById("previewToggleSelectBtn");
const previewRevealBtn = document.getElementById("previewRevealBtn");
const previewOpenExternalBtn = document.getElementById("previewOpenExternalBtn");
const closePreviewBtn = document.getElementById("closePreviewBtn");
const deletePlanModal = document.getElementById("deletePlanModal");
const deletePlanSummary = document.getElementById("deletePlanSummary");
const deletePlanPaths = document.getElementById("deletePlanPaths");
const copyDeletePlanBtn = document.getElementById("copyDeletePlanBtn");
const downloadDeletePlanBtn = document.getElementById("downloadDeletePlanBtn");
const revealFirstSelectedBtn = document.getElementById("revealFirstSelectedBtn");
const closeDeletePlanBtn = document.getElementById("closeDeletePlanBtn");
const closeDeletePlanOkBtn = document.getElementById("closeDeletePlanOkBtn");
const resultSearchInput = document.getElementById("resultSearchInput");
const sortSelect = document.getElementById("sortSelect");
const reasonFilterChips = Array.from(document.querySelectorAll("#reasonFilterChips .chip"));
const sizeFilterEnabled = document.getElementById("sizeFilterEnabled");
const sizeOperatorSelect = document.getElementById("sizeOperatorSelect");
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
    "summary.size": "{op} {value} MB",
    "summary.empty": "空文件",
    "summary.retention": "超 {days} 天",
    "summary.static": "静止画面",
    "summary.archiveOnly": "不标记清理",
    "summary.granularityDay": "按日归档",
    "summary.granularityMonth": "按月归档",
    "summary.customTag": "自定义",
    "rule.size": "文件大小",
    "op.lte": "≤ 小于等于",
    "op.gte": "≥ 大于等于",
    "rule.empty": "空文件（0 B / 录制失败）",
    "rule.retention": "超过保留天数",
    "rule.static": "首尾帧静止（需 ffmpeg）",
    "ruleReason.empty": "空文件",
    "ruleReason.old": "过期",
    "ruleReason.size": "大小",
    "ruleReason.static": "静止",
    "status.protected": "已保护",
    "status.unmatched": "未命中",
    "panel.allTitle": "全部视频",
    "sort.path": "按路径",
    "sort.sizeDesc": "大小：大到小",
    "sort.sizeAsc": "大小：小到大",
    "sort.dateDesc": "日期：新到旧",
    "sort.dateAsc": "日期：旧到新",
    "diag.sizeRange": "大小分布：最小 {min} MB · 中位数 {median} MB · 最大 {max} MB",
    "diag.allProtected": "已扫描的 {total} 个视频全部命中路径保护词（{keywords}），因此未列入命中。",
    "diag.allLarger": "已扫描 {total} 个视频，最小文件为 {min} MB，全部大于当前阈值 {threshold} MB。",
    "diag.allSmaller": "已扫描 {total} 个视频，最大文件为 {max} MB，全部小于当前阈值 {threshold} MB。",
    "diag.noneMatched": "已扫描 {total} 个视频，当前规则下暂无命中项。",
    "diag.switchToGte": "改为筛选 ≥ {threshold} MB",
    "diag.switchToLte": "改为筛选 ≤ {threshold} MB",
    "diag.viewAll": "查看全部 {total} 个视频",
    "diag.truncated": "列表仅展示前 {entries} 条分析结果和前 {matches} 条命中。统计覆盖所有已分析视频，搜索和排序仅作用于已展示的记录。请缩小目录范围或修改规则后重新分析。",
    "diag.rescan": "扫描范围或保护设置已变更，请重新分析。当前仍显示上次扫描结果。",
    "diag.needRescanStatic": "开启「首尾帧静止」需要重新点击「开始分析」以调用 ffmpeg 检测。",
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
    "table.actions": "操作",
    "table.suggestedFolder": "建议归档目录",
    "action.preview": "预览",
    "action.reveal": "访达",
    "action.openPlayer": "系统播放器打开",
    "action.clearSelection": "取消全选",
    "action.exportList": "导出路径清单",
    "action.batchDeletePlan": "核对清单",
    "action.prev": "← 上一条",
    "action.next": "下一条 →",
    "action.selectThis": "勾选此视频",
    "action.unselectThis": "取消勾选",
    "action.copyPaths": "复制全部路径",
    "action.revealFirst": "在访达中定位首项",
    "action.close": "关闭",
    "selection.summary": "已勾选 {count} 个视频 · 共 {size}",
    "preview.unsupported": "浏览器无法直接解码该视频格式（如 HEVC / .dav），可点击下方用系统播放器打开。",
    "deletePlan.title": "已选视频清单",
    "deletePlan.note": "此清单仅用于人工核对，不能作为删除依据或执行授权。原片不会被修改。",
    "log.copied": "已复制 {count} 条视频路径到剪贴板。",
    "log.exported": "已导出 {count} 条选中路径清单。",
    "log.fileRevealed": "已在访达中定位：{path}",
    "log.fileOpened": "已用系统播放器打开：{path}",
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
    "summary.size": "{op} {value} MB",
    "summary.empty": "Empty",
    "summary.retention": "> {days}d",
    "summary.static": "Static",
    "summary.archiveOnly": "No cleanup flags",
    "summary.granularityDay": "By day",
    "summary.granularityMonth": "By month",
    "summary.customTag": "Custom",
    "rule.size": "File size",
    "op.lte": "≤ At or below",
    "op.gte": "≥ At or above",
    "rule.empty": "Empty files (0 B / failed)",
    "rule.retention": "Older than retention days",
    "rule.static": "Static first/last frame (ffmpeg)",
    "ruleReason.empty": "Empty",
    "ruleReason.old": "Expired",
    "ruleReason.size": "Size",
    "ruleReason.static": "Static",
    "status.protected": "Protected",
    "status.unmatched": "Not matched",
    "panel.allTitle": "All videos",
    "sort.path": "By path",
    "sort.sizeDesc": "Size: largest",
    "sort.sizeAsc": "Size: smallest",
    "sort.dateDesc": "Date: newest",
    "sort.dateAsc": "Date: oldest",
    "diag.sizeRange": "Size range: min {min} MB · median {median} MB · max {max} MB",
    "diag.allProtected": "All {total} scanned videos matched protected path keywords ({keywords}).",
    "diag.allLarger": "Scanned {total} videos; smallest is {min} MB, all above {threshold} MB.",
    "diag.allSmaller": "Scanned {total} videos; largest is {max} MB, all below {threshold} MB.",
    "diag.noneMatched": "Scanned {total} videos; none matched the current rules.",
    "diag.switchToGte": "Switch to ≥ {threshold} MB",
    "diag.switchToLte": "Switch to ≤ {threshold} MB",
    "diag.viewAll": "View all {total} videos",
    "diag.truncated": "Showing the first {entries} records and {matches} matches. Totals cover all analyzed videos. Search and sorting cover displayed rows only. Narrow the folder or change rules and scan again.",
    "diag.rescan": "Scope or protection settings changed. Scan again to update the displayed results.",
    "diag.needRescanStatic": "Click Analyze again to run ffmpeg static-frame detection.",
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
    "table.actions": "Actions",
    "table.suggestedFolder": "Suggested Folder",
    "action.preview": "Preview",
    "action.reveal": "Finder",
    "action.openPlayer": "Open in Player",
    "action.clearSelection": "Clear Selection",
    "action.exportList": "Export Paths",
    "action.batchDeletePlan": "Review List",
    "action.prev": "← Prev",
    "action.next": "Next →",
    "action.selectThis": "Select Video",
    "action.unselectThis": "Unselect",
    "action.copyPaths": "Copy Paths",
    "action.revealFirst": "Reveal First in Finder",
    "action.close": "Close",
    "selection.summary": "Selected {count} videos · {size}",
    "preview.unsupported": "Browser cannot decode this video format (e.g. HEVC / .dav). Open it in the system player instead.",
    "deletePlan.title": "Selected Videos",
    "deletePlan.note": "This list is for manual review only. It cannot authorize deletion. Original files remain unchanged.",
    "log.copied": "Copied {count} paths to clipboard.",
    "log.exported": "Exported {count} selected paths.",
    "log.fileRevealed": "Revealed in Finder: {path}",
    "log.fileOpened": "Opened in system player: {path}",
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
  "大小比较方向无效": "Invalid size comparison operator",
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
    size: true, sizeOperator: "lte", threshold: 0.5, empty: true, retention: false,
    retentionDays: 365, static: false, staticThreshold: 1.2, granularity: "day",
  },
  balanced: {
    size: true, sizeOperator: "lte", threshold: 1.0, empty: true, retention: false,
    retentionDays: 180, static: false, staticThreshold: 2.0, granularity: "day",
  },
  storage: {
    size: true, sizeOperator: "lte", threshold: 3.0, empty: true, retention: true,
    retentionDays: 180, static: true, staticThreshold: 2.0, granularity: "month",
  },
  archive: {
    size: false, sizeOperator: "lte", threshold: 1.0, empty: false, retention: false,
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
  const validTab = tab === "log" || tab === "all" ? tab : "matches";
  state.activeTab = validTab;
  const isMatches = validTab === "matches";
  const isAll = validTab === "all";
  const isLog = validTab === "log";
  tabMatchesBtn.classList.toggle("is-active", isMatches);
  tabMatchesBtn.setAttribute("aria-selected", isMatches ? "true" : "false");
  tabAllBtn.classList.toggle("is-active", isAll);
  tabAllBtn.setAttribute("aria-selected", isAll ? "true" : "false");
  tabLogBtn.classList.toggle("is-active", isLog);
  tabLogBtn.setAttribute("aria-selected", isLog ? "true" : "false");
  matchesPanel.hidden = isLog;
  logPanel.hidden = !isLog;
  const activeItems = isAll ? state.allEntries : state.candidates;
  tableToolbar.hidden = isLog || !activeItems.length;
  reasonFilterChips.forEach((chip) => {
    chip.hidden = isAll;
  });
  logToolbar.hidden = !isLog;
  if (!isLog && state.hasAnalysis) {
    renderDiagnosticBanner();
    renderActiveTable();
  }
  updateSelectionUI();
}

function updateRuleSummary() {
  const parts = [];
  if (policyPreset.value === "custom") {
    parts.push(t("summary.customTag"));
  }
  if (sizeFilterEnabled.checked) {
    const opSymbol = sizeOperatorSelect.value === "gte" ? "≥" : "≤";
    parts.push(t("summary.size", { op: opSymbol, value: thresholdInput.value || "1.0" }));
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
  if (state.hasAnalysis || state.candidates.length || state.allEntries.length) {
    renderDiagnosticBanner();
    renderActiveTable();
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
  if (sizeMb < 1 / 1024) return `${Math.round(sizeMb * 1048576)} B`;
  if (sizeMb < 0.01) return `${Math.round(sizeMb * 1024)} KB`;
  return `${sizeMb.toFixed(2)} MB`;
}

function formatTotalSize(summary, matches = []) {
  const gb = Number(summary.match_size_gb || 0);
  if (gb > 0) return `${gb} GB`;
  const totalMb = matches.reduce((sum, item) => sum + item.size_bytes, 0) / 1048576;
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
  if (item.is_protected) {
    const kws = (item.protect_reasons || []).slice(0, 2).join(", ");
    return `<div class="reason-stack"><span class="tag reason-pill is-protected">${escapeHtml(t("status.protected"))}${kws ? `: ${escapeHtml(kws)}` : ""}</span></div>`;
  }
  const reasons = item.match_reasons || [];
  if (!reasons.length) {
    return `<div class="reason-stack"><span class="tag reason-pill is-unmatched">${escapeHtml(t("status.unmatched"))}</span></div>`;
  }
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
    size_operator: sizeOperatorSelect.value,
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
  folderInput.disabled = busy;
  [sizeFilterEnabled, emptyFilterEnabled, retentionFilterEnabled, staticFilterEnabled].forEach((box) => {
    box.disabled = busy;
  });
  browseBtn.disabled = busy;
  openFolderBtn.disabled = busy || !hasFolder;
  analyzeBtn.disabled = busy || !hasFolder;
  organizeBtn.disabled = busy || !hasFolder;
  pauseAnalyzeBtn.disabled = !canPause;
  stopAnalyzeBtn.disabled = !canStop;
  thresholdInput.disabled = busy || !sizeFilterEnabled.checked;
  sizeOperatorSelect.disabled = busy || !sizeFilterEnabled.checked;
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
  state.visibleItems = [];
  if (key !== "table.noFilter") {
    if (state.activeTab === "matches") {
      state.candidates = [];
      tableCountBadge.hidden = true;
    }
    tableToolbar.hidden = true;
  }
  updateSelectionUI();
  candidateTable.innerHTML = `<tr class="empty-row"><td colspan="6">${escapeHtml(t(key))}</td></tr>`;
}

function canSelect(item) {
  return item && !state.requiresRescan && !item.is_protected && !/[\r\n]/.test(item.path);
}

function selectedEntriesList() {
  const byPath = new Map();
  state.allEntries.forEach((item) => byPath.set(item.path, item));
  state.candidates.forEach((item) => byPath.set(item.path, item));
  const list = [];
  state.selectedPaths.forEach((p) => {
    const item = byPath.get(p);
    if (canSelect(item)) list.push(item);
  });
  return list;
}

function updateSelectionUI() {
  const selected = selectedEntriesList();
  const count = selected.length;
  if (count === 0) {
    selectionBar.hidden = true;
  } else {
    const totalMb = selected.reduce((sum, item) => sum + item.size_bytes, 0) / 1048576;
    selectionInfo.textContent = t("selection.summary", { count, size: formatSize(totalMb) });
    selectionBar.hidden = state.activeTab === "log";
  }
  const visible = state.visibleItems.filter(canSelect);
  selectAllCheckbox.disabled = !visible.length;
  if (!visible.length) {
    selectAllCheckbox.checked = false;
    selectAllCheckbox.indeterminate = false;
  } else {
    const selectedVisible = visible.filter((item) => state.selectedPaths.has(item.path)).length;
    selectAllCheckbox.checked = selectedVisible === visible.length;
    selectAllCheckbox.indeterminate = selectedVisible > 0 && selectedVisible < visible.length;
  }
  if (!previewModal.hidden && state.previewIndex >= 0 && state.visibleItems[state.previewIndex]) {
    const current = state.visibleItems[state.previewIndex];
    const isSel = state.selectedPaths.has(current.path);
    previewToggleSelectBtn.disabled = !canSelect(current);
    previewToggleSelectBtn.textContent = isSel ? t("action.unselectThis") : t("action.selectThis");
    previewToggleSelectBtn.classList.toggle("primary", isSel);
  }
}

async function revealFileInFinder(item) {
  try {
    await api("/api/reveal-file", { media_id: item.media_id });
    addLog(t("log.fileRevealed", { path: item.path }));
  } catch (error) {
    addLog(error.message, true, null, true);
  }
}

async function openFileInPlayer(item) {
  try {
    await api("/api/open-file", { media_id: item.media_id });
    addLog(t("log.fileOpened", { path: item.path }));
  } catch (error) {
    addLog(error.message, true, null, true);
  }
}

function openPreviewAt(index) {
  const items = state.visibleItems || [];
  if (index < 0 || index >= items.length) return;
  state.previewIndex = index;
  const item = items[index];
  const { name } = splitPath(item.path);
  previewTitle.textContent = name;
  previewMeta.textContent = `${formatSize(item.size_bytes / 1048576)} · ${item.inferred_date || ""} · ${item.device_hint || ""}`;
  previewPath.textContent = item.path;
  previewCounter.textContent = `${index + 1} / ${items.length}`;
  previewPrevBtn.disabled = index <= 0;
  previewNextBtn.disabled = index >= items.length - 1;
  previewFallback.hidden = true;
  previewVideo.hidden = false;
  previewVideo.src = `/api/media?media_id=${encodeURIComponent(item.media_id)}`;
  previewVideo.load();
  previewModal.hidden = false;
  updateSelectionUI();
}

function closePreviewModal() {
  previewVideo.pause();
  previewVideo.removeAttribute("src");
  previewVideo.load();
  previewModal.hidden = true;
  state.previewIndex = -1;
}

function exportSelectedPaths() {
  const selected = selectedEntriesList();
  if (!selected.length) return;
  const content = selected.map((item) => item.path).join("\n") + "\n";
  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `selected-videos-${new Date().toISOString().slice(0, 10)}.txt`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  addLog(t("log.exported", { count: selected.length }));
}

function openDeletePlanModal() {
  const selected = selectedEntriesList();
  if (!selected.length) return;
  const totalMb = selected.reduce((sum, item) => sum + item.size_bytes, 0) / 1048576;
  deletePlanSummary.textContent = t("selection.summary", { count: selected.length, size: formatSize(totalMb) });
  deletePlanPaths.value = selected.map((item) => item.path).join("\n");
  deletePlanModal.hidden = false;
}

function closeDeletePlanModal() {
  deletePlanModal.hidden = true;
}

function sortEntries(items) {
  const copy = items.slice();
  switch (state.sortBy) {
    case "size_desc":
      copy.sort((a, b) => (b.size_bytes || 0) - (a.size_bytes || 0));
      break;
    case "size_asc":
      copy.sort((a, b) => (a.size_bytes || 0) - (b.size_bytes || 0));
      break;
    case "date_desc":
      copy.sort((a, b) => String(b.modified_at || "").localeCompare(String(a.modified_at || "")));
      break;
    case "date_asc":
      copy.sort((a, b) => String(a.modified_at || "").localeCompare(String(b.modified_at || "")));
      break;
    default:
      copy.sort((a, b) => String(a.path || "").localeCompare(String(b.path || "")));
      break;
  }
  return copy;
}

function filteredCandidates(items, applyReasonFilter = true) {
  const query = state.searchQuery.trim().toLowerCase();
  const reason = state.reasonFilter;
  const filtered = items.filter((item) => {
    if (applyReasonFilter && reason !== "all" && !(item.match_reasons || []).includes(reason)) {
      return false;
    }
    if (!query) return true;
    const haystack = `${item.path || ""} ${item.inferred_date || ""} ${item.suggested_folder || ""} ${item.device_hint || ""}`.toLowerCase();
    return haystack.includes(query);
  });
  return sortEntries(filtered);
}

function renderDiagnosticBanner() {
  const diag = state.diagnostics;
  const analyzed = state.lastResult?.summary.analyzed_count || 0;
  if (!state.hasAnalysis || !diag || analyzed === 0) {
    diagnosticBanner.hidden = true;
    diagnosticBanner.innerHTML = "";
    return;
  }
  const matchCount = state.candidates.length;
  if (state.entriesTruncated || state.requiresRescan) {
    diagnosticBanner.classList.add("is-warn");
    diagnosticBanner.textContent = t(state.entriesTruncated ? "diag.truncated" : "diag.rescan", {
      entries: state.allEntries.length, matches: matchCount,
    });
    diagnosticBanner.hidden = false;
    return;
  }
  const protectedCount = state.allEntries.filter((e) => e.is_protected).length;
  const threshold = Number(thresholdInput.value) || 1.0;
  const op = sizeOperatorSelect.value;
  let notice = "";
  const actions = [];

  if (matchCount === 0) {
    if (protectedCount === analyzed) {
      const topKws = Object.keys(diag.protected_keyword_hits || {}).slice(0, 4).join("、");
      notice = t("diag.allProtected", { total: analyzed, keywords: topKws || "—" });
    } else if (sizeFilterEnabled.checked && op === "lte" && diag.size_min_mb > threshold) {
      notice = t("diag.allLarger", { total: analyzed, min: diag.size_min_mb, threshold });
      actions.push(`<button type="button" class="sm-btn" data-diag-action="switch-gte">${escapeHtml(t("diag.switchToGte", { threshold }))}</button>`);
    } else if (sizeFilterEnabled.checked && op === "gte" && diag.size_max_mb < threshold) {
      notice = t("diag.allSmaller", { total: analyzed, max: diag.size_max_mb, threshold });
      actions.push(`<button type="button" class="sm-btn" data-diag-action="switch-lte">${escapeHtml(t("diag.switchToLte", { threshold }))}</button>`);
    } else {
      notice = t("diag.noneMatched", { total: analyzed });
    }
    if (state.activeTab !== "all") {
      actions.push(`<button type="button" class="sm-btn" data-diag-action="view-all">${escapeHtml(t("diag.viewAll", { total: analyzed }))}</button>`);
    }
  }

  const staticHint =
    staticFilterEnabled.checked && state.allEntries.some((e) => !e.is_protected && !e.static_checked)
      ? `<div class="diag-row">${escapeHtml(t("diag.needRescanStatic"))}</div>`
      : "";

  const bucketsHtml = (diag.size_buckets || [])
    .map((b) => `<span class="diag-pill">${escapeHtml(b.label)} <strong>${b.count}</strong></span>`)
    .join("");

  diagnosticBanner.classList.toggle("is-warn", matchCount === 0);
  diagnosticBanner.innerHTML = `
    ${notice ? `<div class="diag-row"><strong>${escapeHtml(notice)}</strong></div>` : ""}
    ${staticHint}
    <div class="diag-row">
      <span>${escapeHtml(t("diag.sizeRange", { min: diag.size_min_mb, median: diag.size_median_mb, max: diag.size_max_mb }))}</span>
      <div class="diag-buckets">${bucketsHtml}</div>
    </div>
    ${actions.length ? `<div class="diag-actions">${actions.join("")}</div>` : ""}
  `;
  diagnosticBanner.hidden = false;
}

function renderActiveTable() {
  const isAll = state.activeTab === "all";
  const items = isAll ? state.allEntries : state.candidates;
  tableCountBadge.hidden = !state.hasAnalysis && !state.candidates.length;
  tableCountBadge.textContent = String(state.candidates.length);
  allCountBadge.hidden = !state.allEntries.length;
  allCountBadge.textContent = String(state.allEntries.length);
  if (state.activeTab === "log") {
    return;
  }
  if (!items.length) {
    setCandidateEmpty(state.hasAnalysis ? "table.empty" : state.candidateEmptyKey || "table.empty");
    return;
  }
  const visible = filteredCandidates(items, !isAll);
  if (!isAll) {
    tableCountBadge.textContent = visible.length === items.length ? String(items.length) : `${visible.length}/${items.length}`;
  } else {
    allCountBadge.textContent = visible.length === items.length ? String(items.length) : `${visible.length}/${items.length}`;
  }
  tableToolbar.hidden = false;
  reasonFilterChips.forEach((chip) => {
    chip.hidden = isAll;
  });

  if (!visible.length) {
    setCandidateEmpty("table.noFilter");
    return;
  }

  state.visibleItems = visible;
  candidateTable.innerHTML = visible
    .map((item, idx) => {
      const { name, dir } = splitPath(item.path);
      const ext = item.extension || "";
      const device = item.device_hint || t("device.generic");
      const meta = [ext, device, item.modified_at].filter(Boolean).join(" · ");
      const checked = state.selectedPaths.has(item.path) ? "checked" : "";
      return `
        <tr data-index="${idx}">
          <td class="check-cell">
            <input type="checkbox" class="row-checkbox" data-index="${idx}" ${canSelect(item) ? checked : "disabled"} aria-label="${escapeHtml(name)}" />
          </td>
          <td>
            <div class="file-main">
              <button type="button" class="file-name-btn" data-row-action="preview" data-index="${idx}">${escapeHtml(name)}</button>
              <div class="file-sub">${escapeHtml(meta)}${dir ? ` · ${escapeHtml(dir)}` : ""}</div>
            </div>
          </td>
          <td class="size-cell">${formatSize(item.size_bytes / 1048576)}</td>
          <td>${formatReasons(item)}</td>
          <td class="subtle">${escapeHtml(item.inferred_date)}</td>
          <td>
            <div class="row-actions">
              <button type="button" class="sm-btn" data-row-action="preview" data-index="${idx}">${escapeHtml(t("action.preview"))}</button>
              <button type="button" class="sm-btn" data-row-action="reveal" data-index="${idx}">${escapeHtml(t("action.reveal"))}</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");
  updateSelectionUI();
}

function renderCandidates(items) {
  revealResults();
  state.candidates = items;
  renderActiveTable();
}

function applyAnalysisResult(result) {
  state.hasAnalysis = true;
  state.lastResult = result;
  state.requiresRescan = false;
  state.allEntries = Array.isArray(result.entries) ? result.entries : result.matches || [];
  state.entriesTruncated = Boolean(result.entries_truncated);
  state.diagnostics = result.diagnostics || null;
  state.candidates = result.matches || [];
  state.allEntries.forEach((entry) => { entry.originalProtection = entry.protect_reasons; });
  updateMetrics(result.summary, state.candidates);
  revealResults();
  renderDiagnosticBanner();
  renderActiveTable();
}

function recomputeClientFilter() {
  if (!state.hasAnalysis || !state.allEntries.length || state.busy) {
    return;
  }
  const original = state.lastResult.options;
  const extensions = extensionInput.value.trim().toLowerCase().split(/[\s,;，；]+/)
    .filter(Boolean).map((ext) => ext.startsWith(".") ? ext : "." + ext);
  state.requiresRescan = state.entriesTruncated
    || (staticFilterEnabled.checked && !original.use_static_filter)
    || [...new Set(extensions)].sort().join() !== original.extensions.join()
    || organizeGranularity.value !== original.organize_granularity
    || protectedKeywordsInput.value !== state.scannedKeywords;
  if (state.requiresRescan) {
    state.selectedPaths.clear();
    renderDiagnosticBanner();
    renderActiveTable();
    return;
  }
  const thresholdMb = Number(thresholdInput.value);
  const thresholdBytes = Number.isFinite(thresholdMb) && thresholdMb > 0 ? Math.floor(thresholdMb * 1024 * 1024) : 0;
  const op = sizeOperatorSelect.value === "gte" ? "gte" : "lte";
  const useSize = sizeFilterEnabled.checked;
  const useEmpty = emptyFilterEnabled.checked;
  const useRetention = retentionFilterEnabled.checked;
  const retentionDays = Number(retentionDaysInput.value) || 180;
  const useStatic = staticFilterEnabled.checked;
  const staticThreshold = Number(staticThresholdInput.value);
  const nextMatches = [];
  let protectedCount = 0;
  let organizeCount = 0;
  let matchBytes = 0;
  const keywordHits = Object.create(null);

  state.allEntries.forEach((entry) => {
    const protectReasons = entry.originalProtection;
    const isProtected = protectReasons.length > 0;
    const matchReasons = [];
    if (useEmpty && entry.size_bytes === 0) {
      matchReasons.push("empty");
    }
    if (useSize && entry.size_bytes > 0 && thresholdBytes > 0) {
      if (op === "gte" ? entry.size_bytes >= thresholdBytes : entry.size_bytes <= thresholdBytes) {
        matchReasons.push("size");
      }
    }
    if (useRetention && entry.age_seconds > retentionDays * 86400) {
      matchReasons.push("old");
    }
    if (useStatic && !isProtected && entry.static_score != null && Number.isFinite(staticThreshold) && entry.static_score <= staticThreshold) {
      matchReasons.push("static");
    }
    entry.protect_reasons = protectReasons;
    entry.is_protected = isProtected;
    entry.match_reasons = isProtected ? [] : matchReasons;
    entry.is_match = entry.match_reasons.length > 0;
    if (isProtected) {
      protectedCount += 1;
      protectReasons.forEach((kw) => {
        keywordHits[kw] = (keywordHits[kw] || 0) + 1;
      });
    } else {
      if (entry.needs_organize) organizeCount += 1;
      if (entry.is_match) {
        nextMatches.push(entry);
        matchBytes += Number(entry.size_bytes || 0);
      }
    }
  });

  state.candidates = nextMatches;
  if (state.diagnostics) {
    state.diagnostics = {
      ...state.diagnostics,
      protected_keyword_hits: keywordHits,
      unmatched_count: state.allEntries.length - protectedCount - nextMatches.length,
    };
  }
  const baseSummary = (state.lastResult && state.lastResult.summary) || {};
  const nextSummary = {
    ...baseSummary,
    match_count: nextMatches.length,
    protected_count: protectedCount,
    organize_count: organizeCount,
    match_size_gb: Number((matchBytes / (1024 * 1024 * 1024)).toFixed(2)),
  };
  updateMetrics(nextSummary, nextMatches);
  renderDiagnosticBanner();
  renderActiveTable();
}

function applyPreset(name) {
  const preset = presets[name];
  if (!preset) return;
  state.applyingPreset = true;
  policyPreset.value = name;
  sizeFilterEnabled.checked = preset.size;
  sizeOperatorSelect.value = preset.sizeOperator || "lte";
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
  recomputeClientFilter();
}

function markCustom() {
  if (!state.applyingPreset) {
    policyPreset.value = "custom";
    syncPresetCards();
  }
  updateActionState();
  recomputeClientFilter();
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

function resetResults() {
  state.hasAnalysis = false;
  state.candidates = [];
  state.allEntries = [];
  state.selectedPaths.clear();
  state.visibleItems = [];
  state.diagnostics = null;
  diagnosticBanner.hidden = true;
  selectionBar.hidden = true;
  allCountBadge.hidden = true;
  state.lastProgress = null;
  state.lastResult = null;
  progressBand.hidden = true;
  statsBand.hidden = true;
  tableCountBadge.hidden = true;
  setCandidateEmpty("table.empty");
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
    resetResults();
    revealResults();
    switchTab("matches");
    setCandidateEmpty("table.analyzing");
    addLog(t("log.analyzeStarted"));
    const status = await api("/api/analyze/start", analysisPayload(folder));
    state.folder = folder;
    state.scannedKeywords = protectedKeywordsInput.value;
    state.currentAnalyzeJob = status.job_id;
    renderProgress(status);
    pollAnalyze(status.job_id);
  } catch (error) {
    setCandidateEmpty("log.analyzeFailed");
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
      applyAnalysisResult(status.result);
      addLog(t("log.analyzeDone", status.result.summary));
      state.currentAnalyzeJob = null;
      setBusy(false);
      return;
    }
    if (status.state === "error") {
      setCandidateEmpty("log.analyzeFailed");
      addLog(status.error ? localizeServerError(status.error) : t("log.analyzeFailed"), true, null, true);
      state.currentAnalyzeJob = null;
      setBusy(false);
      return;
    }
    if (status.state === "stopped") {
      applyAnalysisResult(status.result);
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
    if (jobId !== state.currentAnalyzeJob) return;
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
    resetResults();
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
tabAllBtn.addEventListener("click", () => switchTab("all"));
tabLogBtn.addEventListener("click", () => switchTab("log"));
selectAllCheckbox.addEventListener("change", () => {
  const checked = selectAllCheckbox.checked;
  state.visibleItems.filter(canSelect).forEach((item) => {
    if (checked) {
      state.selectedPaths.add(item.path);
    } else {
      state.selectedPaths.delete(item.path);
    }
  });
  candidateTable.querySelectorAll(".row-checkbox").forEach((box) => {
    box.checked = checked && !box.disabled;
  });
  updateSelectionUI();
});
candidateTable.addEventListener("change", (event) => {
  const box = event.target.closest(".row-checkbox");
  if (!box) return;
  const item = state.visibleItems[Number(box.dataset.index)];
  if (!canSelect(item)) return;
  const path = item.path;
  if (box.checked) {
    state.selectedPaths.add(path);
  } else {
    state.selectedPaths.delete(path);
  }
  updateSelectionUI();
});
candidateTable.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-row-action]");
  if (!btn) return;
  const idx = Number(btn.dataset.index);
  const item = state.visibleItems[idx];
  if (!item) return;
  if (btn.dataset.rowAction === "preview") {
    openPreviewAt(idx);
  } else if (btn.dataset.rowAction === "reveal") {
    revealFileInFinder(item);
  }
});
clearSelectionBtn.addEventListener("click", () => {
  state.selectedPaths.clear();
  candidateTable.querySelectorAll(".row-checkbox").forEach((box) => {
    box.checked = false;
  });
  updateSelectionUI();
});
exportSelectionBtn.addEventListener("click", exportSelectedPaths);
batchDeletePlanBtn.addEventListener("click", openDeletePlanModal);
closePreviewBtn.addEventListener("click", closePreviewModal);
previewModal.addEventListener("click", (event) => {
  if (event.target === previewModal) closePreviewModal();
});
previewPrevBtn.addEventListener("click", () => openPreviewAt(state.previewIndex - 1));
previewNextBtn.addEventListener("click", () => openPreviewAt(state.previewIndex + 1));
previewToggleSelectBtn.addEventListener("click", () => {
  const item = state.visibleItems[state.previewIndex];
  if (!canSelect(item)) return;
  if (state.selectedPaths.has(item.path)) {
    state.selectedPaths.delete(item.path);
  } else {
    state.selectedPaths.add(item.path);
  }
  renderActiveTable();
  updateSelectionUI();
});
previewRevealBtn.addEventListener("click", () => {
  const item = state.visibleItems[state.previewIndex];
  if (item) revealFileInFinder(item);
});
previewOpenExternalBtn.addEventListener("click", () => {
  const item = state.visibleItems[state.previewIndex];
  if (item) openFileInPlayer(item);
});
previewFallbackOpenBtn.addEventListener("click", () => {
  const item = state.visibleItems[state.previewIndex];
  if (item) openFileInPlayer(item);
});
previewVideo.addEventListener("error", () => {
  if (!previewModal.hidden && previewVideo.getAttribute("src")) {
    previewVideo.hidden = true;
    previewFallback.hidden = false;
  }
});
closeDeletePlanBtn.addEventListener("click", closeDeletePlanModal);
closeDeletePlanOkBtn.addEventListener("click", closeDeletePlanModal);
deletePlanModal.addEventListener("click", (event) => {
  if (event.target === deletePlanModal) closeDeletePlanModal();
});
copyDeletePlanBtn.addEventListener("click", async () => {
  const selected = selectedEntriesList();
  if (!selected.length) return;
  try {
    await navigator.clipboard.writeText(deletePlanPaths.value);
    addLog(t("log.copied", { count: selected.length }));
  } catch {
    deletePlanPaths.select();
    document.execCommand("copy");
    addLog(t("log.copied", { count: selected.length }));
  }
});
downloadDeletePlanBtn.addEventListener("click", exportSelectedPaths);
revealFirstSelectedBtn.addEventListener("click", () => {
  const selected = selectedEntriesList();
  if (selected.length) revealFileInFinder(selected[0]);
});
document.addEventListener("keydown", (event) => {
  if (!previewModal.hidden) {
    if (event.key === "Escape") closePreviewModal();
    else if (event.key === "ArrowLeft") openPreviewAt(state.previewIndex - 1);
    else if (event.key === "ArrowRight") openPreviewAt(state.previewIndex + 1);
  } else if (!deletePlanModal.hidden && event.key === "Escape") {
    closeDeletePlanModal();
  }
});
diagnosticBanner.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-diag-action]");
  if (!btn) return;
  const action = btn.dataset.diagAction;
  if (action === "switch-gte") {
    sizeOperatorSelect.value = "gte";
    sizeFilterEnabled.checked = true;
    markCustom();
  } else if (action === "switch-lte") {
    sizeOperatorSelect.value = "lte";
    sizeFilterEnabled.checked = true;
    markCustom();
  } else if (action === "view-all") {
    switchTab("all");
  }
});
browseBtn.addEventListener("click", pickFolder);
openFolderBtn.addEventListener("click", openFolder);
folderInput.addEventListener("input", () => {
  if (state.folder !== folderValue()) resetResults();
  updateActionState();
});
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
  if (state.hasAnalysis) renderActiveTable();
});

sortSelect.addEventListener("change", (event) => {
  state.sortBy = event.target.value;
  if (state.hasAnalysis) renderActiveTable();
});

reasonFilterChips.forEach((chip) => {
  chip.addEventListener("click", () => {
    state.reasonFilter = chip.dataset.reason;
    reasonFilterChips.forEach((btn) => {
      btn.classList.toggle("is-active", btn === chip);
    });
    if (state.hasAnalysis) renderActiveTable();
  });
});

sizeFilterEnabled.addEventListener("change", markCustom);
sizeOperatorSelect.addEventListener("change", markCustom);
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
