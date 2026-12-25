/* 中言工坊 —— 前端逻辑
   纯原生 JS，无任何外部依赖，断网也能用。 */

const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const KEYWORDS = ["否则如果", "否则", "如果", "设", "当", "循环", "从", "到", "步长",
  "遍历", "函数", "返回", "跳出", "继续", "真", "假", "空", "且", "或", "非",
  "并且", "或者", "不", "全局"];

const BUILTINS = ["打印", "输出", "不换行打印", "输入", "长度", "转整数", "转小数", "转文本",
  "取整", "绝对值", "平方根", "随机", "范围", "追加", "删除", "包含", "查找", "排序",
  "求和", "最大", "最小", "反转", "随机打乱", "是整数", "是文本", "是列表", "是空", "退出"];

const state = {
  files: [],
  current: null,
  dirty: false,
  tab: "output",
  examples: [],
};

/* ---------------- 工具 ---------------- */
function toast(text, isErr = false) {
  const el = $("#toast");
  el.textContent = text;
  el.className = "toast" + (isErr ? " err" : "");
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, 2200);
}

function esc(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

async function api(path, body) {
  const res = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  let data;
  try {
    data = await res.json();
  } catch (e) {
    throw new Error("服务没有返回有效数据（是不是已经关掉了？）");
  }
  return data;
}

/* ---------------- 高亮 ---------------- */
const RE_COM = /#[^\n]*|\/\/[^\n]*|\/\*[\s\S]*?\*\//y;
const RE_STR = /"(?:[^"\\\n]|\\.)*"?|'(?:[^'\\\n]|\\.)*'?|“[^”\n]*”?|『[^』\n]*』?/y;
const RE_NUM = /\d+(?:\.\d+)?/y;
const RE_ID = /[\p{L}_][\p{L}\p{N}_]*/yu;

function highlight(code) {
  let out = "";
  let i = 0;
  const n = code.length;
  while (i < n) {
    const ch = code[i];

    RE_COM.lastIndex = i;
    if (ch === "#" || (ch === "/" && (code[i + 1] === "/" || code[i + 1] === "*"))) {
      const m = RE_COM.exec(code);
      if (m && m.index === i) {
        out += `<span class="tok-com">${esc(m[0])}</span>`;
        i += m[0].length;
        continue;
      }
    }

    if (ch === '"' || ch === "'" || ch === "“" || ch === "『") {
      RE_STR.lastIndex = i;
      const m = RE_STR.exec(code);
      if (m && m.index === i) {
        out += `<span class="tok-str">${esc(m[0])}</span>`;
        i += m[0].length;
        continue;
      }
    }

    if (ch >= "0" && ch <= "9") {
      RE_NUM.lastIndex = i;
      const m = RE_NUM.exec(code);
      if (m && m.index === i) {
        out += `<span class="tok-num">${esc(m[0])}</span>`;
        i += m[0].length;
        continue;
      }
    }

    RE_ID.lastIndex = i;
    const word = RE_ID.exec(code);
    if (word && word.index === i) {
      const w = word[0];
      let cls = "tok-id";
      if (KEYWORDS.includes(w)) cls = "tok-kw";
      else if (BUILTINS.includes(w)) cls = "tok-fn";
      out += `<span class="${cls}">${esc(w)}</span>`;
      i += w.length;
      continue;
    }

    if ("+-*/%^=<>!&|(){}[],;:.".includes(ch)) {
      out += `<span class="tok-op">${esc(ch)}</span>`;
    } else {
      out += esc(ch);
    }
    i += 1;
  }
  return out + "\n";
}

/* ---------------- 编辑器 ---------------- */
const codeEl = () => $("#code");

function refreshEditor() {
  const code = codeEl().value;
  $("#hl").innerHTML = highlight(code);
  const lines = code.split("\n").length;
  const cur = currentLine();
  let g = "";
  for (let i = 1; i <= lines; i++) {
    g += `<div class="${i === cur ? "cur" : ""}">${i}</div>`;
  }
  $("#gutter").innerHTML = g;
  syncScroll();
}

