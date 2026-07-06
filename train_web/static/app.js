"use strict";

/* ────────────────────────────────────────────────────────────
 * API 클라이언트
 * 계약 참고: .superpowers/sdd/task-6-report.md "Actual API routes"
 * login/register 응답 키는 `token` (access_token 아님).
 * ──────────────────────────────────────────────────────────── */
const API = {
  token: localStorage.getItem("token") || null,

  async req(method, path, body) {
    const headers = { "Content-Type": "application/json" };
    if (this.token) headers.Authorization = `Bearer ${this.token}`;
    let r;
    try {
      r = await fetch(path, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch (e) {
      throw new Error("서버에 연결할 수 없습니다");
    }
    let data = {};
    try {
      data = await r.json();
    } catch (e) {
      data = {};
    }
    // 401은 앱 JWT 문제(미들웨어가 body.code로 표시: TOKEN_REQUIRED/TOKEN_INVALID)일
    // 때만 로그아웃한다. rail 계정 미설정/비번오류 등도 401을 반환하지만 그건
    // code가 없으므로 아래 !r.ok 분기로 떨어져 인라인 에러로만 표시된다.
    if (r.status === 401 && (data.code === "TOKEN_REQUIRED" || data.code === "TOKEN_INVALID")) {
      const wasLoggedIn = !!this.token;
      this.logout();
      throw new Error(wasLoggedIn ? "로그인이 필요합니다" : "인증 실패");
    }
    if (!r.ok) {
      const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data);
      throw new Error(detail || `오류 ${r.status}`);
    }
    return data;
  },
  get(p) { return this.req("GET", p); },
  post(p, b) { return this.req("POST", p, b); },
  put(p, b) { return this.req("PUT", p, b); },
  del(p) { return this.req("DELETE", p); },

  setSession(token, user) {
    this.token = token;
    localStorage.setItem("token", token);
    localStorage.setItem("user", JSON.stringify(user));
    state.user = user;
  },
  logout() {
    this.token = null;
    localStorage.removeItem("token");
    localStorage.removeItem("user");
    state.user = null;
    closeAllSockets();
    if (location.hash !== "#/login") location.hash = "#/login";
  },
};

const state = {
  user: JSON.parse(localStorage.getItem("user") || "null"),
  stationsCache: null, // {SRT:[...], KTX:[...]}
};

/* ── 공통 유틸 ── */

const view = document.getElementById("view");

function h(html) { view.innerHTML = html; }

function toast(msg, ok = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "toast" + (ok ? " ok" : "");
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.hidden = true; }, 3500);
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function fmtTime(hhmmss) {
  if (!hhmmss || hhmmss.length < 4) return hhmmss || "";
  return `${hhmmss.slice(0, 2)}:${hhmmss.slice(2, 4)}`;
}
function fmtDate(yyyymmdd) {
  if (!yyyymmdd || yyyymmdd.length < 8) return yyyymmdd || "";
  return `${yyyymmdd.slice(0, 4)}-${yyyymmdd.slice(4, 6)}-${yyyymmdd.slice(6, 8)}`;
}
function toDateInputValue(yyyymmdd) {
  if (!yyyymmdd || yyyymmdd.length < 8) return "";
  return `${yyyymmdd.slice(0, 4)}-${yyyymmdd.slice(4, 6)}-${yyyymmdd.slice(6, 8)}`;
}
function fromDateInputValue(v) {
  return v ? v.replaceAll("-", "") : "";
}
function toTimeInputValue(hhmmss) {
  if (!hhmmss || hhmmss.length < 4) return "12:00";
  return `${hhmmss.slice(0, 2)}:${hhmmss.slice(2, 4)}`;
}
function fromTimeInputValue(v) {
  if (!v) return "120000";
  return v.replace(":", "") + "00";
}
function todayYYYYMMDD() {
  const d = new Date();
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}${mm}${dd}`;
}

function wsUrl(taskId) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws/macro/${taskId}`;
}

/* ── 라우터 ── */

const routes = {};
let currentCleanup = null;
const PUBLIC_ROUTES = ["#/login", "#/register"];

function setCleanup(fn) { currentCleanup = fn; }

function currentPath() {
  return (location.hash || "#/search").split("?")[0];
}

function navigate() {
  if (currentCleanup) { try { currentCleanup(); } catch (e) { /* noop */ } currentCleanup = null; }

  const path = currentPath();
  updateChrome(path);

  if (!API.token && !PUBLIC_ROUTES.includes(path)) {
    location.hash = "#/login";
    return;
  }
  if (API.token && PUBLIC_ROUTES.includes(path)) {
    location.hash = "#/search";
    return;
  }
  if (path === "#/admin" && (!state.user || state.user.role !== "admin")) {
    location.hash = "#/search";
    return;
  }

  const fn = routes[path] || (API.token ? routes["#/search"] : routes["#/login"]);
  fn();
}

function updateChrome(path) {
  const nav = document.getElementById("bottom-nav");
  const badge = document.getElementById("user-badge");
  const adminLink = document.getElementById("nav-admin");

  if (!API.token || PUBLIC_ROUTES.includes(path)) {
    nav.hidden = true;
    badge.innerHTML = "";
    return;
  }
  nav.hidden = false;
  adminLink.hidden = !(state.user && state.user.role === "admin");

  nav.querySelectorAll("a").forEach((a) => {
    a.classList.toggle("active", a.dataset.route === path);
  });

  const nickname = state.user ? escapeHtml(state.user.nickname) : "";
  badge.innerHTML = `${nickname} <span class="logout-link" id="logout-btn">로그아웃</span>`;
  const logoutBtn = document.getElementById("logout-btn");
  if (logoutBtn) logoutBtn.addEventListener("click", () => API.logout());
}

