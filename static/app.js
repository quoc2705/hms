/* Tre Xanh Sanctuary — Production Hotel Management Web Client */
const API = "/api/v1";

const state = {
  token: localStorage.getItem("hms_token") || "",
  user: null,
  roomTypes: [],
  amenities: [],
  selectedNewRoomAmenities: new Set(),
  publicRooms: [],
  adminRooms: [],
  activeBookingRoom: null,
  pendingBookingRoomId: null,
};

/* ==================== Helpers ==================== */
function fmtVnd(amount) {
  return Number(amount || 0).toLocaleString("vi-VN") + "đ";
}

function esc(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function todayStr(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

function roomFallbackImage(room) {
  if (room.imageUrls && room.imageUrls.length > 0) return room.imageUrls[0];
  const rtName = (room.roomType?.name || "").toLowerCase();
  if (rtName.includes("vip") || (room.roomType?.requiredStaffCount || 1) >= 2) {
    return "/static/images/room-vip.jpg";
  }
  if (rtName.includes("deluxe")) return "/static/images/room-deluxe.jpg";
  return "/static/images/room-standard.jpg";
}

function statusBadge(status) {
  const map = {
    AVAILABLE: ["badge-green", "Sẵn sàng"],
    MAINTENANCE: ["badge-warn", "Bảo trì"],
    PENDING: ["badge-warn", "Chờ duyệt"],
    APPROVED: ["badge-info", "Đã duyệt"],
    CONFIRMED: ["badge-green", "Đã xác nhận"],
    CHECKED_IN: ["badge-info", "Đang lưu trú"],
    CHECKED_OUT: ["badge-green", "Đã trả phòng"],
    CANCELLED: ["badge-danger", "Đã hủy"],
    REJECTED: ["badge-danger", "Từ chối"],
    NO_SHOW: ["badge-danger", "No-show"],
    COMPLETED: ["badge-green", "Hoàn tất"],
    OPEN: ["badge-warn", "Mở mới"],
    IN_PROGRESS: ["badge-info", "Đang xử lý"],
    RESOLVED: ["badge-green", "Đã giải quyết"],
  };
  const [cls, label] = map[status] || ["badge-white", status || "—"];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

function toast(msg, isError = false) {
  const stack = document.getElementById("toastStack");
  const el = document.createElement("div");
  el.className = `toast ${isError ? "error" : ""}`;
  el.textContent = msg;
  stack.appendChild(el);
  setTimeout(() => el.remove(), 4500);
}

async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  const resp = await fetch(`${API}${path}`, { ...options, headers });
  let data = null;
  try {
    data = await resp.json();
  } catch {
    data = null;
  }
  if (!resp.ok) {
    const errMsg = data?.message || data?.detail || `Lỗi HTTP ${resp.status}`;
    throw new Error(errMsg);
  }
  return data;
}

function currentRole() {
  return state.user ? state.user.role : "GUEST";
}

function goRoleHome() {
  const role = currentRole();
  if (role === "ADMIN") switchView("admin");
  else if (role === "STAFF") switchView("staff");
  else switchView("explore");
}

/* ==================== Navigation & Modals ==================== */
function switchView(viewName) {
  document.querySelectorAll(".view-section").forEach((s) => s.classList.add("hidden"));
  document.getElementById(`view-${viewName}`)?.classList.remove("hidden");

  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewName);
  });

  if (viewName === "explore") {
    loadRoomTypes();
    loadPublicRooms();
  } else if (viewName === "complaints") {
    renderComplaintsView();
  } else if (viewName === "member") {
    renderMemberView();
  } else if (viewName === "staff") {
    loadMyShifts();
  } else if (viewName === "admin") {
    loadAdminBookings();
    loadAdminComplaints();
    loadAdminDeposits();
    loadAdminUsers();
    loadAdminStats();
    loadAdminRooms();
    loadAdminCatalog();
    loadAdminShifts();
  }
}

function openModal(id) {
  document.getElementById(id)?.classList.add("open");
}

function closeModal(id) {
  document.getElementById(id)?.classList.remove("open");
  if (id === "authModal") {
    document.getElementById("authBookingHint")?.classList.add("hidden");
  }
}

function openAuthModal(tab = "login", fromBooking = false) {
  switchAuthTab(tab);
  document.getElementById("authBookingHint")?.classList.toggle("hidden", !fromBooking);
  openModal("authModal");
}

function switchAuthTab(tab) {
  const isLogin = tab === "login";
  document.getElementById("loginForm").classList.toggle("hidden", !isLogin);
  document.getElementById("registerForm").classList.toggle("hidden", isLogin);
  document.getElementById("tabLoginBtn").classList.toggle("active", isLogin);
  document.getElementById("tabRegisterBtn").classList.toggle("active", !isLogin);
  document.getElementById("authModalTitle").textContent = isLogin ? "Đăng nhập" : "Đăng ký thành viên";
}

/* ==================== Auth & Session ==================== */
async function syncCurrentUser() {
  if (!state.token) {
    state.user = null;
    updateAuthUI();
    return;
  }
  try {
    state.user = await apiFetch("/users/me");
  } catch {
    state.token = "";
    state.user = null;
    localStorage.removeItem("hms_token");
  }
  updateAuthUI();
}

function updateAuthUI() {
  const slot = document.getElementById("authHeaderSlot");
  const navExplore = document.getElementById("navExplore");
  const navComplaints = document.getElementById("navComplaints");
  const navMember = document.getElementById("navMember");
  const navStaff = document.getElementById("navStaff");
  const navAdmin = document.getElementById("navAdmin");

  const role = currentRole();

  // Landing (unauthenticated) shows ONLY Rooms; each logged-in role sees strictly its own features
  navExplore?.classList.toggle("hidden", !["GUEST", "USER"].includes(role));
  navComplaints?.classList.toggle("hidden", role !== "USER");
  navMember?.classList.toggle("hidden", role === "GUEST");
  if (navMember) navMember.textContent = role === "USER" ? "Tài khoản & Ví" : "Hồ sơ cá nhân";
  navStaff?.classList.toggle("hidden", !["STAFF", "ADMIN"].includes(role));
  navAdmin?.classList.toggle("hidden", role !== "ADMIN");

  if (!slot) return;
  if (!state.user) {
    slot.innerHTML = `<button class="btn btn-primary btn-sm" onclick="openAuthModal('login')">Đăng nhập</button>`;
  } else {
    const u = state.user;
    slot.innerHTML = `
      <span class="badge badge-green" title="${esc(u.email)}">${esc(u.fullName)}</span>
      <button class="btn btn-outline btn-sm" onclick="logout()">Đăng xuất</button>
    `;
  }
}

async function handlePostLoginRedirect(role) {
  const pendingRoomId = state.pendingBookingRoomId;
  state.pendingBookingRoomId = null;

  if (role === "USER" && pendingRoomId) {
    switchView("explore");
    await openBookingModal(pendingRoomId);
    return;
  }
  if (role === "ADMIN") switchView("admin");
  else if (role === "STAFF") switchView("staff");
  else {
    switchMemberTab("bookings");
    switchView("explore");
  }
}

async function submitLogin(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("/auth/login", {
      method: "POST",
      body: JSON.stringify({
        email: document.getElementById("loginEmail").value.trim(),
        password: document.getElementById("loginPassword").value,
      }),
    });
    state.token = res.accessToken;
    localStorage.setItem("hms_token", res.accessToken);
    await syncCurrentUser();
    closeModal("authModal");
    toast(`Chào mừng ${res.fullName}!`);
    await handlePostLoginRedirect(res.role);
  } catch (err) {
    toast(err.message, true);
  }
}

