const colors = ['#124e43', '#e16b47', '#588c84', '#96714d', '#6276a4', '#9a5d7d'];
const letters = ['a', 'b', 'c', 'd', 'e', 'f'];
const defaults = [300, 200, 0, 0, 0, 0];
const form = document.querySelector('#optimizerForm');
const specCount = document.querySelector('#specCount');
const specList = document.querySelector('#specList');
const resultBody = document.querySelector('#resultBody');
const preview = document.querySelector('#coilPreview');
const errorEl = document.querySelector('#formError');

function renderInputs() {
  const count = Number(specCount.value);
  const oldValues = [...specList.querySelectorAll('input')].map((el) => el.value);
  specList.innerHTML = letters.map((letter, i) => {
    const active = i < count;
    const value = active ? (oldValues[i] || defaults[i] || '') : 0;
    return `<label class="spec-row" style="--spec-color:${colors[i]}">
      <span class="spec-id">${letter}</span>
      <input aria-label="规格 ${letter} 的宽度" data-index="${i}" type="number" min="0.01" step="0.01" value="${value}" ${active ? 'required' : 'disabled'} />
      <small>mm</small>
    </label>`;
  }).join('');
}

const fmt = (n) => Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/0+$/,'').replace(/\.$/,'');

function renderResults(results, coil, widths, coilWeight) {
  const totalW = Number.isFinite(coilWeight) && coilWeight > 0 ? coilWeight : null;
  const kg = (v) => `${v.toFixed(2)} kg`;
  const partW = (width, count) => totalW * (width * count) / coil;
  document.querySelector('#resultCount').textContent = results.length;
  resultBody.innerHTML = results.map((r, index) => {
    const waste = Math.max(0, coil - r.total);
    const rate = r.total / coil * 100;
    const combo = r.counts.map((n,i) => n ? `<span class="chip" style="--chip:${colors[i]}">${letters[i]} × ${n}</span>` : '').join('');
    const plan = r.counts.map((n,i) => n ? `${fmt(widths[i])}*${n}` : '').filter(Boolean).join('+');
    const detail = totalW === null ? '' : `<ul class="weight-list">${r.counts.map((n,i) => n
      ? `<li style="--c:${colors[i]}"><i></i><span>${letters[i]}规格 ${fmt(widths[i])}mm</span><b>${kg(partW(widths[i], n))}</b></li>`
      : '').join('')}</ul>`;
    const wasteKg = totalW === null ? '' : `<small class="scrap-weight">${kg(totalW * waste / coil)}</small>`;
    return `<tr><td class="rank ${index < 3 ? 'top' : ''}">${String(index+1).padStart(2,'0')}</td><td><div class="combo">${combo}</div></td><td class="cut-plan"><span class="plan-text">${plan}</span>${detail}</td><td class="number">${fmt(r.total)} mm</td><td class="number waste">${fmt(waste)} mm${wasteKg}</td><td><div class="rate"><div class="rate-bar"><i style="width:${rate}%"></i></div><span>${rate.toFixed(2)}%</span></div></td></tr>`;
  }).join('');
  const best = results[0];
  preview.innerHTML = best ? best.counts.map((count,i) => Array.from({length:count}, () => `<div class="strip" style="width:${widths[i]/coil*100}%;background:${colors[i]}">${letters[i]}</div>`).join('')).join('') + (coil-best.total > 1e-7 ? `<div class="scrap" style="width:${(coil-best.total)/coil*100}%">边料</div>` : '') : '';
}