window.addEventListener("hashchange", navigate);
window.addEventListener("load", boot);

/* 앱 부팅 시 토큰이 있으면 서버 기준 최신 사용자 정보(GET /api/user/me)로
 * state.user + localStorage를 갱신한다. localStorage 캐시만 믿으면 강등된
 * (admin -> user) 계정이 재승격 전 캐시로 관리자 탭을 계속 보게 되는 문제가
 * 있었음(요구사항 4). 401(TOKEN_REQUIRED/TOKEN_INVALID)은 API.req가 이미
 * logout() 처리하므로 여기서는 그 외 오류만 무시하고 진행한다. */
async function boot() {
  if (API.token) {
    try {
      const me = await API.get("/api/user/me");
      const freshUser = {
        id: me.id,
        username: me.username,
        nickname: me.nickname,
        role: me.role,
      };
      state.user = freshUser;
      localStorage.setItem("user", JSON.stringify(freshUser));
    } catch (e) {
      // TOKEN_REQUIRED/TOKEN_INVALID already triggered logout() inside
      // API.req(); other errors (network, 403 pending/rejected) just fall
      // through and render with whatever cached state.user we have.
    }
  }
  navigate();
}

/* ────────────────────────────────────────────────────────────
 * 로그인 / 가입   POST /api/user/login, /api/user/register
 * ──────────────────────────────────────────────────────────── */

routes["#/login"] = function renderLogin() {
  h(`
    <div class="auth-card card">
      <h2>로그인</h2>
      <form id="login-form">
        <label>아이디
          <input name="username" autocomplete="username" required>
        </label>
        <label>비밀번호
          <input name="password" type="password" autocomplete="current-password" required>
        </label>
        <div id="login-error" class="error-text"></div>
        <button type="submit">로그인</button>
      </form>
      <p class="hint">계정이 없으신가요? <a href="#/register">회원가입</a></p>
    </div>
  `);

  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const errEl = document.getElementById("login-error");
    errEl.textContent = "";
    try {
      const data = await API.post("/api/user/login", {
        username: fd.get("username"),
        password: fd.get("password"),
      });
      API.setSession(data.token, data.user);
      location.hash = "#/search";
    } catch (err) {
      errEl.textContent = err.message;
    }
  });
};

routes["#/register"] = function renderRegister() {
  h(`
    <div class="auth-card card">
      <h2>회원가입</h2>
      <form id="register-form">
        <label>아이디 (3자 이상)
          <input name="username" minlength="3" maxlength="30" required>
        </label>
        <label>닉네임
          <input name="nickname" maxlength="30" required>
        </label>
        <label>비밀번호 (6자 이상)
          <input name="password" type="password" minlength="6" required>
        </label>
        <div id="register-error" class="error-text"></div>
        <div id="register-ok" class="ok-text"></div>
        <button type="submit">가입하기</button>
      </form>
      <p class="hint">이미 계정이 있으신가요? <a href="#/login">로그인</a></p>
    </div>
  `);

  document.getElementById("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const errEl = document.getElementById("register-error");
    const okEl = document.getElementById("register-ok");
    errEl.textContent = "";
    okEl.textContent = "";
    try {
      const data = await API.post("/api/user/register", {
        username: fd.get("username"),
        password: fd.get("password"),
        nickname: fd.get("nickname"),
      });
      if (data.status === "approved" && data.token) {
        // 첫 번째 가입자 = 자동 관리자, 즉시 로그인 처리
        API.setSession(data.token, data.user);
        toast("관리자 계정으로 가입되었습니다", true);
        location.hash = "#/search";
      } else {
        okEl.textContent = data.message || "가입 완료. 관리자 승인을 기다려주세요.";
        e.target.reset();
      }
    } catch (err) {
      errEl.textContent = err.message;
    }
  });
};

/* ────────────────────────────────────────────────────────────
 * 검색 #/search
 * GET /api/trains/stations, GET /api/settings/defaults/{rail_type}
 * POST /api/trains/search, POST /api/macro/start
 * ──────────────────────────────────────────────────────────── */

const searchState = {
  railType: "SRT",
  trains: [],
  selected: new Set(),
};

routes["#/search"] = async function renderSearch() {
  h(`<div class="empty-state">불러오는 중...</div>`);
  try {
    if (!state.stationsCache) {
      state.stationsCache = await API.get("/api/trains/stations");
    }
    const defaults = await API.get(`/api/settings/defaults/${searchState.railType}`);
    drawSearchForm(defaults);
  } catch (err) {
    h(`<div class="card"><p class="error-text">${escapeHtml(err.message)}</p></div>`);
  }
};