async function submitRegister(e) {
  e.preventDefault();
  try {
    const email = document.getElementById("regEmail").value.trim();
    const password = document.getElementById("regPassword").value;
    await apiFetch("/auth/register", {
      method: "POST",
      body: JSON.stringify({
        fullName: document.getElementById("regFullName").value.trim(),
        email,
        phone: document.getElementById("regPhone").value.trim(),
        password,
      }),
    });
    const loginRes = await apiFetch("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    state.token = loginRes.accessToken;
    localStorage.setItem("hms_token", loginRes.accessToken);
    await syncCurrentUser();
    closeModal("authModal");
    toast("Đăng ký tài khoản thành công!");
    await handlePostLoginRedirect(loginRes.role);
  } catch (err) {
    toast(err.message, true);
  }
}

function logout() {
  state.token = "";
  state.user = null;
  state.pendingBookingRoomId = null;
  localStorage.removeItem("hms_token");
  updateAuthUI();
  switchView("explore");
  toast("Đã đăng xuất.");
}

/* ==================== Explore: Room Types & Rooms ==================== */
async function loadAmenities() {
  try {
    const res = await apiFetch("/amenities?size=100");
    state.amenities = res.data || [];
    renderNewRoomAmenityChips();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadRoomTypes() {
  try {
    const res = await apiFetch("/room-types?size=100");
    state.roomTypes = res.data || [];

    const sel = document.getElementById("searchRoomType");
    if (sel) {
      const prev = sel.value;
      sel.innerHTML =
        `<option value="">Tất cả loại phòng</option>` +
        state.roomTypes.map((rt) => `<option value="${rt.id}">${esc(rt.name)}</option>`).join("");
      sel.value = prev;
    }

    const newRoomSel = document.getElementById("newRoomTypeId");
    if (newRoomSel) {
      newRoomSel.innerHTML = state.roomTypes
        .map((rt) => `<option value="${rt.id}">${esc(rt.name)} (${fmtVnd(rt.basePrice)})</option>`)
        .join("");
    }
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadPublicRooms() {
  const qs = new URLSearchParams({ size: "50" });
  const checkIn = document.getElementById("searchCheckIn").value;
  const checkOut = document.getElementById("searchCheckOut").value;
  const roomTypeId = document.getElementById("searchRoomType").value;
  const maxPrice = document.getElementById("searchMaxPrice").value;

  if (checkIn) qs.set("checkIn", checkIn);
  if (checkOut) qs.set("checkOut", checkOut);
  if (roomTypeId) qs.set("roomTypeId", roomTypeId);
  if (maxPrice) qs.set("maxPrice", maxPrice);

  try {
    const res = await apiFetch(`/rooms?${qs.toString()}`);
    state.publicRooms = res.data || [];
    document.getElementById("roomsCountText").textContent =
      `${res.meta.total} phòng khả dụng` +
      (checkIn && checkOut ? ` (${checkIn} → ${checkOut})` : "");
    renderPublicRooms();
  } catch (err) {
    toast(err.message, true);
  }
}

function resetRoomSearch() {
  document.getElementById("searchCheckIn").value = "";
  document.getElementById("searchCheckOut").value = "";
  document.getElementById("searchRoomType").value = "";
  document.getElementById("searchMaxPrice").value = "";
  loadPublicRooms();
}

function renderPublicRooms() {
  const grid = document.getElementById("publicRoomsGrid");
  if (state.publicRooms.length === 0) {
    grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;">Không tìm thấy phòng phù hợp.</div>`;
    return;
  }

  grid.innerHTML = state.publicRooms
    .map((r) => {
      const imgSrc = roomFallbackImage(r);
      const availBadge =
        r.isAvailable === false
          ? `<span class="badge badge-danger">Đã giữ chỗ</span>`
          : `<span class="badge badge-green">Còn trống</span>`;
      return `
      <article class="room-card">
        <div class="room-img-wrap">
          <img src="${esc(imgSrc)}" alt="Phòng ${esc(r.roomNumber)}" onerror="this.src='/static/images/room-standard.jpg'" />
          <div class="room-badge-top">
            <span class="badge badge-white">Phòng ${esc(r.roomNumber)} · Tầng ${r.floor}</span>
            ${availBadge}
          </div>
        </div>
        <div class="room-body">
          <div class="room-title-row">
            <h3>${esc(r.roomType.name)}</h3>
            <strong style="color:var(--green-700);">${fmtVnd(r.roomType.basePrice)}</strong>
          </div>
          <div class="room-meta">
            <span>Tối đa ${r.roomType.maxGuests} khách</span>
            <span>·</span>
            <span>${r.roomType.areaSqm || "—"} m²</span>
            <span>·</span>
            <span>${r.roomType.requiredStaffCount} NV/ca</span>
          </div>
          <div class="room-footer">
            <button class="btn btn-outline btn-sm" style="flex:1;" onclick="openRoomDetail(${r.id})">Chi tiết &amp; Lịch trống</button>
            <button class="btn btn-primary btn-sm" style="flex:1;" onclick="openBookingModal(${r.id})">Đặt phòng</button>
          </div>
        </div>
      </article>`;
    })
    .join("");
}

/* ==================== Room Detail & Availability ==================== */
async function openRoomDetail(roomId) {
  try {
    const r = await apiFetch(`/rooms/${roomId}`);
    const defaultIn = document.getElementById("searchCheckIn").value || todayStr(1);
    const defaultOut = document.getElementById("searchCheckOut").value || todayStr(3);
    document.getElementById("rdTitle").textContent = `Phòng ${r.roomNumber} — ${r.roomType.name}`;
    document.getElementById("rdBody").innerHTML = `
      <img src="${esc(roomFallbackImage(r))}" alt="Phòng ${esc(r.roomNumber)}"
           style="width:100%;height:200px;object-fit:cover;border-radius:14px;margin-bottom:12px;"
           onerror="this.src='/static/images/room-standard.jpg'" />
      <p style="margin:0 0 8px;"><strong>${fmtVnd(r.roomType.basePrice)} / đêm</strong> · Tầng ${r.floor} · ${statusBadge(r.status)}</p>
      <p class="muted" style="margin:0 0 10px;">${esc(r.description || "")}</p>
      <div class="room-tags" style="margin-bottom:14px;">
        ${(r.amenities || []).map((a) => `<span class="tag">${esc(a.name)}</span>`).join("")}
      </div>
      <div class="card-soft">
        <strong style="display:block;margin-bottom:8px;">Kiểm tra lịch trống</strong>
        <div class="form-grid">
          <div class="field"><label>Nhận phòng</label><input type="date" id="availCheckIn" value="${defaultIn}" /></div>
          <div class="field"><label>Trả phòng</label><input type="date" id="availCheckOut" value="${defaultOut}" /></div>
          <div class="field"><button class="btn btn-primary btn-sm" onclick="checkRoomAvail(${r.id})">Kiểm tra</button></div>
        </div>
        <div id="availResult" style="margin-top:10px;"></div>
      </div>
      <div style="margin-top:14px;display:flex;justify-content:flex-end;">
        <button class="btn btn-primary" onclick="closeModal('roomDetailModal'); openBookingModal(${r.id})">Đặt phòng này</button>
      </div>
    `;
    openModal("roomDetailModal");
    checkRoomAvail(r.id);
  } catch (err) {
    toast(err.message, true);
  }
}

async function checkRoomAvail(roomId) {
  const ci = document.getElementById("availCheckIn").value;
  const co = document.getElementById("availCheckOut").value;
  const box = document.getElementById("availResult");
  try {
    const res = await apiFetch(`/rooms/${roomId}/availability?checkIn=${ci}&checkOut=${co}`);
    if (res.available) {
      box.innerHTML = `<span class="badge badge-green">✓ Còn trống từ ${ci} đến ${co}</span>`;
    } else {
      const conflicts = (res.conflictingRanges || [])
        .map((c) => `<li>${c.checkIn} → ${c.checkOut} (${c.status})</li>`)
        .join("");
      box.innerHTML = `
        <span class="badge badge-danger">✕ Đã có lịch đặt trùng ngày</span>
        <ul class="muted" style="margin:6px 0 0 18px;">${conflicts}</ul>
      `;
    }
  } catch (err) {
    box.innerHTML = `<span class="badge badge-danger">${esc(err.message)}</span>`;
  }
}

/* ==================== Booking Modal (Requires Login) ==================== */
async function openBookingModal(roomId) {
  // Require login when clicking Book on Landing
  if (!state.user) {
    state.pendingBookingRoomId = roomId;
    toast("Vui lòng đăng nhập để đặt phòng.");
    openAuthModal("login", true);
    return;
  }
  if (state.user.role !== "USER") {
    toast("Chỉ tài khoản thành viên (USER) mới có thể đặt phòng trực tuyến.", true);
    return;
  }

  try {
    const room = await apiFetch(`/rooms/${roomId}`);
    state.activeBookingRoom = room;
    const ci = document.getElementById("searchCheckIn").value || todayStr(1);
    const co = document.getElementById("searchCheckOut").value || todayStr(3);
    const u = state.user;
    const isVipRoom = room.roomType.requiredStaffCount === 2;

    const kycWarningHtml = !u.hasCccd
      ? `<div class="price-box" style="background:#fff7ed;border-color:#fed7aa;color:#9a3412;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
           <span>Bạn chưa cập nhật CCCD trong hồ sơ. Cần bổ sung CCCD trước khi đặt phòng.</span>
           <button type="button" class="btn btn-outline btn-sm" onclick="goUpdateKycProfile()">Cập nhật CCCD</button>
         </div>`
      : "";

    document.getElementById("bkModalTitle").textContent = `Đặt phòng ${room.roomNumber} — ${room.roomType.name}`;
    document.getElementById("bkModalBody").innerHTML = `
      <p class="muted" style="margin-top:0;">
        <strong>${esc(u.fullName)}</strong> · Hạng <strong>${esc(u.memberTier)}</strong> ·
        Số dư ví: <strong>${fmtVnd(u.walletBalance)}</strong> · Lượt ưu đãi VIP: <strong>${u.vipRewardCount}</strong>
      </p>
      ${kycWarningHtml}
      <form onsubmit="submitUserBooking(event)">
        <div class="form-grid" style="margin-bottom:10px;">
          <div class="field"><label>Ngày nhận *</label><input type="date" id="bkCheckIn" value="${ci}" onchange="updateMemberPricePreview()" required /></div>
          <div class="field"><label>Ngày trả *</label><input type="date" id="bkCheckOut" value="${co}" onchange="updateMemberPricePreview()" required /></div>
        </div>
        <div class="field" style="margin-bottom:10px;">
          <label>Hình thức thanh toán *</label>
          <select id="bkPaymentSource" onchange="updateMemberPricePreview()">
            <option value="WALLET">Trừ ví điện tử (xác nhận ngay)</option>
            <option value="PAY_AT_HOTEL">Thanh toán tại quầy (chờ duyệt)</option>
          </select>
        </div>
        ${
          u.memberTier === "VIP"
            ? `<label style="display:flex;align-items:center;gap:8px;margin-bottom:10px;font-size:0.86rem;cursor:pointer;">
                 <input type="checkbox" id="bkUseVipReward" onchange="updateMemberPricePreview()" />
                 Dùng 1 lượt ưu đãi VIP (${isVipRoom ? "Giảm 50% phòng VIP, thanh toán qua ví" : "Miễn phí 100% phòng thường"})
               </label>`
            : ""
        }
        <div class="price-box" id="bkPricePreview"></div>
        <div class="field" style="margin-bottom:14px;"><label>Ghi chú</label><input type="text" id="bkNote" placeholder="Yêu cầu đặc biệt (nếu có)…" /></div>
        <button type="submit" class="btn btn-primary" style="width:100%;">Xác nhận đặt phòng</button>
      </form>`;
    updateMemberPricePreview();
    openModal("bookingModal");
  } catch (err) {
    toast(err.message, true);
  }
}

function goUpdateKycProfile() {
  closeModal("bookingModal");
  switchView("member");
  switchMemberTab("profile");
  setTimeout(() => document.getElementById("profCccd")?.focus(), 100);
}

function updateMemberPricePreview() {
  const room = state.activeBookingRoom;
  const u = state.user;
  const box = document.getElementById("bkPricePreview");
  if (!room || !u || !box) return;

  const ci = new Date(document.getElementById("bkCheckIn").value);
  const co = new Date(document.getElementById("bkCheckOut").value);
  const nights = Math.round((co - ci) / 86400000);
  if (!nights || nights < 1 || nights > 30) {
    box.innerHTML = `<span style="color:var(--danger);">Số đêm phải từ 1 đến 30 đêm.</span>`;
    return;
  }

  const useVip = document.getElementById("bkUseVipReward")?.checked || false;
  const isVipRoom = room.roomType.requiredStaffCount === 2;
  let discount = u.memberTier === "VIP" ? 20 : u.memberTier === "SILVER" ? 10 : 0;
  if (useVip) discount = isVipRoom ? 50 : 100;

  const base = Number(room.roomType.basePrice);
  const total = base * nights;
  const finalPrice = total * (1 - discount / 100);

  box.innerHTML = `
    <div>${fmtVnd(base)} × ${nights} đêm = ${fmtVnd(total)} · Giảm <strong>${discount}%</strong></div>
    <div style="font-size:1.05rem;color:var(--green-800);margin-top:4px;">Tổng thanh toán: <strong>${fmtVnd(finalPrice)}</strong></div>
  `;
}

async function submitUserBooking(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("/bookings", {
      method: "POST",
      body: JSON.stringify({
        roomId: state.activeBookingRoom.id,
        checkIn: document.getElementById("bkCheckIn").value,
        checkOut: document.getElementById("bkCheckOut").value,
        paymentSource: document.getElementById("bkPaymentSource").value,
        useVipReward: document.getElementById("bkUseVipReward")?.checked || false,
        note: document.getElementById("bkNote").value.trim() || null,
      }),
    });
    closeModal("bookingModal");
    await syncCurrentUser();
    toast(`Đặt phòng thành công! Mã đơn: ${res.bookingCode}`);
    switchMemberTab("bookings");
    switchView("member");
  } catch (err) {
    toast(err.message, true);
  }
}

/* ==================== Member View ==================== */
async function renderMemberView() {
  if (!state.user) {
    switchView("explore");
    return;
  }

  await syncCurrentUser();
  const u = state.user;
  const isUser = u.role === "USER";

  document.getElementById("memberViewTitle").textContent = isUser
    ? "Tài khoản & Ví điện tử"
    : "Hồ sơ cá nhân";
  document.getElementById("memberGreeting").textContent =
    `${u.fullName} (${u.email}) · CCCD: ${u.cccdMasked || "Chưa cập nhật"}`;

  const kpiGrid = document.getElementById("memberKpiGrid");
  kpiGrid.classList.toggle("hidden", !isUser);
  if (isUser) {
    kpiGrid.innerHTML = `
      <div class="kpi-card"><div class="kpi-label">Số dư ví</div><div class="kpi-value">${fmtVnd(u.walletBalance)}</div></div>
      <div class="kpi-card"><div class="kpi-label">Hạng thành viên</div><div class="kpi-value">${esc(u.memberTier)}</div></div>
      <div class="kpi-card"><div class="kpi-label">Lượt ưu đãi VIP</div><div class="kpi-value">${u.vipRewardCount} lượt</div></div>
      <div class="kpi-card"><div class="kpi-label">Chu kỳ nâng hạng / thưởng</div><div class="kpi-value">${u.tierStaysCounter} / 5</div></div>
      <div class="kpi-card"><div class="kpi-label">Tổng lần lưu trú</div><div class="kpi-value">${u.completedStaysCount} lần</div></div>
    `;
  }

  document.getElementById("memberSubtabs").classList.toggle("hidden", !isUser);
  document.getElementById("mtabBtnBookings").classList.toggle("hidden", !isUser);
  document.getElementById("mtabBtnWallet").classList.toggle("hidden", !isUser);

  document.getElementById("profFullName").value = u.fullName || "";
  document.getElementById("profPhone").value = u.phone || "";
  document.getElementById("profCccd").value = "";
  const avatarImg = document.getElementById("profAvatarPreview");
  if (avatarImg) avatarImg.src = u.avatarUrl || "/static/images/avatar-default.svg";
  const avatarInput = document.getElementById("profAvatarFile");
  if (avatarInput) avatarInput.value = "";

  if (isUser) {
    loadMyBookings();
    loadWalletTransactions();
  } else {
    switchMemberTab("profile");
  }
}

function refreshMemberData() {
  renderMemberView();
}

function switchMemberTab(tab) {
  ["bookings", "wallet", "profile"].forEach((t) => {
    document.getElementById(`mtab-${t}`).classList.toggle("hidden", t !== tab);
  });
  document.querySelectorAll("[data-mtab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.mtab === tab);
  });
}

function setDepositAmount(val) {
  const input = document.getElementById("depositAmount");
  if (input) input.value = String(val);
}

async function loadMyBookings() {
  if (!state.user || state.user.role !== "USER") return;
  const qs = new URLSearchParams({ size: "50" });
  const st = document.getElementById("myBookingStatus").value;
  const fr = document.getElementById("myBookingFrom").value;
  const to = document.getElementById("myBookingTo").value;
  if (st) qs.set("status", st);
  if (fr) qs.set("fromDate", fr);
  if (to) qs.set("toDate", to);

  try {
    const res = await apiFetch(`/bookings/me?${qs.toString()}`);
    const rows = res.data || [];
    const wrap = document.getElementById("myBookingsTableWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Bạn chưa có đơn đặt phòng nào.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Mã đơn</th><th>Phòng</th><th>Ngày lưu trú</th><th>Giá cuối</th><th>Thanh toán</th><th>Trạng thái</th><th>Thao tác</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map((b) => {
                const canCancel = ["PENDING", "APPROVED", "CONFIRMED"].includes(b.status);
                return `
                <tr>
                  <td><strong>${esc(b.bookingCode)}</strong></td>
                  <td>Phòng ${esc(b.roomNumber)}<br><span class="muted">${esc(b.roomTypeName)}</span></td>
                  <td>${b.checkIn} → ${b.checkOut}<br><span class="muted">${b.nights} đêm</span></td>
                  <td><strong>${fmtVnd(b.finalPrice)}</strong>${b.discountPercent ? `<br><span class="muted">Giảm ${b.discountPercent}%</span>` : ""}</td>
                  <td>${b.paymentSource === "WALLET" ? "Ví điện tử" : "Tại quầy"}${b.isVipRewardApplied ? `<br><span class="badge badge-warn">Ưu đãi VIP</span>` : ""}</td>
                  <td>${statusBadge(b.status)}</td>
                  <td>
                    ${
                      canCancel
                        ? `<button class="btn btn-danger btn-sm" onclick="cancelMyBooking(${b.id}, '${esc(b.bookingCode)}', '${b.status}')">Hủy đơn</button>`
                        : `<span class="muted">—</span>`
                    }
                  </td>
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

async function cancelMyBooking(id, code, status) {
  const hint = status === "CONFIRMED" ? "Tiền ví và lượt ưu đãi VIP (nếu có) sẽ được hoàn lại 100%." : "";
  const reason = prompt(`Nhập lý do hủy đơn ${code} ${hint}`, "Thay đổi kế hoạch");
  if (reason === null) return;
  try {
    await apiFetch(`/bookings/me/${id}/cancel`, {
      method: "PATCH",
      body: JSON.stringify({ cancelReason: reason || null }),
    });
    toast(`Đã hủy đơn ${code}`);
    renderMemberView();
  } catch (err) {
    toast(err.message, true);
  }
}

async function submitDeposit(e) {
  e.preventDefault();
  const btn = document.getElementById("depositSubmitBtn");
  const amount = Number(document.getElementById("depositAmount").value);
  if (!Number.isFinite(amount) || amount <= 0) {
    toast("Vui lòng nhập số tiền nạp lớn hơn 0.", true);
    return;
  }
  btn.disabled = true;
  try {
    const res = await apiFetch("/wallet/deposits", {
      method: "POST",
      body: JSON.stringify({ amount }),
    });
    const box = document.getElementById("depositQrResult");
    box.classList.remove("hidden");
    box.innerHTML = `
      <div class="qr-box">
        <img src="${esc(res.qrImageUrl)}" alt="VietQR ${esc(res.txCode)}" onerror="this.style.display='none'" />
        <div style="flex:1;min-width:210px;">
          <div class="badge badge-warn" style="margin-bottom:8px;">Đang chờ xác nhận (${esc(res.txCode)})</div>
          <div><strong>Ngân hàng:</strong> ${esc(res.bankId)} · ${esc(res.accountNo)}</div>
          <div><strong>Chủ tài khoản:</strong> ${esc(res.accountName)}</div>
          <div><strong>Số tiền:</strong> ${fmtVnd(res.amount)}</div>
          <div><strong>Nội dung CK:</strong> <code>${esc(res.transferContent)}</code></div>
          <p class="muted" style="margin:8px 0 0;">
            Vui lòng chuyển khoản đúng nội dung. Số dư ví sẽ được cộng ngay sau khi quản trị viên xác nhận.
          </p>
        </div>
      </div>`;
    toast(`Đã tạo lệnh nạp ${fmtVnd(res.amount)} thành công.`);
    loadWalletTransactions();
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
}

async function loadWalletTransactions() {
  if (!state.user || state.user.role !== "USER") return;
  const type = document.getElementById("walletTxTypeFilter").value;
  const qs = new URLSearchParams({ size: "30" });
  if (type) qs.set("type", type);
  try {
    const res = await apiFetch(`/wallet/transactions?${qs.toString()}`);
    const rows = res.data || [];
    const wrap = document.getElementById("walletTxTableWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Chưa có giao dịch ví nào.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Mã GD</th><th>Loại</th><th>Số tiền</th><th>Trạng thái</th></tr></thead>
          <tbody>
            ${rows
              .map(
                (t) => `
              <tr>
                <td><code>${esc(t.txCode)}</code></td>
                <td>${esc(t.type)}</td>
                <td><strong>${fmtVnd(t.amount)}</strong></td>
                <td>${statusBadge(t.status)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

function previewProfileAvatar(e) {
  const file = e.target.files?.[0];
  if (!file) return;
  if (file.size > 5 * 1024 * 1024) {
    toast("Ảnh đại diện vượt quá dung lượng tối đa 5MB.", true);
    e.target.value = "";
    return;
  }
  const preview = document.getElementById("profAvatarPreview");
  if (preview) {
    preview.src = URL.createObjectURL(file);
  }
}

async function uploadAvatarFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  const resp = await fetch(`${API}/users/me/avatar`, {
    method: "POST",
    headers: state.token ? { Authorization: `Bearer ${state.token}` } : {},
    body: formData,
  });
  let data = null;
  try {
    data = await resp.json();
  } catch {
    data = null;
  }
  if (!resp.ok) {
    throw new Error(data?.message || data?.detail || `Lỗi tải ảnh (${resp.status})`);
  }
  return data;
}

async function uploadProfileAvatarNow() {
  const input = document.getElementById("profAvatarFile");
  const file = input?.files?.[0];
  if (!file) {
    toast("Vui lòng chọn một tệp ảnh trước khi tải lên.", true);
    return;
  }
  const btn = document.getElementById("uploadAvatarBtn");
  if (btn) btn.disabled = true;
  try {
    await uploadAvatarFile(file);
    toast("Đã cập nhật ảnh đại diện!");
    await renderMemberView();
  } catch (err) {
    toast(err.message, true);
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function submitProfileUpdate(e) {
  e.preventDefault();
  const payload = {
    fullName: document.getElementById("profFullName").value.trim(),
    phone: document.getElementById("profPhone").value.trim() || null,
  };
  const cccd = document.getElementById("profCccd").value.trim();
  if (cccd) payload.cccd = cccd;

  try {
    const file = document.getElementById("profAvatarFile")?.files?.[0];
    if (file) {
      await uploadAvatarFile(file);
    }
    await apiFetch("/users/me", { method: "PATCH", body: JSON.stringify(payload) });
    toast("Cập nhật hồ sơ thành công!");
    await renderMemberView();
  } catch (err) {
    toast(err.message, true);
  }
}

async function submitPasswordChange(e) {
  e.preventDefault();
  try {
    await apiFetch("/users/me/password", {
      method: "PATCH",
      body: JSON.stringify({
        oldPassword: document.getElementById("pwdOld").value,
        newPassword: document.getElementById("pwdNew").value,
      }),
    });
    document.getElementById("pwdOld").value = "";
    document.getElementById("pwdNew").value = "";
    toast("Đổi mật khẩu thành công!");
  } catch (err) {
    toast(err.message, true);
  }
}

/* ==================== Complaints View (USER) ==================== */
function renderComplaintsView() {
  toggleComplaintStaffSection();
  loadMyComplaints();
}

function toggleComplaintStaffSection() {
  const tt = document.getElementById("cmpTargetType")?.value || "ROOM";
  const needStaff = tt !== "ROOM";
  document.getElementById("cmpLookupBtnWrap")?.classList.toggle("hidden", !needStaff);
  document.getElementById("cmpStaffSelectWrap")?.classList.toggle("hidden", !needStaff);
}

async function lookupComplaintOnDutyStaff() {
  const bookingCode = document.getElementById("cmpBookingCode").value.trim().toUpperCase();
  const targetType = document.getElementById("cmpTargetType").value;
  if (!bookingCode) {
    toast("Vui lòng nhập Mã đơn trước khi tìm nhân sự trực ca.", true);
    return;
  }
  try {
    const res = await apiFetch("/complaints/on-duty-staff", {
      method: "POST",
      body: JSON.stringify({ bookingCode, targetType }),
    });
    const list = res.data || [];
    const sel = document.getElementById("cmpTargetStaffId");
    if (list.length === 0) {
      sel.innerHTML = `<option value="">Không tìm thấy nhân sự trực ca trong khoảng lưu trú</option>`;
      toast("Không có nhân sự trực ca khớp khoảng lưu trú của đơn.", true);
      return;
    }
    sel.innerHTML = list
      .map(
        (s) =>
          `<option value="${s.id}">${esc(s.fullName)} (${esc(s.workDate)} · ${esc(s.shiftType)})</option>`
      )
      .join("");
    toast(`Đã tải ${list.length} nhân sự trực ca.`);
  } catch (err) {
    toast(err.message, true);
  }
}

async function submitComplaint(e) {
  e.preventDefault();
  const targetType = document.getElementById("cmpTargetType").value;
  const staffVal = document.getElementById("cmpTargetStaffId").value;
  const payload = {
    bookingCode: document.getElementById("cmpBookingCode").value.trim().toUpperCase(),
    targetType,
    targetStaffId: targetType === "ROOM" ? null : staffVal ? Number(staffVal) : null,
    reason: document.getElementById("cmpReason").value.trim(),
  };
  try {
    await apiFetch("/complaints", { method: "POST", body: JSON.stringify(payload) });
    document.getElementById("cmpReason").value = "";
    toast("Đã gửi phiếu khiếu nại thành công!");
    loadMyComplaints();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadMyComplaints() {
  if (!state.user || state.user.role !== "USER") return;
  try {
    const res = await apiFetch("/complaints/me?size=30");
    const rows = res.data || [];
    const wrap = document.getElementById("myComplaintsWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Bạn chưa gửi khiếu nại nào.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Đơn / Đối tượng</th><th>Nội dung &amp; Phản hồi</th><th>Trạng thái</th></tr></thead>
          <tbody>
            ${rows
              .map(
                (c) => `<tr>
                  <td><strong>${esc(c.bookingCode)}</strong><br><span class="muted">${esc(c.targetType)}${c.targetStaffName ? " · " + esc(c.targetStaffName) : ""}</span></td>
                  <td>${esc(c.reason)}${c.adminResponse ? `<br><span class="muted"><strong>Phản hồi:</strong> ${esc(c.adminResponse)}</span>` : ""}</td>
                  <td>${statusBadge(c.status)}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

/* ==================== Staff Operations ==================== */
async function submitStaffLookup(e) {
  e.preventDefault();
  const bookingCode = document.getElementById("staffLookupCode").value.trim() || null;
  const cccd = document.getElementById("staffLookupCccd").value.trim() || null;
  if (!bookingCode && !cccd) {
    toast("Vui lòng nhập Mã đơn hoặc CCCD 12 số.", true);
    return;
  }
  try {
    const res = await apiFetch("/staff/bookings/lookup", {
      method: "POST",
      body: JSON.stringify({ bookingCode, cccd }),
    });
    const rows = res.data || [];
    const wrap = document.getElementById("staffLookupResults");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Không tìm thấy đơn phù hợp.</div>`;
      return;
    }
    wrap.innerHTML = rows
      .map(
        (b) => `
      <div class="card-soft" style="margin-bottom:10px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong>${esc(b.bookingCode)} · Phòng ${esc(b.roomNumber)} (${esc(b.roomTypeName)})</strong>
          ${statusBadge(b.status)}
        </div>
        <div class="muted" style="margin:6px 0;">
          Khách: <strong>${esc(b.customerName || b.guestName || "—")}</strong> ·
          ${b.checkIn} → ${b.checkOut} ·
          Cần thu tại quầy: <strong>${fmtVnd(b.amountDueAtCounter)}</strong>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
          ${
            ["APPROVED", "CONFIRMED"].includes(b.status)
              ? `<button class="btn btn-primary btn-sm" onclick="openCheckInModal(${b.id}, '${esc(b.bookingCode)}', '${b.status}', ${Number(b.amountDueAtCounter || 0)})">Nhận phòng (Check-in)</button>
                 <button class="btn btn-danger btn-sm" onclick="markNoShow(${b.id}, '${esc(b.bookingCode)}')">Đánh dấu No-show</button>`
              : ""
          }
          ${
            b.status === "CHECKED_IN"
              ? `<button class="btn btn-primary btn-sm" onclick="doStaffCheckOut(${b.id}, '${esc(b.bookingCode)}')">Trả phòng (Check-out)</button>`
              : ""
          }
        </div>
      </div>`
      )
      .join("");
  } catch (err) {
    toast(err.message, true);
  }
}

function openCheckInModal(id, code, status, due) {
  document.getElementById("ciBookingId").value = id;
  document.getElementById("ciBookingSummary").textContent =
    `Đơn ${code} — Số tiền cần thu tại quầy: ${fmtVnd(due)}`;
  document.getElementById("ciVerifiedCccd").value = document.getElementById("staffLookupCccd").value.trim();
  document.getElementById("ciCollectCash").checked = status === "APPROVED";
  openModal("checkInModal");
}

async function submitStaffCheckIn(e) {
  e.preventDefault();
  const id = document.getElementById("ciBookingId").value;
  try {
    const res = await apiFetch(`/staff/bookings/${id}/check-in`, {
      method: "PATCH",
      body: JSON.stringify({
        verifiedCccd: document.getElementById("ciVerifiedCccd").value.trim(),
        collectCashAtCounter: document.getElementById("ciCollectCash").checked,
      }),
    });
    closeModal("checkInModal");
    toast(`Nhận phòng thành công cho đơn ${res.bookingCode}!`);
    submitStaffLookup(new Event("submit"));
  } catch (err) {
    toast(err.message, true);
  }
}

async function doStaffCheckOut(id, code) {
  if (!confirm(`Xác nhận trả phòng cho đơn ${code}?`)) return;
  try {
    await apiFetch(`/staff/bookings/${id}/check-out`, { method: "PATCH" });
    toast(`Trả phòng thành công cho đơn ${code}!`);
    document.getElementById("staffLookupResults").innerHTML = "";
  } catch (err) {
    toast(err.message, true);
  }
}

async function markNoShow(id, code) {
  if (!confirm(`Xác nhận đánh dấu No-show cho đơn ${code}?`)) return;
  try {
    await apiFetch(`/staff/bookings/${id}/no-show`, { method: "PATCH" });
    toast(`Đã chuyển đơn ${code} sang trạng thái No-show.`);
    document.getElementById("staffLookupResults").innerHTML = "";
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadMyShifts() {
  const isStaff = state.user && state.user.role === "STAFF";
  const shiftsCard = document.getElementById("staffMyShiftsCard");
  const titleEl = document.getElementById("staffViewTitle");
  const descEl = document.getElementById("staffViewDesc");

  shiftsCard.classList.toggle("hidden", !isStaff);
  if (isStaff) {
    titleEl.textContent = "Quầy Lễ tân & Ca trực";
    descEl.textContent = "Tra cứu đơn tại quầy, làm thủ tục Check-in/Check-out, No-show và xem lịch ca trực.";
  } else {
    titleEl.textContent = "Nghiệp vụ Quầy Lễ tân";
    descEl.textContent = "Tra cứu đơn tại quầy, hỗ trợ Check-in, Check-out và xử lý No-show.";
    return;
  }

  const qs = new URLSearchParams({ size: "50" });
  const fr = document.getElementById("shiftFromDate").value;
  const to = document.getElementById("shiftToDate").value;
  if (fr) qs.set("fromDate", fr);
  if (to) qs.set("toDate", to);

  try {
    const res = await apiFetch(`/staff/shifts/me?${qs.toString()}`);
    const rows = res.data || [];
    const wrap = document.getElementById("myShiftsWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Chưa có ca trực trong khoảng ngày này.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Ngày</th><th>Ca</th><th>Nhiệm vụ</th><th>Phòng</th></tr></thead>
          <tbody>
            ${rows
              .map(
                (s) => `
              <tr>
                <td><strong>${s.workDate}</strong></td>
                <td>${esc(s.shiftType)}</td>
                <td><span class="badge ${s.dutyRole === "RECEPTIONIST" ? "badge-info" : "badge-green"}">${s.dutyRole === "RECEPTIONIST" ? "Lễ tân" : "Buồng phòng"}</span></td>
                <td>${s.roomNumber ? "Phòng " + esc(s.roomNumber) : "Quầy Lễ tân"}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

/* ==================== Admin Dashboard ==================== */
function switchAdminTab(tab) {
  ["bookings", "complaints", "deposits", "users", "stats", "shifts", "rooms", "catalog"].forEach((t) => {
    document.getElementById(`atab-${t}`)?.classList.toggle("hidden", t !== tab);
  });
  document.querySelectorAll("[data-atab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.atab === tab);
  });
  if (tab === "bookings") loadAdminBookings();
  if (tab === "complaints") loadAdminComplaints();
  if (tab === "users") loadAdminUsers();
  if (tab === "stats") loadAdminStats();
}

async function loadAdminBookings() {
  if (!state.user || state.user.role !== "ADMIN") return;
  const st = document.getElementById("adminBookingStatus")?.value;
  const qs = new URLSearchParams({ size: "50" });
  if (st) qs.set("status", st);
  try {
    const res = await apiFetch(`/admin/bookings?${qs.toString()}`);
    const rows = res.data || [];
    const wrap = document.getElementById("adminBookingsWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Không có đơn đặt phòng nào.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Mã đơn</th><th>Khách &amp; Phòng</th><th>Ngày lưu trú</th><th>Giá cuối</th><th>Trạng thái</th><th>Thao tác</th></tr></thead>
          <tbody>
            ${rows
              .map(
                (b) => `<tr>
                  <td><strong>${esc(b.bookingCode)}</strong></td>
                  <td>${esc(b.customerName || b.guestName || "—")}<br><span class="muted">P.${esc(b.roomNumber)} · ${esc(b.roomTypeName)}</span></td>
                  <td>${b.checkIn} → ${b.checkOut}</td>
                  <td><strong>${fmtVnd(b.finalPrice)}</strong></td>
                  <td>${statusBadge(b.status)}</td>
                  <td style="white-space:nowrap;">
                    ${
                      b.status === "PENDING"
                        ? `<button class="btn btn-primary btn-sm" onclick="approveAdminBooking(${b.id}, '${esc(b.bookingCode)}')">Duyệt</button>
                           <button class="btn btn-danger btn-sm" onclick="rejectAdminBooking(${b.id}, '${esc(b.bookingCode)}')">Từ chối</button>`
                        : `<span class="muted">—</span>`
                    }
                  </td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

async function approveAdminBooking(id, code) {
  try {
    await apiFetch(`/admin/bookings/${id}/approve`, { method: "PATCH" });
    toast(`Đã duyệt đơn ${code}!`);
    loadAdminBookings();
  } catch (err) {
    toast(err.message, true);
  }
}

async function rejectAdminBooking(id, code) {
  const reason = prompt(`Nhập lý do từ chối đơn ${code}:`, "Phòng không khả dụng");
  if (reason === null) return;
  try {
    await apiFetch(`/admin/bookings/${id}/reject`, {
      method: "PATCH",
      body: JSON.stringify({ rejectReason: reason }),
    });
    toast(`Đã từ chối đơn ${code}.`);
    loadAdminBookings();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadAdminComplaints() {
  if (!state.user || state.user.role !== "ADMIN") return;
  const st = document.getElementById("adminComplaintStatus")?.value;
  const qs = new URLSearchParams({ size: "50" });
  if (st) qs.set("status", st);
  try {
    const res = await apiFetch(`/admin/complaints?${qs.toString()}`);
    const rows = res.data || [];
    const wrap = document.getElementById("adminComplaintsWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Không có phiếu khiếu nại nào.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Đơn / Khách</th><th>Đối tượng</th><th>Nội dung &amp; Phản hồi</th><th>Trạng thái</th><th>Xử lý</th></tr></thead>
          <tbody>
            ${rows
              .map((c) => {
                const closed = ["RESOLVED", "REJECTED"].includes(c.status);
                return `<tr>
                  <td><strong>${esc(c.bookingCode)}</strong> (P.${esc(c.roomNumber)})<br><span class="muted">${esc(c.customerName || "—")}</span></td>
                  <td>${esc(c.targetType)}${c.targetStaffName ? `<br><span class="muted">${esc(c.targetStaffName)}</span>` : ""}</td>
                  <td>${esc(c.reason)}${c.adminResponse ? `<br><span class="muted"><strong>Phản hồi:</strong> ${esc(c.adminResponse)}</span>` : ""}</td>
                  <td>${statusBadge(c.status)}</td>
                  <td style="white-space:nowrap;">
                    ${
                      closed
                        ? `<span class="muted">Đã đóng</span>`
                        : `<button class="btn btn-soft btn-sm" onclick="resolveAdminComplaint(${c.id}, 'IN_PROGRESS')">Tiếp nhận</button>
                           <button class="btn btn-primary btn-sm" onclick="resolveAdminComplaint(${c.id}, 'RESOLVED')">Giải quyết</button>
                           <button class="btn btn-danger btn-sm" onclick="resolveAdminComplaint(${c.id}, 'REJECTED')">Từ chối</button>`
                    }
                  </td>
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

async function resolveAdminComplaint(id, status) {
  let resp = null;
  if (status !== "IN_PROGRESS") {
    resp = prompt("Nhập nội dung phản hồi gửi khách hàng:", "Đã tiếp nhận và xử lý thỏa đáng.");
    if (resp === null) return;
  }
  try {
    await apiFetch(`/admin/complaints/${id}/resolve`, {
      method: "PATCH",
      body: JSON.stringify({ status, adminResponse: resp }),
    });
    toast("Đã cập nhật trạng thái khiếu nại!");
    loadAdminComplaints();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadAdminUsers() {
  if (!state.user || state.user.role !== "ADMIN") return;
  const qs = new URLSearchParams({ size: "100" });
  const kw = document.getElementById("adminUserKeyword")?.value.trim();
  const role = document.getElementById("adminUserRole")?.value;
  const st = document.getElementById("adminUserStatus")?.value;
  const tier = document.getElementById("adminUserTier")?.value;
  if (kw) qs.set("keyword", kw);
  if (role) qs.set("role", role);
  if (st) qs.set("status", st);
  if (tier) qs.set("memberTier", tier);

  try {
    const res = await apiFetch(`/admin/users?${qs.toString()}`);
    const rows = res.data || [];

    // Populate staff selector in Shifts tab dynamically from real STAFF accounts
    if (!kw && !role && !st && !tier) {
      const staffSel = document.getElementById("shiftStaffId");
      if (staffSel) {
        const staffList = rows.filter((u) => u.role === "STAFF");
        staffSel.innerHTML = staffList
          .map((s) => `<option value="${s.id}">${esc(s.fullName)} (${esc(s.email)})</option>`)
          .join("");
      }
    }

    const wrap = document.getElementById("adminUsersWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Không tìm thấy người dùng nào.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>Họ tên &amp; Email</th><th>Vai trò</th><th>Trạng thái</th><th>Hạng / Ví</th><th>Thao tác</th></tr></thead>
          <tbody>
            ${rows
              .map((u) => {
                const isAdm = u.role === "ADMIN";
                const nextStatus = u.status === "ACTIVE" ? "LOCKED" : "ACTIVE";
                const nextRole = u.role === "STAFF" ? "USER" : "STAFF";
                return `
                <tr>
                  <td>#${u.id}</td>
                  <td><strong>${esc(u.fullName)}</strong><br><span class="muted">${esc(u.email)} · ${esc(u.cccdMasked || "—")}</span></td>
                  <td><span class="badge ${u.role === "ADMIN" ? "badge-warn" : u.role === "STAFF" ? "badge-info" : "badge-green"}">${esc(u.role)}</span></td>
                  <td>${u.status === "LOCKED" ? `<span class="badge badge-danger">Đã khóa</span>` : `<span class="badge badge-green">Hoạt động</span>`}</td>
                  <td>${esc(u.memberTier)}<br><span class="muted">${fmtVnd(u.walletBalance)} · ${u.completedStaysCount} lần</span></td>
                  <td style="white-space:nowrap;">
                    ${
                      isAdm
                        ? `<span class="muted">Quản trị</span>`
                        : `<button class="btn ${u.status === "ACTIVE" ? "btn-danger" : "btn-primary"} btn-sm" onclick="adminPatchUser(${u.id}, {status: '${nextStatus}'})">${u.status === "ACTIVE" ? "Khóa" : "Mở khóa"}</button>
                           <button class="btn btn-soft btn-sm" onclick="adminPatchUser(${u.id}, {role: '${nextRole}'})">Chuyển ${nextRole}</button>`
                    }
                  </td>
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

async function adminPatchUser(userId, body) {
  try {
    await apiFetch(`/admin/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    });
    toast("Đã cập nhật tài khoản thành công!");
    loadAdminUsers();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadAdminStats() {
  if (!state.user || state.user.role !== "ADMIN") return;
  const qs = new URLSearchParams();
  const fr = document.getElementById("statsFromDate")?.value;
  const to = document.getElementById("statsToDate")?.value;
  const gb = document.getElementById("statsGroupBy")?.value || "day";
  if (fr) qs.set("fromDate", fr);
  if (to) qs.set("toDate", to);
  qs.set("groupBy", gb);

  try {
    const res = await apiFetch(`/admin/statistics/revenue?${qs.toString()}`);
    const s = res.summary;
    document.getElementById("statsKpiGrid").innerHTML = `
      <div class="kpi-card"><div class="kpi-label">Doanh thu thực tế</div><div class="kpi-value">${fmtVnd(s.totalRevenue)}</div></div>
      <div class="kpi-card"><div class="kpi-label">Tổng đơn (${res.fromDate} → ${res.toDate})</div><div class="kpi-value">${s.totalBookings} đơn</div></div>
      <div class="kpi-card"><div class="kpi-label">Check-in / Check-out</div><div class="kpi-value">${s.checkInCount} / ${s.checkOutCount}</div></div>
      <div class="kpi-card"><div class="kpi-label">Hiệu suất lấp đầy</div><div class="kpi-value">${s.occupancyRate}%</div></div>
      <div class="kpi-card"><div class="kpi-label">Khiếu nại (tỷ lệ)</div><div class="kpi-value">${s.totalComplaints} (${s.complaintRate}%)</div></div>
    `;
    document.getElementById("statsBreakdowns").innerHTML = `
      <div class="card">
        <h3 style="font-size:1rem;margin-bottom:10px;">Phân bổ hạng thành viên</h3>
        <div class="room-tags">
          <span class="badge badge-white">STANDARD: ${s.memberTierDistribution.STANDARD || 0}</span>
          <span class="badge badge-info">SILVER: ${s.memberTierDistribution.SILVER || 0}</span>
          <span class="badge badge-green">VIP: ${s.memberTierDistribution.VIP || 0}</span>
        </div>
        <h3 style="font-size:1rem;margin:14px 0 8px;">Tình trạng phòng</h3>
        <div class="room-tags">
          <span class="badge badge-green">Sẵn sàng: ${s.availableRooms}</span>
          <span class="badge badge-warn">Bảo trì: ${s.maintenanceRooms}</span>
        </div>
      </div>
      <div class="card">
        <h3 style="font-size:1rem;margin-bottom:10px;">Khiếu nại theo đối tượng</h3>
        <div class="room-tags">
          <span class="badge badge-white">Phòng: ${s.complaintsByTarget.ROOM || 0}</span>
          <span class="badge badge-info">Lễ tân: ${s.complaintsByTarget.RECEPTIONIST || 0}</span>
          <span class="badge badge-warn">Nhân viên: ${s.complaintsByTarget.STAFF || 0}</span>
        </div>
        <h3 style="font-size:1rem;margin:14px 0 8px;">Đơn theo trạng thái</h3>
        <div class="room-tags">
          ${Object.entries(s.bookingsByStatus)
            .filter(([, v]) => v > 0)
            .map(([k, v]) => `<span class="tag">${esc(k)}: ${v}</span>`)
            .join("") || '<span class="muted">Chưa có đơn trong khoảng ngày</span>'}
        </div>
      </div>
    `;
    const series = res.series || [];
    document.getElementById("statsSeriesWrap").innerHTML =
      series.length === 0
        ? `<div class="empty-state">Chưa có dữ liệu doanh thu trong khoảng ngày đã chọn.</div>`
        : `<div class="table-wrap"><table>
            <thead><tr><th>Thời gian</th><th>Doanh thu thực tế</th><th>Tổng đơn</th><th>Check-in</th><th>Check-out</th></tr></thead>
            <tbody>
              ${series
                .map(
                  (row) => `<tr>
                    <td><strong>${esc(row.period)}</strong></td>
                    <td><strong>${fmtVnd(row.revenue)}</strong></td>
                    <td>${row.bookingCount}</td>
                    <td>${row.checkInCount}</td>
                    <td>${row.checkOutCount}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table></div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadAdminDeposits() {
  if (!state.user || state.user.role !== "ADMIN") return;
  const st = document.getElementById("adminDepositStatus").value;
  const qs = new URLSearchParams({ size: "50" });
  if (st) qs.set("status", st);
  try {
    const res = await apiFetch(`/admin/wallet/deposits?${qs.toString()}`);
    const rows = res.data || [];
    const wrap = document.getElementById("adminDepositsWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Không có lệnh nạp ví nào.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Mã GD</th><th>Thành viên</th><th>Số tiền</th><th>Trạng thái</th><th>Thao tác</th></tr></thead>
          <tbody>
            ${rows
              .map(
                (d) => `
              <tr>
                <td><code>${esc(d.txCode)}</code></td>
                <td><strong>${esc(d.userFullName || "User #" + d.userId)}</strong><br><span class="muted">${esc(d.userEmail || "")} · ${esc(d.userMemberTier || "")}</span></td>
                <td><strong>${fmtVnd(d.amount)}</strong></td>
                <td>${statusBadge(d.status)}</td>
                <td>
                  ${
                    d.status === "PENDING"
                      ? `<button class="btn btn-primary btn-sm" onclick="approveDeposit(${d.id}, '${esc(d.txCode)}')">Duyệt</button>
                         <button class="btn btn-danger btn-sm" onclick="rejectDeposit(${d.id}, '${esc(d.txCode)}')">Từ chối</button>`
                      : `<span class="muted">—</span>`
                  }
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

async function approveDeposit(txId, code) {
  try {
    await apiFetch(`/admin/wallet/deposits/${txId}/approve`, { method: "PATCH" });
    toast(`Đã duyệt nạp ví ${code}!`);
    loadAdminDeposits();
  } catch (err) {
    toast(err.message, true);
  }
}

async function rejectDeposit(txId, code) {
  const reason = prompt(`Lý do từ chối lệnh nạp ${code}:`, "Chưa nhận được chuyển khoản");
  if (reason === null) return;
  try {
    await apiFetch(`/admin/wallet/deposits/${txId}/reject`, {
      method: "PATCH",
      body: JSON.stringify({ rejectReason: reason || null }),
    });
    toast(`Đã từ chối lệnh nạp ${code}.`);
    loadAdminDeposits();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadAdminShifts() {
  if (!state.user || state.user.role !== "ADMIN") return;
  try {
    const res = await apiFetch("/admin/shifts?size=50");
    const rows = res.data || [];
    const wrap = document.getElementById("adminShiftsWrap");
    if (rows.length === 0) {
      wrap.innerHTML = `<div class="empty-state">Chưa có ca trực nào.</div>`;
      return;
    }
    wrap.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Ngày</th><th>Ca</th><th>Nhân viên</th><th>Phòng</th></tr></thead>
          <tbody>
            ${rows
              .map(
                (s) => `
              <tr>
                <td>${s.workDate}</td>
                <td>${esc(s.shiftType)}</td>
                <td><strong>${esc(s.staffFullName || "NV #" + s.staffId)}</strong></td>
                <td>${s.roomNumber ? `Phòng ${esc(s.roomNumber)}` : "Quầy Lễ tân"}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

async function submitAdminShift(e) {
  e.preventDefault();
  const roomVal = document.getElementById("shiftRoomId").value;
  try {
    await apiFetch("/admin/shifts", {
      method: "POST",
      body: JSON.stringify({
        staffId: Number(document.getElementById("shiftStaffId").value),
        roomId: roomVal ? Number(roomVal) : null,
        workDate: document.getElementById("shiftWorkDate").value,
        shiftType: document.getElementById("shiftType").value,
      }),
    });
    toast("Phân công ca trực thành công!");
    loadAdminShifts();
  } catch (err) {
    toast(err.message, true);
  }
}

function renderNewRoomAmenityChips() {
  const wrap = document.getElementById("newRoomAmenityChips");
  if (!wrap) return;
  wrap.innerHTML = state.amenities
    .map(
      (a) => `
    <span class="chip ${state.selectedNewRoomAmenities.has(a.id) ? "selected" : ""}"
          onclick="toggleNewRoomAmenity(${a.id})">${esc(a.name)}</span>`
    )
    .join("");
}

function toggleNewRoomAmenity(id) {
  if (state.selectedNewRoomAmenities.has(id)) state.selectedNewRoomAmenities.delete(id);
  else state.selectedNewRoomAmenities.add(id);
  renderNewRoomAmenityChips();
}

async function loadAdminRooms() {
  if (!state.user || state.user.role !== "ADMIN") return;
  try {
    const res = await apiFetch("/admin/rooms?size=100");
    state.adminRooms = res.data || [];

    const shiftRoomSel = document.getElementById("shiftRoomId");
    shiftRoomSel.innerHTML =
      `<option value="">— Ca Lễ tân —</option>` +
      state.adminRooms
        .map((r) => `<option value="${r.id}">Phòng ${esc(r.roomNumber)} — ${esc(r.roomType.name)} (${r.roomType.requiredStaffCount} NV)</option>`)
        .join("");

    document.getElementById("adminRoomsWrap").innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Phòng</th><th>Loại</th><th>Trạng thái</th><th>Thao tác</th></tr></thead>
          <tbody>
            ${state.adminRooms
              .map(
                (r) => `
              <tr>
                <td><strong>${esc(r.roomNumber)}</strong> (T${r.floor})</td>
                <td>${esc(r.roomType.name)}</td>
                <td>${statusBadge(r.status)}</td>
                <td style="white-space:nowrap;">
                  <button class="btn btn-soft btn-sm" onclick="toggleRoomMaintenance(${r.id}, '${r.status}')">
                    ${r.status === "AVAILABLE" ? "Bảo trì" : "Mở bán"}
                  </button>
                  <button class="btn btn-danger btn-sm" onclick="deleteAdminRoom(${r.id}, '${esc(r.roomNumber)}')">Xóa</button>
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  } catch (err) {
    toast(err.message, true);
  }
}

async function submitAdminCreateRoom(e) {
  e.preventDefault();
  try {
    await apiFetch("/admin/rooms", {
      method: "POST",
      body: JSON.stringify({
        roomNumber: document.getElementById("newRoomNumber").value.trim(),
        floor: Number(document.getElementById("newRoomFloor").value),
        roomTypeId: Number(document.getElementById("newRoomTypeId").value),
        status: document.getElementById("newRoomStatus").value,
        description: document.getElementById("newRoomDesc").value.trim() || null,
        amenityIds: [...state.selectedNewRoomAmenities],
        imageUrls: [],
      }),
    });
    document.getElementById("newRoomNumber").value = "";
    document.getElementById("newRoomDesc").value = "";
    state.selectedNewRoomAmenities.clear();
    renderNewRoomAmenityChips();
    toast("Tạo phòng mới thành công!");
    loadAdminRooms();
    loadPublicRooms();
  } catch (err) {
    toast(err.message, true);
  }
}

async function toggleRoomMaintenance(roomId, currentStatus) {
  const nextStatus = currentStatus === "AVAILABLE" ? "MAINTENANCE" : "AVAILABLE";
  try {
    await apiFetch(`/admin/rooms/${roomId}`, {
      method: "PATCH",
      body: JSON.stringify({ status: nextStatus }),
    });
    toast("Đã cập nhật trạng thái phòng!");
    loadAdminRooms();
    loadPublicRooms();
  } catch (err) {
    toast(err.message, true);
  }
}

async function deleteAdminRoom(roomId, num) {
  if (!confirm(`Xác nhận xóa phòng ${num}?`)) return;
  try {
    await apiFetch(`/admin/rooms/${roomId}`, { method: "DELETE" });
    toast(`Đã xóa phòng ${num}`);
    loadAdminRooms();
    loadPublicRooms();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadAdminCatalog() {
  if (!state.user || state.user.role !== "ADMIN") return;
  await Promise.all([loadRoomTypes(), loadAmenities()]);

  document.getElementById("adminRoomTypesWrap").innerHTML = `
    <div class="table-wrap">
      <table>
        <thead><tr><th>Loại phòng</th><th>Giá/đêm</th><th>NV/ca</th><th></th></tr></thead>
        <tbody>
          ${state.roomTypes
            .map(
              (rt) => `
            <tr>
              <td><strong>${esc(rt.name)}</strong></td>
              <td>${fmtVnd(rt.basePrice)}</td>
              <td>${rt.requiredStaffCount}</td>
              <td><button class="btn btn-danger btn-sm" onclick="deleteRoomType(${rt.id}, '${esc(rt.name)}')">Xóa</button></td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>`;

  document.getElementById("adminAmenitiesWrap").innerHTML = `
    <div class="table-wrap">
      <table>
        <thead><tr><th>Tiện nghi</th><th>Mô tả</th><th></th></tr></thead>
        <tbody>
          ${state.amenities
            .map(
              (a) => `
            <tr>
              <td><strong>${esc(a.name)}</strong></td>
              <td class="muted">${esc(a.description || "")}</td>
              <td><button class="btn btn-danger btn-sm" onclick="deleteAmenity(${a.id}, '${esc(a.name)}')">Xóa</button></td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>`;
}

async function submitAdminCreateRoomType(e) {
  e.preventDefault();
  try {
    await apiFetch("/admin/room-types", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("rtName").value.trim(),
        basePrice: Number(document.getElementById("rtBasePrice").value),
        maxGuests: Number(document.getElementById("rtMaxGuests").value),
        areaSqm: Number(document.getElementById("rtAreaSqm").value) || null,
        requiredStaffCount: Number(document.getElementById("rtStaffCount").value),
        description: document.getElementById("rtDesc").value.trim() || null,
      }),
    });
    document.getElementById("rtName").value = "";
    document.getElementById("rtDesc").value = "";
    toast("Đã thêm loại phòng mới!");
    loadAdminCatalog();
  } catch (err) {
    toast(err.message, true);
  }
}

async function deleteRoomType(id, name) {
  if (!confirm(`Xóa loại phòng "${name}"?`)) return;
  try {
    await apiFetch(`/admin/room-types/${id}`, { method: "DELETE" });
    toast(`Đã xóa loại phòng ${name}`);
    loadAdminCatalog();
  } catch (err) {
    toast(err.message, true);
  }
}

async function submitAdminCreateAmenity(e) {
  e.preventDefault();
  try {
    await apiFetch("/admin/amenities", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("amName").value.trim(),
        icon: document.getElementById("amIcon").value.trim() || null,
        description: document.getElementById("amDesc").value.trim() || null,
      }),
    });
    document.getElementById("amName").value = "";
    document.getElementById("amIcon").value = "";
    document.getElementById("amDesc").value = "";
    toast("Đã thêm tiện nghi mới!");
    loadAdminCatalog();
  } catch (err) {
    toast(err.message, true);
  }
}

async function deleteAmenity(id, name) {
  if (!confirm(`Xóa tiện nghi "${name}"?`)) return;
  try {
    await apiFetch(`/admin/amenities/${id}`, { method: "DELETE" });
    toast(`Đã xóa tiện nghi ${name}`);
    loadAdminCatalog();
  } catch (err) {
    toast(err.message, true);
  }
}

/* ==================== Bootstrap ==================== */
document.addEventListener("DOMContentLoaded", async () => {
  document.getElementById("shiftWorkDate").value = todayStr(0);
  const sf = document.getElementById("statsFromDate");
  const st = document.getElementById("statsToDate");
  if (sf) sf.value = todayStr(-29);
  if (st) st.value = todayStr(7);
  await syncCurrentUser();
  await Promise.all([loadAmenities(), loadRoomTypes()]);
  goRoleHome();
});