function syncScroll() {
  const ta = codeEl();
  $("#hl").scrollTop = ta.scrollTop;
  $("#hl").scrollLeft = ta.scrollLeft;
  $("#gutter").style.transform = `translateY(${-ta.scrollTop}px)`;
}

function currentLine() {
  const ta = codeEl();
  return ta.value.slice(0, ta.selectionStart).split("\n").length;
}

function currentPos() {
  const ta = codeEl();
  const before = ta.value.slice(0, ta.selectionStart);
  const line = before.split("\n").length;
  const col = before.length - before.lastIndexOf("\n");
  return { line, col };
}

function updateStatus() {
  const { line, col } = currentPos();
  $("#st-pos").textContent = `第 ${line} 行 第 ${col} 列`;
  $("#st-file").textContent = (state.current || "未命名.zy") + (state.dirty ? " *" : "");
  $("#st-backend").textContent = "后端：解释器 / C / 汇编";
}

function markDirty(v = true) {
  state.dirty = v;
  $("#dirty").hidden = !v;
  updateStatus();
}

/* ---------------- 文件管理 ---------------- */
function loadStore() {
  try {
    const raw = localStorage.getItem("zhongyan.files");
    if (raw) state.files = JSON.parse(raw);
  } catch (e) { state.files = []; }
  if (!state.files.length) {
    state.files = [{
      name: "未命名.zy",
      code: '# 欢迎来到中言工坊\n# 按 F5 就能运行\n\n设 名字 = "同学"\n打印("你好，", 名字, "！")\n\n循环 i 从 1 到 4 {\n    打印(i, "的平方是", i * i)\n}\n',
    }];
  }
}

function saveStore() {
  localStorage.setItem("zhongyan.files", JSON.stringify(state.files));
}

function renderFiles() {
  const ul = $("#file-list");
  ul.innerHTML = "";
  state.files.forEach((f, idx) => {
    const li = document.createElement("li");
    li.className = f.name === state.current ? "active" : "";
    li.innerHTML = `<span class="ico2">◇</span><span class="name">${esc(f.name)}</span><span class="x" title="删除">✕</span>`;
    li.onclick = (e) => {
      if (e.target.classList.contains("x")) {
        if (state.files.length === 1) { toast("至少留一个程序"); return; }
        state.files.splice(idx, 1);
        if (state.current === f.name) state.current = state.files[0].name;
        saveStore(); renderFiles(); openFile(state.current);
        return;
      }
      openFile(f.name);
    };
    ul.appendChild(li);
  });
}

function openFile(name) {
  const f = state.files.find((x) => x.name === name);
  if (!f) return;
  openBuffer(name, f.code);
}

/* 打开一段代码缓冲：name 可以还不是“我的程序”里的文件（示例预览） */
function openBuffer(name, code) {
  state.current = name;
  codeEl().value = code;
  $("#filename").textContent = name;
  markDirty(false);
  refreshEditor();
  renderFiles();
  updateStatus();
}

/* 一旦真的修改/保存，就把当前缓冲收进“我的程序” */
function ensureFileEntry() {
  if (!state.current) return;
  if (state.files.some((f) => f.name === state.current)) return;
  state.files.push({ name: state.current, code: codeEl().value });
  saveStore();
  renderFiles();
}

function newFile() {
  let n = 1;
  while (state.files.some((f) => f.name === `程序${n}.zy`)) n++;
  const name = `程序${n}.zy`;
  state.files.push({ name, code: '# 新程序\n\n打印("你好，中言！")\n' });
  saveStore();
  renderFiles();
  openFile(name);
}

function saveFile() {
  ensureFileEntry();
  const f = state.files.find((x) => x.name === state.current);
  if (!f) return;
  f.code = codeEl().value;
  saveStore();
  markDirty(false);
  toast("已保存到本机");
}