function drawSearchForm(defaults) {
  const stations = state.stationsCache[searchState.railType] || [];
  const dateVal = defaults.date ? toDateInputValue(defaults.date) : toDateInputValue(todayYYYYMMDD());
  const timeVal = toTimeInputValue(defaults.time);

  h(`
    <h2>열차 검색</h2>
    <div class="card">
      <div class="radio-row">
        <label class="radio-row"><input type="radio" name="rail" value="SRT" ${searchState.railType === "SRT" ? "checked" : ""}> SRT</label>
        <label class="radio-row"><input type="radio" name="rail" value="KTX" ${searchState.railType === "KTX" ? "checked" : ""}> KTX</label>
      </div>
      <form id="search-form">
        <div class="row">
          <label>출발역
            <select name="departure">
              ${stations.map((s) => `<option value="${escapeHtml(s)}" ${s === defaults.departure ? "selected" : ""}>${escapeHtml(s)}</option>`).join("")}
            </select>
          </label>
          <label>도착역
            <select name="arrival">
              ${stations.map((s) => `<option value="${escapeHtml(s)}" ${s === defaults.arrival ? "selected" : ""}>${escapeHtml(s)}</option>`).join("")}
            </select>
          </label>
        </div>
        <div class="row">
          <label>날짜
            <input type="date" name="date" value="${dateVal}" required>
          </label>
          <label>시각 (이후)
            <input type="time" name="time" value="${timeVal}" required>
          </label>
        </div>
        <h3>승객</h3>
        <div class="row">
          <label>성인
            <input type="number" name="adult" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${defaults.adult ?? 1}">
          </label>
          <label>어린이
            <input type="number" name="child" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${defaults.child ?? 0}">
          </label>
        </div>
        <div class="row">
          <label>경로우대
            <input type="number" name="senior" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${defaults.senior ?? 0}">
          </label>
          <label>중증장애인
            <input type="number" name="disability1to3" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${defaults.disability1to3 ?? 0}">
          </label>
          <label>경증장애인
            <input type="number" name="disability4to6" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${defaults.disability4to6 ?? 0}">
          </label>
        </div>
        <button type="submit">열차 검색</button>
      </form>
    </div>
    <div id="search-error" class="error-text"></div>
    <div id="train-results"></div>
  `);

  view.querySelectorAll('input[name="rail"]').forEach((r) => {
    r.addEventListener("change", async (e) => {
      searchState.railType = e.target.value;
      searchState.trains = [];
      searchState.selected.clear();
      routes["#/search"]();
    });
  });

  document.getElementById("search-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const errEl = document.getElementById("search-error");
    errEl.textContent = "";
    const passengers = {
      adult: Number(fd.get("adult")) || 0,
      child: Number(fd.get("child")) || 0,
      senior: Number(fd.get("senior")) || 0,
      disability1to3: Number(fd.get("disability1to3")) || 0,
      disability4to6: Number(fd.get("disability4to6")) || 0,
    };
    const payload = {
      rail_type: searchState.railType,
      departure: fd.get("departure"),
      arrival: fd.get("arrival"),
      date: fromDateInputValue(fd.get("date")),
      time: fromTimeInputValue(fd.get("time")),
      passengers,
    };
    try {
      const data = await API.post("/api/trains/search", payload);
      searchState.trains = data.trains || [];
      searchState.selected.clear();
      drawTrainResults();
    } catch (err) {
      errEl.textContent = err.message;
      document.getElementById("train-results").innerHTML = "";
    }
  });

  drawTrainResults();
}

function drawTrainResults() {
  const box = document.getElementById("train-results");
  if (!box) return;
  if (searchState.trains.length === 0) {
    box.innerHTML = `<div class="empty-state">검색 결과가 없습니다. 위에서 조건을 입력하고 검색하세요.</div>`;
    return;
  }
  box.innerHTML = `
    <div class="card">
      <h3>검색 결과 (${searchState.trains.length}건) — 매크로로 예매할 열차를 선택하세요</h3>
      ${searchState.trains.map((t, i) => `
        <label class="train-item">
          <input type="checkbox" class="train-check" data-idx="${i}" ${searchState.selected.has(i) ? "checked" : ""}>
          <div class="info">
            <div class="display">${escapeHtml(t.dep_time ? fmtTime(t.dep_time) : "")} → ${escapeHtml(t.arr_time ? fmtTime(t.arr_time) : "")}  ${escapeHtml(t.train_name || "")} ${escapeHtml(t.train_number || "")}</div>
            <div class="seats">
              일반석: <span class="${t.general_available ? "seat-ok" : "seat-no"}">${escapeHtml(t.general_seat_state || "-")}</span> · 특실: <span class="${t.special_available ? "seat-ok" : "seat-no"}">${escapeHtml(t.special_seat_state || "-")}</span>
              ${t.standby_available ? ' · <b class="seat-ok">예약대기 가능</b>' : ""} · 소요 ${t.duration_minutes ?? "?"}분
            </div>
          </div>
        </label>
      `).join("")}
      <form id="macro-start-form">
        <div class="row">
          <label>좌석 유형
            <select name="seat_type">
              <option value="GENERAL_FIRST">일반실 우선</option>
              <option value="GENERAL_ONLY">일반실만</option>
              <option value="SPECIAL_FIRST">특실 우선</option>
              <option value="SPECIAL_ONLY">특실만</option>
            </select>
          </label>
        </div>
        <label class="checkbox-row"><input type="checkbox" name="auto_pay"> 예매 성공 시 자동 결제 (설정에 카드 등록 필요)</label>
        <div id="macro-start-error" class="error-text"></div>
        <button type="submit" id="macro-start-btn" disabled>선택한 열차로 매크로 시작 (0개 선택됨)</button>
      </form>
    </div>
  `;

  box.querySelectorAll(".train-check").forEach((cb) => {
    cb.addEventListener("change", (e) => {
      const idx = Number(e.target.dataset.idx);
      if (e.target.checked) searchState.selected.add(idx);
      else searchState.selected.delete(idx);
      const btn = document.getElementById("macro-start-btn");
      btn.disabled = searchState.selected.size === 0;
      btn.textContent = `선택한 열차로 매크로 시작 (${searchState.selected.size}개 선택됨)`;
    });
  });

  document.getElementById("macro-start-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const errEl = document.getElementById("macro-start-error");
    errEl.textContent = "";
    const formEl = document.getElementById("search-form");
    const sfd = new FormData(formEl);
    const passengers = {
      adult: Number(sfd.get("adult")) || 0,
      child: Number(sfd.get("child")) || 0,
      senior: Number(sfd.get("senior")) || 0,
      disability1to3: Number(sfd.get("disability1to3")) || 0,
      disability4to6: Number(sfd.get("disability4to6")) || 0,
    };
    const payload = {
      rail_type: searchState.railType,
      departure: sfd.get("departure"),
      arrival: sfd.get("arrival"),
      date: fromDateInputValue(sfd.get("date")),
      time: fromTimeInputValue(sfd.get("time")),
      passengers,
      train_indices: Array.from(searchState.selected).sort((a, b) => a - b),
      seat_type: fd.get("seat_type"),
      auto_pay: fd.get("auto_pay") === "on",
    };
    try {
      const data = await API.post("/api/macro/start", payload);
      toast(`매크로 시작됨 (task_id: ${data.task_id.slice(0, 8)}...)`, true);
      searchState.trains = [];
      searchState.selected.clear();
      location.hash = "#/macro";
    } catch (err) {
      errEl.textContent = err.message;
    }
  });
}