async function calculate(event) {
  event?.preventDefault();
  errorEl.textContent = '';
  const coil = Number(document.querySelector('#coilWidth').value);
  const weightInput = document.querySelector('#coilWeight');
  const coilWeight = Number(weightInput?.value);
  const count = Number(specCount.value);
  const widths = [...specList.querySelectorAll('input')].slice(0,count).map(el => Number(el.value));
  if (!Number.isFinite(coil) || coil <= 0) return errorEl.textContent = '请输入大于 0 的原卷宽度。';
  if (widths.some(w => !Number.isFinite(w) || w <= 0)) return errorEl.textContent = '请完整填写所有启用规格的宽度。';
  if (widths.some(w => w > coil)) return errorEl.textContent = '成品规格宽度不能大于原卷宽度。';
  if (weightInput && weightInput.value !== '' && (!Number.isFinite(coilWeight) || coilWeight <= 0)) return errorEl.textContent = '卷重请填写大于 0 的数值，留空则不计算重量。';
  const button = form.querySelector('.calculate-btn');
  button.disabled = true;
  button.querySelector('span').textContent = '正在优化计算…';
  try {
    const response = await fetch('/api/optimize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ coil_width: coil, widths })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '服务器计算失败。');
    if (!data.results.length) throw new Error('当前参数没有可行的排刀方案。');
    renderResults(data.results, coil, widths, coilWeight);
  } catch (error) {
    errorEl.textContent = error.message === 'Failed to fetch'
      ? '无法连接 Python 后台，请先运行 server.py。'
      : error.message;
  } finally {
    button.disabled = false;
    button.querySelector('span').textContent = '开始优化计算';
  }
}

specCount.addEventListener('change', () => { renderInputs(); calculate(); });
form.addEventListener('submit', calculate);
document.querySelector('#coilWeight')?.addEventListener('change', calculate);
renderInputs();

let loginType = 'username';
let currentUser = null;

async function api(url, options = {}) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch(url, {
      credentials: 'same-origin',
      ...options,
      signal: controller.signal,
      headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...(options.headers || {}) }
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '请求失败，请稍后重试。');
    return data;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('连接服务超时，请确认服务已启动后重试。');
    if (error instanceof TypeError) throw new Error('无法连接服务器，请确认服务已启动，并从 http://127.0.0.1:8000 打开页面。');
    throw error;
  } finally {
    window.clearTimeout(timeout);
  }
}

function switchAuthPage(register) {
  document.querySelector('#loginCard').hidden = register;
  document.querySelector('#registerCard').hidden = !register;
  document.querySelector('#authScreen').setAttribute('aria-label', register ? '注册申请' : '账号登录');
  document.querySelector(register ? '#regUsername' : '#loginAccount').focus();
}

function enterSystem(user) {
  currentUser = user;
  document.querySelector('#authScreen').hidden = true;
  document.querySelector('#profileScreen').hidden = true;
  document.querySelector('#adminScreen').hidden = !user.is_super || !user.admin_mode;
  document.querySelector('.app-shell').hidden = !!user.is_super && !!user.admin_mode;
  if (user.is_super && user.admin_mode) loadAdminUsers();
  else calculate();
}

function showLogin(message = '') {
  currentUser = null;
  document.querySelector('#authScreen').hidden = false;
  document.querySelector('#loginCard').hidden = false;
  document.querySelector('#registerCard').hidden = true;
  document.querySelector('#profileScreen').hidden = true;
  document.querySelector('#adminScreen').hidden = true;
  document.querySelector('.app-shell').hidden = false;
  document.querySelector('#loginMessage').textContent = message;
  document.querySelector('#loginPassword').value = '';
}

document.querySelectorAll('[data-login-type]').forEach((button) => button.addEventListener('click', () => {
  loginType = button.dataset.loginType;
  document.querySelectorAll('[data-login-type]').forEach((item) => item.classList.toggle('active', item === button));
  const input = document.querySelector('#loginAccount');
  const phoneMode = loginType === 'phone';
  document.querySelector('#loginAccountLabel').firstChild.textContent = phoneMode ? '手机号' : '用户名';
  input.placeholder = phoneMode ? '请输入 11 位手机号' : '请输入用户名';
  input.autocomplete = phoneMode ? 'tel' : 'username';
  input.inputMode = phoneMode ? 'numeric' : 'text';
  input.pattern = phoneMode ? '[0-9]{11}' : '.{2,32}';
  input.maxLength = phoneMode ? 11 : 32;
}));

document.querySelector('#showRegister').addEventListener('click', () => switchAuthPage(true));
document.querySelector('#showLogin').addEventListener('click', () => switchAuthPage(false));

document.querySelector('#loginForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = document.querySelector('#loginMessage');
  message.textContent = '正在验证账号…';
  try {
    const data = await api('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        account: document.querySelector('#loginAccount').value.trim(),
        password: document.querySelector('#loginPassword').value,
        login_type: loginType,
        admin_login: document.querySelector('#adminLogin').checked
      })
    });
    enterSystem({ ...data.user, admin_mode: document.querySelector('#adminLogin').checked });
  } catch (error) { message.textContent = error.message; }
});

document.querySelector('#registerForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = document.querySelector('#registerMessage');
  const password = document.querySelector('#regPassword').value;
  if (password !== document.querySelector('#regConfirm').value) {
    message.textContent = '两次输入的密码不一致。';
    return;
  }
  message.textContent = '正在提交注册申请…';
  try {
    const data = await api('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        username: document.querySelector('#regUsername').value.trim(),
        real_name: document.querySelector('#regName').value.trim(),
        password,
        phone: document.querySelector('#regPhone').value.trim(),
        email: document.querySelector('#regEmail').value.trim()
      })
    });
    switchAuthPage(false);
    document.querySelector('#loginMessage').textContent = data.message;
    document.querySelector('#registerForm').reset();
  } catch (error) { message.textContent = error.message; }
});