/* ---------------- 运行 / 构建 ---------------- */
function setPane(name) {
  state.tab = name;
  $$(".ptab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".pane").forEach((p) => p.classList.toggle("active", p.id === "pane-" + name));
}

function showProblems(errors) {
  const ul = $("#pane-problems");
  ul.innerHTML = "";
  $("#problem-count").hidden = errors.length === 0;
  $("#problem-count").textContent = errors.length;
  if (!errors.length) {
    ul.innerHTML = '<li style="background:rgba(61,220,151,.07);border-color:rgba(61,220,151,.25)"><span class="stage" style="background:rgba(61,220,151,.16);color:#a8f3cf">正常</span><span class="msg">没有发现问题</span></li>';
    return;
  }
  errors.forEach((e) => {
    const li = document.createElement("li");
    const where = e.line ? `第 ${e.line} 行${e.col ? ` 第 ${e.col} 列` : ""}` : "";
    li.innerHTML = `<span class="stage">${esc(e.stage || "错误")}</span>
      <div><div class="msg">${esc(e.message)}</div>
      <div class="sub">${esc(where)}${e.hint ? " · " + esc(e.hint) : ""}</div></div>`;
    li.onclick = () => {
      setPane("problems");
      jumpTo(e.line, e.col);
    };
    ul.appendChild(li);
  });
}

function jumpTo(line, col) {
  if (!line) return;
  const ta = codeEl();
  const lines = ta.value.split("\n");
  let pos = 0;
  for (let i = 0; i < Math.min(line - 1, lines.length); i++) pos += lines[i].length + 1;
  pos += Math.max(0, (col || 1) - 1);
  ta.focus();
  ta.setSelectionRange(pos, pos);
  const lineH = 22;
  ta.scrollTop = Math.max(0, (line - 3) * lineH);
  syncScroll();
  refreshEditor();
}

async function doRun() {
  saveFileSilently();
  const t0 = performance.now();
  $("#status-run").textContent = "运行中…";
  try {
    const data = await api("/api/run", {
      code: codeEl().value,
      inputs: $("#stdin").value ? $("#stdin").value.split("\n") : [],
    });
    const ms = Math.round(performance.now() - t0);
    if (data.ok) {
      setPane("output");
      $("#pane-output").textContent = data.output || "（程序没有任何输出）";
      showProblems([]);
      $("#st-info").textContent = `运行完成 · ${ms} ms`;
      $("#st-info").className = "ok";
      $("#status-run").textContent = `✓ ${ms} ms`;
    } else {
      $("#pane-output").textContent = data.output ? data.output + "\n" : "";
      showProblems([data.error]);
      setPane("problems");
      $("#st-info").textContent = "运行出错";
      $("#st-info").className = "err";
      $("#status-run").textContent = "✗ 出错";
      jumpTo(data.error.line, data.error.col);
    }
  } catch (e) {
    toast(e.message, true);
  }
}

function saveFileSilently() {
  ensureFileEntry();
  const f = state.files.find((x) => x.name === state.current);
  if (!f) return;
  f.code = codeEl().value;
  saveStore();
}

async function doCheck() {
  saveFileSilently();
  try {
    const data = await api("/api/check", { code: codeEl().value });
    if (data.ok) {
      showProblems([]);
      setPane("problems");
      $("#st-info").textContent = data.info;
      $("#st-info").className = "ok";
      toast("检查通过");
    } else {
      showProblems([data.error]);
      setPane("problems");
      $("#st-info").textContent = "检查未通过";
      $("#st-info").className = "err";
      jumpTo(data.error.line, data.error.col);
    }
  } catch (e) {
    toast(e.message, true);
  }
}

async function doBuild() {
  saveFileSilently();
  $("#status-run").textContent = "编译中…";
  setPane("output");
  $("#pane-output").textContent = "正在调用 C 编译器……";
  try {
    const data = await api("/api/build", {
      code: codeEl().value,
      name: (state.current || "程序").replace(/\.zy$/i, ""),
      backend: "c",
    });
    if (data.ok) {
      $("#pane-output").innerHTML =
        `✓ 编译成功：<b>${esc(data.file)}</b>（${data.size}，用时 ${data.ms} ms）\n\n` +
        `<a class="dl" href="${data.url}" download>⤓ 下载可执行文件</a>\n\n` +
        `也可以直接双击生成的文件运行。\n（控制台窗口里显示中文，需要系统支持 UTF-8，程序已自动切换代码页。）`;
      showProblems([]);
      $("#st-info").textContent = "编译成功";
      $("#st-info").className = "ok";
      $("#status-run").textContent = "✓ 已生成";
    } else {
      $("#pane-output").textContent = (data.log || "") + "\n" + (data.error ? data.error.message : "编译失败");
      if (data.error) showProblems([data.error]);
      setPane("problems");
      $("#st-info").textContent = "编译失败";
      $("#st-info").className = "err";
      $("#status-run").textContent = "✗ 失败";
      toast(data.error ? data.error.message : "编译失败", true);
    }
  } catch (e) {
    toast(e.message, true);
  }
}

async function loadCodeView(kind) {
  const pane = kind === "c" ? "#pane-c" : "#pane-asm";
  $(pane).textContent = "正在生成……";
  try {
    const data = await api("/api/emit", { code: codeEl().value, kind });
    if (data.ok) {
      $(pane).textContent = data.text;
    } else {
      $(pane).textContent = "生成失败：\n" + (data.error ? data.error.message + "\n\n" + (data.error.hint || "") : "");
    }
  } catch (e) {
    $(pane).textContent = e.message;
  }
}

/* ---------------- 示例 ---------------- */
async function loadExamples() {
  try {
    const data = await api("/api/examples");
    state.examples = data.items || [];
  } catch (e) { state.examples = []; }
  const ul = $("#example-list");
  ul.innerHTML = "";
  state.examples.forEach((ex) => {
    const li = document.createElement("li");
    li.innerHTML = `<span class="ico2">▸</span><span class="name">${esc(ex.name)}</span>`;
    li.onclick = () => {
      const name = ex.name.replace(/\.zy$/i, "") + ".zy";
      const exist = state.files.find((f) => f.name === name);
      // 示例先以“预览”方式打开：只有真正动键盘改过，才会进“我的程序”
      openBuffer(name, exist ? exist.code : ex.code);
      toast("已载入示例，改一改就是你的程序");
    };
    ul.appendChild(li);
  });
}

async function loadBuiltins() {
  try {
    const data = await api("/api/builtins");
    const tbody = $("#builtin-table").querySelector("tbody");
    tbody.innerHTML = (data.items || []).map((b) =>
      `<tr><td>${esc(b.名称)}</td><td>${esc(b.说明)}</td><td>${esc(b.示例)}</td></tr>`).join("");
  } catch (e) { /* 忽略 */ }
}

/* ---------------- 事件绑定 ---------------- */
function bind() {
  const ta = codeEl();
  ta.addEventListener("input", () => { ensureFileEntry(); markDirty(true); refreshEditor(); });
  ta.addEventListener("scroll", syncScroll);
  ta.addEventListener("click", () => { refreshEditor(); updateStatus(); });
  ta.addEventListener("keyup", () => { updateStatus(); });
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Tab") {
      e.preventDefault();
      const s = ta.selectionStart, t = ta.selectionEnd;
      ta.value = ta.value.slice(0, s) + "    " + ta.value.slice(t);
      ta.selectionStart = ta.selectionEnd = s + 4;
      markDirty(true);
      refreshEditor();
    }
    // 回车自动缩进：跟着上一行的缩进；上一行以 { 结尾则再多一格
    if (e.key === "Enter" && !e.shiftKey && ta.selectionStart === ta.selectionEnd) {
      const pos = ta.selectionStart;
      const before = ta.value.slice(0, pos);
      const lineStart = before.lastIndexOf("\n") + 1;
      const line = before.slice(lineStart);
      const head = (line.match(/^[ \t]*/) || [""])[0];
      const extra = /\{\s*$/.test(line) ? "    " : "";
      if (head || extra) {
        e.preventDefault();
        const ins = "\n" + head + extra;
        ta.value = ta.value.slice(0, pos) + ins + ta.value.slice(pos);
        ta.selectionStart = ta.selectionEnd = pos + ins.length;
        markDirty(true);
        refreshEditor();
      }
    }
  });

  $("#btn-run").onclick = doRun;
  $("#btn-build").onclick = doBuild;
  $("#btn-check").onclick = doCheck;
  $("#btn-save").onclick = saveFile;
  $("#btn-new").onclick = newFile;
  $("#btn-add").onclick = newFile;
  $("#btn-open").onclick = () => $("#file-input").click();
  $("#file-input").onchange = (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const name = file.name.endsWith(".zy") ? file.name : file.name + ".zy";
      state.files.push({ name, code: reader.result });
      saveStore(); renderFiles(); openFile(name);
      toast("已打开 " + name);
    };
    reader.readAsText(file, "utf-8");
    e.target.value = "";
  };

  $("#btn-help").onclick = () => { $("#drawer").hidden = false; $("#drawer-mask").hidden = false; };
  $("#btn-close-drawer").onclick = closeDrawer;
  $("#drawer-mask").onclick = closeDrawer;

  $("#btn-clear").onclick = () => { $("#pane-output").textContent = ""; };
  $("#btn-collapse").onclick = () => {
    const p = $("#panel");
    p.classList.toggle("collapsed");
    $("#btn-collapse").textContent = p.classList.contains("collapsed") ? "▴" : "▾";
  };

  $$(".ptab").forEach((b) => {
    b.onclick = () => {
      setPane(b.dataset.tab);
      if (b.dataset.tab === "c" || b.dataset.tab === "asm") loadCodeView(b.dataset.tab);
    };
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "F5") { e.preventDefault(); doRun(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") { e.preventDefault(); doBuild(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); saveFile(); }
    else if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); doRun(); }
    else if (e.key === "Escape") closeDrawer();
  });

  window.addEventListener("resize", syncScroll);
}