/* ────────────────────────────────────────────────────────────
 * 매크로 모니터 #/macro
 * GET /api/macro/active, WS /ws/macro/{task_id}, DELETE /api/macro/{id}
 * ──────────────────────────────────────────────────────────── */

const macroSockets = {}; // task_id -> WebSocket

function closeAllSockets() {
  Object.keys(macroSockets).forEach((id) => {
    try { macroSockets[id].close(); } catch (e) { /* noop */ }
    delete macroSockets[id];
  });
}

routes["#/macro"] = async function renderMacro() {
  h(`<div class="empty-state">불러오는 중...</div>`);
  try {
    const data = await API.get("/api/macro/active");
    drawMacroList(data.tasks || []);
  } catch (err) {
    h(`<div class="card"><p class="error-text">${escapeHtml(err.message)}</p></div>`);
  }
  setCleanup(() => closeAllSockets());
};

function macroStatusLabel(status) {
  const map = {
    pending: "대기 중", running: "검색 중", success: "예매 성공",
    failed: "실패", cancelled: "취소됨",
  };
  return map[status] || status;
}

function drawMacroList(tasks) {
  h(`
    <div style="display:flex; justify-content:space-between; align-items:center;">
      <h2>매크로 모니터</h2>
      <button class="secondary small" id="macro-refresh">새로고침</button>
    </div>
    ${tasks.length === 0
      ? '<div class="empty-state">실행 중인 매크로가 없습니다. 검색 화면에서 매크로를 시작하세요.</div>'
      : `<div id="macro-cards">${tasks.map(taskCardHtml).join("")}</div>`
    }
  `);

  document.getElementById("macro-refresh").addEventListener("click", () => routes["#/macro"]());

  tasks.forEach((t) => {
    bindMacroCard(t.task_id);
    connectMacroSocket(t);
  });
}

function taskCardHtml(t) {
  return `
    <div class="card" id="macro-card-${t.task_id}">
      <div class="list-row">
        <div>
          <b>${escapeHtml(t.rail_type)}</b> ${escapeHtml(t.departure)} → ${escapeHtml(t.arrival)}
          <div style="font-size:0.82rem;color:var(--text-dim)">${escapeHtml(fmtDate(t.date))} ${escapeHtml(fmtTime(t.time))} 이후</div>
        </div>
        <span class="badge ${t.status}" id="macro-badge-${t.task_id}">${macroStatusLabel(t.status)}</span>
      </div>
      <div style="font-size:0.85rem;color:var(--text-dim)" id="macro-meta-${t.task_id}">
        시도 ${t.attempts}회 · 경과 ${t.elapsed}초
      </div>
      <div class="btn-row">
        <button class="danger small" data-cancel="${t.task_id}">매크로 취소</button>
      </div>
      <div class="log-box" id="macro-log-${t.task_id}"></div>
    </div>
  `;
}

function bindMacroCard(taskId) {
  const card = document.getElementById(`macro-card-${taskId}`);
  if (!card) return;
  const cancelBtn = card.querySelector(`[data-cancel="${taskId}"]`);
  cancelBtn.addEventListener("click", async () => {
    cancelBtn.disabled = true;
    try {
      await API.del(`/api/macro/${taskId}`);
      toast("매크로를 취소했습니다", true);
    } catch (err) {
      toast(err.message);
      cancelBtn.disabled = false;
    }
  });
}

function macroLog(taskId, text, isErr = false) {
  const box = document.getElementById(`macro-log-${taskId}`);
  if (!box) return;
  const line = document.createElement("div");
  if (isErr) line.className = "err";
  const ts = new Date().toLocaleTimeString("ko-KR", { hour12: false });
  line.textContent = `[${ts}] ${text}`;
  box.appendChild(line);
  box.scrollTop = box.scrollHeight;
}