function openProfile() {
  if (!currentUser) return;
  document.querySelector('#profileUsername').value = currentUser.username;
  document.querySelector('#profileName').value = currentUser.real_name;
  document.querySelector('#profilePhone').value = currentUser.phone;
  document.querySelector('#profileEmail').value = currentUser.email;
  document.querySelector('#profileMessage').textContent = '';
  document.querySelector('#passwordMessage').textContent = '';
  document.querySelector('#profileScreen').hidden = false;
}
document.querySelector('#profileOpen').addEventListener('click', openProfile);
document.querySelector('#adminProfileOpen').addEventListener('click', openProfile);
document.querySelector('#profileClose').addEventListener('click', () => { document.querySelector('#profileScreen').hidden = true; });

document.querySelector('#profileForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = document.querySelector('#profileMessage');
  try {
    const data = await api('/api/profile/update', { method: 'POST', body: JSON.stringify({
      phone: document.querySelector('#profilePhone').value.trim(),
      email: document.querySelector('#profileEmail').value.trim()
    }) });
    currentUser = { ...currentUser, ...data.user };
    message.textContent = '个人资料已保存。';
  } catch (error) { message.textContent = error.message; }
});

document.querySelector('#passwordForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = document.querySelector('#passwordMessage');
  if (document.querySelector('#newPassword').value !== document.querySelector('#newPasswordConfirm').value) {
    message.textContent = '两次输入的新密码不一致。';
    return;
  }
  try {
    const data = await api('/api/profile/password', { method: 'POST', body: JSON.stringify({
      old_password: document.querySelector('#oldPassword').value,
      new_password: document.querySelector('#newPassword').value,
      confirm_password: document.querySelector('#newPasswordConfirm').value
    }) });
    document.querySelector('#passwordForm').reset();
    showLogin(data.message);
  } catch (error) { message.textContent = error.message; }
});

async function logout() {
  try { await api('/api/auth/logout', { method: 'POST', body: '{}' }); } catch { /* local sign-out still clears the protected view */ }
  showLogin();
}
document.querySelector('#logoutButton').addEventListener('click', logout);
document.querySelector('#adminLogout').addEventListener('click', logout);

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
}

async function loadAdminUsers() {
  const message = document.querySelector('#adminMessage');
  message.textContent = '正在读取账号列表…';
  try {
    const data = await api('/api/admin/users');
    const users = data.users;
    document.querySelector('#userTotal').textContent = users.length;
    document.querySelector('#userInactive').textContent = users.filter((user) => !user.is_active).length;
    document.querySelector('#userActive').textContent = users.filter((user) => user.is_active).length;
    document.querySelector('#adminUsers').innerHTML = users.map((user) => {
      const state = user.is_super ? '超级管理员' : user.is_active ? '已启用' : '未启用';
      const actions = user.is_super ? '<span class="admin-state active">受保护</span>' : user.is_active
        ? `<button class="danger" data-action="deactivate" data-id="${user.id}">停用</button>`
        : `<button data-action="activate" data-id="${user.id}">批准 / 启用</button><button class="danger" data-action="reject" data-id="${user.id}">拒绝并删除</button>`;
      return `<tr><td>${escapeHtml(user.username)}</td><td>${escapeHtml(user.real_name)}</td><td>${escapeHtml(user.phone)}</td><td>${escapeHtml(user.email)}</td><td>${escapeHtml(user.registered_at)}</td><td><span class="admin-state ${user.is_active ? 'active' : ''}">${state}</span></td><td><div class="admin-actions">${actions}</div></td></tr>`;
    }).join('');
    message.textContent = users.some((user) => !user.is_active)
      ? '“未启用”包含待审核申请和已停用账号；当前表结构没有单独的审核状态字段。'
      : '账号列表已更新。';
  } catch (error) { message.textContent = error.message; }
}

document.querySelector('#adminRefresh').addEventListener('click', loadAdminUsers);
document.querySelector('#adminUsers').addEventListener('click', async (event) => {
  const button = event.target.closest('button[data-action]');
  if (!button) return;
  const action = button.dataset.action;
  if (action === 'reject' && !confirm('确定删除这条未启用账号申请？此操作不可恢复。')) return;
  try {
    await api('/api/admin/user', { method: 'POST', body: JSON.stringify({ action, id: Number(button.dataset.id) }) });
    await loadAdminUsers();
  } catch (error) { document.querySelector('#adminMessage').textContent = error.message; }
});

api('/api/auth/me').then(({ user }) => enterSystem({ ...user, admin_mode: user.is_super }))
  .catch(() => showLogin());