function closeDrawer() {
  $("#drawer").hidden = true;
  $("#drawer-mask").hidden = true;
}

/* ---------------- 启动 ---------------- */
(async function boot() {
  loadStore();
  renderFiles();
  openFile(state.files[0].name);
  bind();
  refreshEditor();
  updateStatus();
  await Promise.all([loadExamples(), loadBuiltins()]);
  try {
    const info = await api("/api/info");
    $("#st-version").textContent = `中言 ${info.version}`;
    const ccEl = $("#st-cc");
    if (ccEl) {
      if (info.cc) {
        const ver = (info.cc_version || "").trim();
        ccEl.textContent = `编译器：${info.cc_label || info.cc}${ver ? " " + ver : ""}`;
        ccEl.title = `构建 exe 使用：${info.cc}`;
      } else {
        ccEl.textContent = "编译器：未找到（构建 exe 不可用）";
        $("#status-run").textContent = "提示：没找到 C 编译器，运行可用，构建 exe 不可用";
      }
    }
  } catch (e) {
    toast("没有连上中言服务：请用“中言工坊”启动器打开，而不是直接双击 index.html", true);
  }
})();

/* ---------------- 心跳：让后台知道窗口还开着 ---------------- */
/* 为什么要它：Windows 上 Edge 已在运行时，启动器的 --app 子进程会立刻退出，
   只看子进程就会误判“用户关了窗口”。界面每 4 秒报个到，后台就知道该不该退出。 */
(function zhongyanHeartbeat() {
  const beat = () => { fetch("/api/ping", { cache: "no-store" }).catch(() => {}); };
  beat();
  setInterval(beat, 4000);
  window.addEventListener("pagehide", () => {
    try { navigator.sendBeacon("/api/close", ""); } catch (e) {}
  });
})();