function connectMacroSocket(task) {
  if (macroSockets[task.task_id]) return;
  let ws;
  try {
    ws = new WebSocket(wsUrl(task.task_id));
  } catch (e) {
    macroLog(task.task_id, "WebSocket 연결 실패", true);
    return;
  }
  macroSockets[task.task_id] = ws;

  ws.addEventListener("message", (ev) => {
    let data;
    try { data = JSON.parse(ev.data); } catch (e) { return; }
    if (ev.data === "pong") return;

    const badge = document.getElementById(`macro-badge-${task.task_id}`);
    const meta = document.getElementById(`macro-meta-${task.task_id}`);

    if (!data.type) {
      // 최초 접속 시 서버가 보내는 현재 상태 스냅샷 (task_manager.get_status 형태)
      if (badge) { badge.textContent = macroStatusLabel(data.status); badge.className = `badge ${data.status}`; }
      if (meta) meta.textContent = `시도 ${data.attempts}회 · 경과 ${data.elapsed}초`;
      return;
    }

    switch (data.type) {
      case "tick":
        if (badge) { badge.textContent = macroStatusLabel("running"); badge.className = "badge running"; }
        if (meta) meta.textContent = `시도 ${data.attempts}회 · 경과 ${data.elapsed}초`;
        break;
      case "relogin":
        macroLog(task.task_id, data.message || "재로그인");
        break;
      case "error":
        macroLog(task.task_id, data.message || "오류 발생 (재시도 계속)", true);
        break;
      case "success": {
        if (badge) { badge.textContent = "예매 성공"; badge.className = "badge success"; }
        const r = data.reservation || {};
        macroLog(task.task_id, `예매 성공! ${r.train_name || ""} ${r.train_number || ""} ${r.dep_station || ""}→${r.arr_station || ""} (${r.total_cost || 0}원)`);
        toast("매크로 예매 성공!", true);
        const card = document.getElementById(`macro-card-${task.task_id}`);
        const cancelBtn = card && card.querySelector(`[data-cancel="${task.task_id}"]`);
        if (cancelBtn) cancelBtn.disabled = true;
        break;
      }
      case "failed": {
        if (badge) { badge.textContent = "실패"; badge.className = "badge failed"; }
        if (meta && data.attempts !== undefined) meta.textContent = `시도 ${data.attempts}회 · 경과 ${data.elapsed}초`;
        macroLog(task.task_id, data.message || "매크로 실패", true);
        const card = document.getElementById(`macro-card-${task.task_id}`);
        const cancelBtn = card && card.querySelector(`[data-cancel="${task.task_id}"]`);
        if (cancelBtn) cancelBtn.disabled = true;
        break;
      }
      case "cancelled":
        if (badge) { badge.textContent = "취소됨"; badge.className = "badge cancelled"; }
        if (meta && data.attempts !== undefined) meta.textContent = `시도 ${data.attempts}회 · 경과 ${data.elapsed}초`;
        macroLog(task.task_id, "매크로가 취소되었습니다");
        break;
      default:
        macroLog(task.task_id, JSON.stringify(data));
    }
  });

  ws.addEventListener("close", () => { delete macroSockets[task.task_id]; });
  ws.addEventListener("error", () => macroLog(task.task_id, "연결 오류", true));
}

/* ────────────────────────────────────────────────────────────
 * 예약 확인 #/reservations
 * GET /api/reservations/{rail_type}, POST .../pay, DELETE .../{reservation_number}
 * ──────────────────────────────────────────────────────────── */

let reservationRailType = "SRT";

routes["#/reservations"] = async function renderReservations() {
  h(`
    <h2>예약 확인</h2>
    <div class="tabs">
      <button data-rail="SRT" class="${reservationRailType === "SRT" ? "active" : ""}">SRT</button>
      <button data-rail="KTX" class="${reservationRailType === "KTX" ? "active" : ""}">KTX</button>
    </div>
    <div id="reservation-list"><div class="empty-state">불러오는 중...</div></div>
  `);
  view.querySelectorAll(".tabs button").forEach((btn) => {
    btn.addEventListener("click", () => {
      reservationRailType = btn.dataset.rail;
      routes["#/reservations"]();
    });
  });
  await loadReservations();
};

async function loadReservations() {
  const box = document.getElementById("reservation-list");
  try {
    const data = await API.get(`/api/reservations/${reservationRailType}`);
    drawReservations(data.reservations || []);
  } catch (err) {
    box.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p><p class="hint"><a href="#/settings">설정에서 ${escapeHtml(reservationRailType)} 계정 등록하기</a></p>`;
  }
}

function drawReservations(list) {
  const box = document.getElementById("reservation-list");
  if (list.length === 0) {
    box.innerHTML = `<div class="empty-state">예약 내역이 없습니다.</div>`;
    return;
  }
  box.innerHTML = list.map((r, i) => `
    <div class="card">
      <div class="list-row">
        <div>
          <b>${escapeHtml(r.train_name)} ${escapeHtml(r.train_number)}</b>
          <div style="font-size:0.85rem;color:var(--text-dim)">
            ${escapeHtml(r.dep_station)} → ${escapeHtml(r.arr_station)} · ${escapeHtml(fmtDate(r.dep_date))} ${escapeHtml(fmtTime(r.dep_time))}
          </div>
        </div>
        <span class="badge ${r.paid ? "success" : "pending"}">${r.paid ? "결제완료" : "미결제"}</span>
      </div>
      <div style="font-size:0.85rem;">
        요금 ${Number(r.total_cost || 0).toLocaleString()}원 · 좌석 ${r.seat_count}석
        ${r.is_waiting ? ' · <span class="badge pending">예약대기</span>' : ""}
      </div>
      <div class="btn-row">
        ${!r.paid ? `<button class="small" data-pay="${escapeHtml(r.reservation_number)}" data-idx="${i}">결제</button>` : ""}
        <button class="danger small" data-cancel="${escapeHtml(r.reservation_number)}" data-idx="${i}">${r.paid ? "취소/환불" : "취소"}</button>
      </div>
    </div>
  `).join("");

  box.querySelectorAll("[data-pay]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await API.post(`/api/reservations/${reservationRailType}/pay`, { reservation_number: btn.dataset.pay });
        toast("결제되었습니다", true);
        await loadReservations();
      } catch (err) {
        toast(err.message);
        btn.disabled = false;
      }
    });
  });
  box.querySelectorAll("[data-cancel]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("정말 취소/환불하시겠습니까?")) return;
      btn.disabled = true;
      try {
        await API.del(`/api/reservations/${reservationRailType}/${encodeURIComponent(btn.dataset.cancel)}`);
        toast("처리되었습니다", true);
        await loadReservations();
      } catch (err) {
        toast(err.message);
        btn.disabled = false;
      }
    });
  });
}

/* ────────────────────────────────────────────────────────────
 * 설정 #/settings
 * ──────────────────────────────────────────────────────────── */

let settingsTab = "account";
let settingsRail = "SRT"; // 계정/역/기본값 탭에서 공용으로 쓰는 rail_type 선택

routes["#/settings"] = function renderSettings() {
  h(`
    <h2>설정</h2>
    <div class="tabs">
      <button data-tab="account" class="${settingsTab === "account" ? "active" : ""}">계정</button>
      <button data-tab="card" class="${settingsTab === "card" ? "active" : ""}">카드</button>
      <button data-tab="telegram" class="${settingsTab === "telegram" ? "active" : ""}">텔레그램</button>
      <button data-tab="stations" class="${settingsTab === "stations" ? "active" : ""}">역</button>
      <button data-tab="options" class="${settingsTab === "options" ? "active" : ""}">옵션</button>
      <button data-tab="defaults" class="${settingsTab === "defaults" ? "active" : ""}">기본값</button>
    </div>
    <div id="settings-body"><div class="empty-state">불러오는 중...</div></div>
  `);
  view.querySelectorAll(".tabs button").forEach((btn) => {
    btn.addEventListener("click", () => { settingsTab = btn.dataset.tab; renderSettings(); });
  });

  const renderers = {
    account: renderSettingsAccount,
    card: renderSettingsCard,
    telegram: renderSettingsTelegram,
    stations: renderSettingsStations,
    options: renderSettingsOptions,
    defaults: renderSettingsDefaults,
  };
  renderers[settingsTab]();
};

function railSwitcher(onChange) {
  return `
    <div class="radio-row" style="margin-bottom:12px;">
      <label class="radio-row"><input type="radio" name="settings-rail" value="SRT" ${settingsRail === "SRT" ? "checked" : ""}> SRT</label>
      <label class="radio-row"><input type="radio" name="settings-rail" value="KTX" ${settingsRail === "KTX" ? "checked" : ""}> KTX</label>
    </div>
  `;
}
function bindRailSwitcher(rerender) {
  view.querySelectorAll('input[name="settings-rail"]').forEach((r) => {
    r.addEventListener("change", (e) => { settingsRail = e.target.value; rerender(); });
  });
}

// -- 계정 (SRT/KTX 로그인 = POST /api/auth/login) --
async function renderSettingsAccount() {
  const box = document.getElementById("settings-body");
  let status;
  try {
    status = await API.get("/api/auth/status");
  } catch (err) {
    box.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    return;
  }
  box.innerHTML = `
    ${railSwitcher()}
    <div class="card">
      <div class="masked-info">
        ${settingsRail} 상태:
        ${status[settingsRail]?.logged_in
          ? `<span class="badge logged_in">연결됨</span> (아이디: ${escapeHtml(status[settingsRail].id || "")})`
          : '<span class="badge pending">미연결</span>'}
      </div>
      <form id="account-form">
        <label>${settingsRail} 아이디 (또는 이메일)
          <input name="id" required>
        </label>
        <label>${settingsRail} 비밀번호
          <input name="password" type="password" required>
        </label>
        <div id="account-error" class="error-text"></div>
        <div id="account-ok" class="ok-text"></div>
        <button type="submit">저장 및 로그인 확인</button>
      </form>
    </div>
  `;
  bindRailSwitcher(renderSettingsAccount);

  document.getElementById("account-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const errEl = document.getElementById("account-error");
    const okEl = document.getElementById("account-ok");
    errEl.textContent = ""; okEl.textContent = "";
    try {
      const data = await API.post("/api/auth/login", {
        rail_type: settingsRail,
        id: fd.get("id"),
        password: fd.get("password"),
      });
      okEl.textContent = `연결 완료: ${data.user?.name || ""}`;
      toast(`${settingsRail} 계정이 저장되었습니다`, true);
      renderSettingsAccount();
    } catch (err) {
      errEl.textContent = err.message;
    }
  });
}

// -- 카드 --
async function renderSettingsCard() {
  const box = document.getElementById("settings-body");
  let card;
  try {
    card = await API.get("/api/settings/card");
  } catch (err) {
    box.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    return;
  }
  box.innerHTML = `
    <div class="card">
      <div class="masked-info">
        현재 등록된 카드: ${card.enabled ? escapeHtml(card.number_masked) : "미등록"}
        ${card.enabled ? `(생년월일 ${card.has_birthday ? "등록됨" : "미등록"}, 유효기간 ${card.has_expire ? "등록됨" : "미등록"})` : ""}
      </div>
      <form id="card-form">
        <label>카드번호
          <input name="number" inputmode="numeric" placeholder="16자리 숫자만" required>
        </label>
        <div class="row">
          <label>비밀번호 앞 2자리
            <input name="password" maxlength="2" inputmode="numeric" required>
          </label>
          <label>유효기간 (YYMM)
            <input name="expire" maxlength="4" inputmode="numeric" required>
          </label>
        </div>
        <label>생년월일(개인 YYMMDD) 또는 사업자등록번호(법인)
          <input name="birthday" inputmode="numeric" required>
        </label>
        <div id="card-error" class="error-text"></div>
        <button type="submit">카드 저장</button>
      </form>
    </div>
  `;
  document.getElementById("card-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const errEl = document.getElementById("card-error");
    errEl.textContent = "";
    try {
      await API.put("/api/settings/card", {
        number: fd.get("number"),
        password: fd.get("password"),
        birthday: fd.get("birthday"),
        expire: fd.get("expire"),
      });
      toast("카드 정보가 저장되었습니다", true);
      renderSettingsCard();
    } catch (err) {
      errEl.textContent = err.message;
    }
  });
}

// -- 텔레그램 --
async function renderSettingsTelegram() {
  const box = document.getElementById("settings-body");
  let tg;
  try {
    tg = await API.get("/api/settings/telegram");
  } catch (err) {
    box.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    return;
  }
  box.innerHTML = `
    <div class="card">
      <div class="masked-info">
        현재 토큰: ${tg.enabled ? escapeHtml(tg.token) : "미등록"} · 연결테스트: ${tg.enabled ? '<span class="badge logged_in">성공</span>' : '<span class="badge pending">안됨</span>'}
      </div>
      <div class="note-box">저장 시 토큰과 채팅 ID 모두 다시 입력해야 합니다 (기존 값은 마스킹 처리되어 재전송할 수 없음).</div>
      <form id="telegram-form">
        <label>봇 토큰
          <input name="token" placeholder="${escapeHtml(tg.token || '')}" required>
        </label>
        <label>채팅 ID
          <input name="chat_id" value="${escapeHtml(tg.chat_id || '')}" required>
        </label>
        <div id="telegram-error" class="error-text"></div>
        <button type="submit">저장 (연결 테스트 메시지 발송)</button>
      </form>
    </div>
  `;
  document.getElementById("telegram-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const errEl = document.getElementById("telegram-error");
    errEl.textContent = "";
    try {
      await API.put("/api/settings/telegram", {
        token: fd.get("token"),
        chat_id: fd.get("chat_id"),
      });
      toast("텔레그램 연결 성공", true);
      renderSettingsTelegram();
    } catch (err) {
      errEl.textContent = err.message;
    }
  });
}

// -- 역 즐겨찾기 --
async function renderSettingsStations() {
  const box = document.getElementById("settings-body");
  let data;
  try {
    data = await API.get(`/api/settings/stations/${settingsRail}`);
  } catch (err) {
    box.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    return;
  }
  const selected = new Set(data.selected || []);
  box.innerHTML = `
    ${railSwitcher()}
    <div class="card">
      <h3 style="margin-top:0">즐겨찾는 역 (검색 화면 목록에 표시됨)</h3>
      <div class="station-grid">
        ${(data.available || []).map((s) => `
          <label><input type="checkbox" value="${escapeHtml(s)}" ${selected.has(s) ? "checked" : ""}> ${escapeHtml(s)}</label>
        `).join("")}
      </div>
      <button id="stations-save">저장</button>
    </div>
  `;
  bindRailSwitcher(renderSettingsStations);
  document.getElementById("stations-save").addEventListener("click", async () => {
    const checked = Array.from(view.querySelectorAll(".station-grid input:checked")).map((c) => c.value);
    try {
      await API.put(`/api/settings/stations/${settingsRail}`, { stations: checked });
      toast("저장되었습니다", true);
    } catch (err) {
      toast(err.message);
    }
  });
}

// -- 옵션 --
async function renderSettingsOptions() {
  const box = document.getElementById("settings-body");
  let data;
  try {
    data = await API.get("/api/settings/options");
  } catch (err) {
    box.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    return;
  }
  const selected = new Set(data.options || []);
  const OPTS = [
    ["child", "어린이"], ["senior", "경로우대"],
    ["disability1to3", "중증장애인"], ["disability4to6", "경증장애인"],
    ["ktx", "KTX만 검색"],
  ];
  box.innerHTML = `
    <div class="card">
      <h3 style="margin-top:0">예매 옵션</h3>
      ${OPTS.map(([key, label]) => `
        <label class="checkbox-row"><input type="checkbox" value="${key}" ${selected.has(key) ? "checked" : ""}> ${label}</label>
      `).join("")}
      <button id="options-save">저장</button>
    </div>
  `;
  document.getElementById("options-save").addEventListener("click", async () => {
    const checked = Array.from(view.querySelectorAll(".card input:checked")).map((c) => c.value);
    try {
      await API.put("/api/settings/options", { options: checked });
      toast("저장되었습니다", true);
    } catch (err) {
      toast(err.message);
    }
  });
}

// -- 기본값 --
async function renderSettingsDefaults() {
  const box = document.getElementById("settings-body");
  let d;
  try {
    d = await API.get(`/api/settings/defaults/${settingsRail}`);
  } catch (err) {
    box.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    return;
  }
  const stations = (state.stationsCache && state.stationsCache[settingsRail]) || [];
  box.innerHTML = `
    ${railSwitcher()}
    <div class="card">
      <form id="defaults-form">
        <div class="row">
          <label>기본 출발역
            <select name="departure">${stations.map((s) => `<option ${s === d.departure ? "selected" : ""}>${escapeHtml(s)}</option>`).join("")}</select>
          </label>
          <label>기본 도착역
            <select name="arrival">${stations.map((s) => `<option ${s === d.arrival ? "selected" : ""}>${escapeHtml(s)}</option>`).join("")}</select>
          </label>
        </div>
        <div class="row">
          <label>기본 날짜 (비워두면 매번 오늘)
            <input type="date" name="date" value="${d.date ? toDateInputValue(d.date) : ""}">
          </label>
          <label>기본 시각
            <input type="time" name="time" value="${toTimeInputValue(d.time)}">
          </label>
        </div>
        <div class="row">
          <label>성인<input type="number" name="adult" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${d.adult}"></label>
          <label>어린이<input type="number" name="child" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${d.child}"></label>
          <label>경로<input type="number" name="senior" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${d.senior}"></label>
        </div>
        <div class="row">
          <label>1~3급 장애인<input type="number" name="disability1to3" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${d.disability1to3 ?? 0}"></label>
          <label>4~6급 장애인<input type="number" name="disability4to6" min="0" max="9" inputmode="numeric" pattern="[0-9]*" value="${d.disability4to6 ?? 0}"></label>
        </div>
        <div id="defaults-error" class="error-text"></div>
        <button type="submit">기본값 저장</button>
      </form>
    </div>
  `;
  bindRailSwitcher(renderSettingsDefaults);
  document.getElementById("defaults-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const errEl = document.getElementById("defaults-error");
    errEl.textContent = "";
    try {
      await API.put(`/api/settings/defaults/${settingsRail}`, {
        departure: fd.get("departure") || null,
        arrival: fd.get("arrival") || null,
        date: fd.get("date") ? fromDateInputValue(fd.get("date")) : "",
        time: fd.get("time") ? fromTimeInputValue(fd.get("time")) : null,
        adult: Number(fd.get("adult")) || 0,
        child: Number(fd.get("child")) || 0,
        senior: Number(fd.get("senior")) || 0,
        disability1to3: Number(fd.get("disability1to3")) || 0,
        disability4to6: Number(fd.get("disability4to6")) || 0,
      });
      toast("기본값이 저장되었습니다", true);
    } catch (err) {
      errEl.textContent = err.message;
    }
  });
}

/* ────────────────────────────────────────────────────────────
 * 관리자 #/admin  GET/PUT/DELETE /api/admin/users
 * ──────────────────────────────────────────────────────────── */

routes["#/admin"] = async function renderAdmin() {
  h(`<h2>사용자 관리</h2><div id="admin-list"><div class="empty-state">불러오는 중...</div></div>`);
  await loadAdminUsers();
};

async function loadAdminUsers() {
  const box = document.getElementById("admin-list");
  try {
    const data = await API.get("/api/admin/users");
    drawAdminUsers(data.users || []);
  } catch (err) {
    box.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
  }
}

function drawAdminUsers(users) {
  const box = document.getElementById("admin-list");
  if (users.length === 0) {
    box.innerHTML = `<div class="empty-state">사용자가 없습니다.</div>`;
    return;
  }
  box.innerHTML = users.map((u) => `
    <div class="card">
      <div class="list-row">
        <div>
          <b>${escapeHtml(u.nickname)}</b> (@${escapeHtml(u.username)})
          <div style="font-size:0.8rem;color:var(--text-dim)">가입: ${escapeHtml(u.created_at)}</div>
        </div>
        <div>
          <span class="badge ${u.role}">${u.role === "admin" ? "관리자" : "일반"}</span>
          <span class="badge ${u.status}">${{ approved: "승인됨", pending: "대기", rejected: "거절됨" }[u.status] || u.status}</span>
        </div>
      </div>
      <div class="btn-row">
        ${u.status === "pending" ? `<button class="small" data-approve="${u.id}">승인</button><button class="secondary small" data-reject="${u.id}">거절</button>` : ""}
        ${u.id !== state.user.id ? `<button class="danger small" data-delete="${u.id}">삭제</button>` : ""}
      </div>
    </div>
  `).join("");

  box.querySelectorAll("[data-approve]").forEach((btn) => btn.addEventListener("click", async () => {
    try { await API.put(`/api/admin/users/${btn.dataset.approve}/approve`); toast("승인했습니다", true); loadAdminUsers(); }
    catch (err) { toast(err.message); }
  }));
  box.querySelectorAll("[data-reject]").forEach((btn) => btn.addEventListener("click", async () => {
    if (!confirm("이 사용자를 거절하시겠습니까?")) return;
    try { await API.put(`/api/admin/users/${btn.dataset.reject}/reject`); toast("거절했습니다", true); loadAdminUsers(); }
    catch (err) { toast(err.message); }
  }));
  box.querySelectorAll("[data-delete]").forEach((btn) => btn.addEventListener("click", async () => {
    if (!confirm("이 사용자를 삭제하시겠습니까? 되돌릴 수 없습니다.")) return;
    try { await API.del(`/api/admin/users/${btn.dataset.delete}`); toast("삭제했습니다", true); loadAdminUsers(); }
    catch (err) { toast(err.message); }
  }));
}

/* ────────────────────────────────────────────────────────────
 * 이력 #/history
 * 이력 전용 API 없음 — GET /api/macro/active 기반 임시 화면.
 * ──────────────────────────────────────────────────────────── */

routes["#/history"] = async function renderHistory() {
  h(`
    <h2>이력</h2>
    <div class="note-box">
      매크로 이력을 조회하는 전용 API가 아직 없습니다 (백엔드 범위 밖 — 이 화면은 현재 실행 중이거나
      대기 중인 매크로만 <code>GET /api/macro/active</code>로 보여줍니다. 완료/실패/취소된 매크로는
      서버가 재시작되기 전까지도 이 목록에 나타나지 않습니다).
    </div>
    <div id="history-list"><div class="empty-state">불러오는 중...</div></div>
  `);
  try {
    const data = await API.get("/api/macro/active");
    drawHistoryList(data.tasks || []);
  } catch (err) {
    document.getElementById("history-list").innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
  }
};

function drawHistoryList(tasks) {
  const box = document.getElementById("history-list");
  if (tasks.length === 0) {
    box.innerHTML = `<div class="empty-state">실행 중인 매크로가 없습니다.</div>`;
    return;
  }
  box.innerHTML = tasks.map((t) => `
    <div class="card">
      <div class="list-row">
        <div>
          <b>${escapeHtml(t.rail_type)}</b> ${escapeHtml(t.departure)} → ${escapeHtml(t.arrival)}
          <div style="font-size:0.82rem;color:var(--text-dim)">${escapeHtml(fmtDate(t.date))} ${escapeHtml(fmtTime(t.time))}</div>
        </div>
        <span class="badge ${t.status}">${macroStatusLabel(t.status)}</span>
      </div>
      <div style="font-size:0.85rem;color:var(--text-dim)">시도 ${t.attempts}회 · 경과 ${t.elapsed}초</div>
    </div>
  `).join("") + '<p class="hint"><a href="#/macro">매크로 모니터에서 실시간으로 보기</a></p>';
}

/* ── Service Worker 등록 ── */
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => { /* PWA 등록 실패는 치명적이지 않음 */ });
  });
}
