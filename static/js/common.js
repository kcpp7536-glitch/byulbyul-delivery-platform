/* ==========================================================================
   별별딜리버리 — 공용 스크립트 (로그인 · API · 탭 · 모달 · 토스트 · 채널 연동 카드)
   ========================================================================== */
(function () {
  'use strict';

  const ROLE = document.body.dataset.role || '';
  const App = (window.App = { ROLE, csrf: null, user: null, pollTimer: null });

  class ApiError extends Error {
    constructor(status, message) {
      super(message);
      this.status = status;
    }
  }
  App.ApiError = ApiError;

  App.esc = function (value) {
    return String(value === null || value === undefined ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  };

  App.won = function (n) {
    const num = Number(n || 0);
    return num.toLocaleString('ko-KR') + '원';
  };

  App.fmtTime = function (s) {
    if (!s) return '-';
    return String(s).slice(5, 16);
  };

  App.fmtDate = function (s) {
    if (!s) return '-';
    return String(s).slice(0, 10);
  };

  App.statusBadge = function (status, label) {
    return '<span class="badge st-' + App.esc(status) + '">' + App.esc(label || status) + '</span>';
  };

  App.channelBadge = function (channel, short, isTest) {
    let html = '<span class="ch-badge ch-' + App.esc(channel || 'direct') + '">' + App.esc(short || channel || '자체') + '</span>';
    if (isTest) html += '<span class="badge badge-test">테스트</span>';
    return html;
  };

  App.riderStatusBadge = function (status, label) {
    const map = { offline: '미출근', available: '배차 대기', rest: '휴식', busy: '운행 중' };
    return '<span class="badge st-' + App.esc(status) + '">' + App.esc(label || map[status] || status) + '</span>';
  };

  /* ---------------- Toast ---------------- */
  let toastTimer = null;
  App.toast = function (msg, type) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.className = 'toast is-show' + (type === 'error' ? ' is-error' : type === 'ok' ? ' is-ok' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = 'toast'; }, 3200);
  };

  /* ---------------- API ---------------- */
  App.api = async function (method, url, body) {
    const headers = { Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (App.csrf && method !== 'GET' && method !== 'HEAD') headers['X-CSRF-Token'] = App.csrf;
    let res;
    try {
      res = await fetch(url, {
        method,
        headers,
        credentials: 'same-origin',
        cache: 'no-store',
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (err) {
      throw new ApiError(0, '네트워크 오류가 발생했습니다. 연결을 확인해 주세요.');
    }
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok || !data || data.ok === false) {
      const message = (data && data.error) || ('요청에 실패했습니다. (HTTP ' + res.status + ')');
      if (res.status === 401 && App.user && !url.startsWith('/api/auth/login')) {
        App.showLogin();
        App.toast('로그인이 만료되었습니다. 다시 로그인해 주세요.', 'error');
      }
      throw new ApiError(res.status, message);
    }
    return data;
  };

  /* ---------------- Modals ---------------- */
  App.openModal = function (id) {
    const el = typeof id === 'string' ? document.getElementById(id) : id;
    if (el) el.hidden = false;
  };
  App.closeModal = function (id) {
    const el = typeof id === 'string' ? document.getElementById(id) : id;
    if (el) el.hidden = true;
  };

  document.addEventListener('click', function (e) {
    const closer = e.target.closest('[data-close]');
    if (closer) {
      const id = closer.getAttribute('data-close');
      if (id) App.closeModal(id);
    }
    if (e.target.classList && e.target.classList.contains('modal-backdrop')) {
      const modal = e.target.closest('.modal');
      if (modal && !modal.dataset.static) modal.hidden = true;
    }
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      document.querySelectorAll('.modal:not([hidden])').forEach((m) => { if (!m.dataset.static) m.hidden = true; });
    }
  });

  App.confirm = function (opts) {
    const o = opts || {};
    return new Promise(function (resolve) {
      const wrap = document.createElement('div');
      wrap.className = 'modal';
      wrap.innerHTML =
        '<div class="modal-backdrop"></div>' +
        '<div class="modal-panel" role="dialog" aria-modal="true">' +
        '<div class="modal-head"><h3></h3><button class="icon-btn" type="button" aria-label="닫기">✕</button></div>' +
        '<p class="modal-desc"></p>' +
        '<div class="modal-actions"><button class="btn btn-ghost" type="button" data-r="0">취소</button>' +
        '<button class="btn ' + (o.danger ? 'btn-danger' : 'btn-gold') + '" type="button" data-r="1"></button></div></div>';
      wrap.querySelector('h3').textContent = o.title || '확인';
      wrap.querySelector('.modal-desc').textContent = o.message || '';
      wrap.querySelector('[data-r="1"]').textContent = o.okLabel || '확인';
      document.body.appendChild(wrap);
      function done(v) { wrap.remove(); resolve(v); }
      wrap.addEventListener('click', function (e) {
        if (e.target === wrap || e.target.classList.contains('modal-backdrop') || e.target.closest('[aria-label="닫기"]')) { done(false); return; }
        const b = e.target.closest('[data-r]');
        if (b) done(b.dataset.r === '1');
      });
    });
  };

  App.copyText = async function (text, okMessage) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        ta.remove();
      }
      App.toast(okMessage || '복사했습니다.', 'ok');
      return true;
    } catch (err) {
      App.toast('복사에 실패했습니다. 직접 선택해 복사해 주세요.', 'error');
      return false;
    }
  };

  /* ---------------- Tabs ---------------- */
  function activateTab(tab) {
    document.querySelectorAll('[data-tab]').forEach(function (b) {
      b.classList.toggle('is-active', b.dataset.tab === tab);
    });
    document.querySelectorAll('.tab-view').forEach(function (v) {
      v.classList.toggle('is-active', v.dataset.view === tab);
    });
    document.dispatchEvent(new CustomEvent('tabchange', { detail: { tab: tab } }));
  }
  App.activateTab = activateTab;

  /* ---------------- Login / session ---------------- */
  function showLogin() {
    App.user = null;
    App.csrf = null;
    const appView = document.getElementById('appView');
    const loginView = document.getElementById('loginView');
    if (appView) appView.hidden = true;
    if (loginView) loginView.hidden = false;
    if (window.RoleHooks && typeof window.RoleHooks.onLeave === 'function') {
      try { window.RoleHooks.onLeave(); } catch (e) { /* noop */ }
    }
  }
  App.showLogin = showLogin;

  function enterApp(user) {
    App.user = user;
    const appView = document.getElementById('appView');
    const loginView = document.getElementById('loginView');
    if (loginView) loginView.hidden = true;
    if (appView) appView.hidden = false;
    const nameEl = document.getElementById('userName');
    if (nameEl) nameEl.textContent = user.name + ' (' + user.username + ')';
    const banner = document.getElementById('mustChangeBanner');
    if (banner) banner.hidden = !user.must_change_password;
    if (window.RoleHooks && typeof window.RoleHooks.onEnter === 'function') {
      try { window.RoleHooks.onEnter(user); } catch (e) { console.error(e); }
    }
  }
  App.enterApp = enterApp;

  async function handleLogin(e) {
    e.preventDefault();
    const errBox = document.getElementById('loginError');
    const btn = document.getElementById('loginSubmit');
    const username = (document.getElementById('loginUsername').value || '').trim();
    const password = document.getElementById('loginPassword').value || '';
    errBox.hidden = true;
    if (!username || !password) {
      errBox.textContent = '아이디와 비밀번호를 입력해 주세요.';
      errBox.hidden = false;
      return;
    }
    btn.disabled = true;
    const original = btn.textContent;
    btn.textContent = '로그인 중…';
    try {
      const data = await App.api('POST', '/api/auth/login', { role: ROLE, username: username, password: password });
      App.csrf = data.csrf;
      document.getElementById('loginPassword').value = '';
      enterApp(data.user);
      App.toast(data.user.name + '님, 환영합니다.', 'ok');
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    } finally {
      btn.disabled = false;
      btn.textContent = original;
    }
  }

  function initPwdModal() {
    const modal = document.getElementById('pwdModal');
    if (!modal) return;
    const openers = ['openPwdBtn', 'bannerPwdBtn'];
    openers.forEach(function (id) {
      const el = document.getElementById(id);
      if (el) el.addEventListener('click', function () {
        document.getElementById('pwdError').hidden = true;
        document.getElementById('pwdForm').reset();
        App.openModal('pwdModal');
      });
    });
    const form = document.getElementById('pwdForm');
    form.addEventListener('submit', async function (e) {
      e.preventDefault();
      const errBox = document.getElementById('pwdError');
      const cur = document.getElementById('pwdCurrent').value;
      const nw = document.getElementById('pwdNew').value;
      const cf = document.getElementById('pwdConfirm').value;
      errBox.hidden = true;
      if (nw !== cf) {
        errBox.textContent = '새 비밀번호가 일치하지 않습니다.';
        errBox.hidden = false;
        return;
      }
      try {
        const data = await App.api('POST', '/api/auth/change-password', { current_password: cur, new_password: nw });
        App.user = data.user;
        const banner = document.getElementById('mustChangeBanner');
        if (banner) banner.hidden = true;
        App.closeModal('pwdModal');
        App.toast('비밀번호가 변경되었습니다.', 'ok');
        if (window.RoleHooks && typeof window.RoleHooks.onUserUpdate === 'function') window.RoleHooks.onUserUpdate(data.user);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      }
    });
  }

  /* ---------------- Channel integration cards (store + admin 공용) ---------------- */
  function integCardHtml(m, storeId) {
    const url = location.origin + '/api/integrations/' + m.channel + '/webhook?store=' + storeId;
    const statusPill = m.enabled
      ? '<span class="pill pill-mint">연동 활성</span>'
      : (m.has_secret ? '<span class="pill">비활성</span>' : '<span class="pill">미설정</span>');
    return '' +
      '<div class="integ-card" data-channel="' + App.esc(m.channel) + '">' +
        '<div class="integ-head">' +
          '<div class="integ-title"><span class="integ-dot ch-' + App.esc(m.channel) + '"></span><h3>' + App.esc(m.channel_label) + '</h3></div>' +
          statusPill +
        '</div>' +
        '<label class="field"><span>외부 매장 ID <small class="hint">' + App.esc(m.channel_label) + '에서 발급된 매장 식별자</small></span>' +
          '<input type="text" class="integ-merchant" maxlength="64" value="' + App.esc(m.merchant_ext_id) + '" placeholder="예: ' + App.esc(m.channel.toUpperCase()) + '-STORE-001"></label>' +
        '<label class="switch"><input type="checkbox" class="integ-enabled"' + (m.enabled ? ' checked' : '') + '><span class="track"></span>연동 활성화 (시크릿 발급 후 가능)</label>' +
        '<div><div class="integ-meta" style="margin-bottom:5px"><span>웹훅 URL</span></div>' +
          '<div class="webhook-url"><code>' + App.esc(url) + '</code><button class="btn btn-ghost btn-mini" type="button" data-iact="copy">복사</button></div></div>' +
        '<div class="integ-meta">' +
          '<span>시크릿: ' + (m.has_secret ? '발급됨 (끝 4자리 ' + App.esc(m.secret_last4) + ')' : '미발급') + '</span>' +
          '<span>인증: X-API-Key 또는 X-Signature (HMAC-SHA256)</span>' +
        '</div>' +
        '<div class="integ-actions">' +
          '<button class="btn btn-ghost btn-sm" type="button" data-iact="save">저장</button>' +
          '<button class="btn btn-ghost btn-sm" type="button" data-iact="rotate">' + (m.has_secret ? '시크릿 재발급' : '시크릿 발급') + '</button>' +
          '<button class="btn btn-sky btn-sm" type="button" data-iact="test">테스트 주문 수신</button>' +
        '</div>' +
        '<div class="integ-result" data-result hidden></div>' +
      '</div>';
  }

  function findInteg(container, channel) {
    return (container._integrations || []).find(function (x) { return x.channel === channel; });
  }

  function setCardResult(card, ok, text) {
    const box = card.querySelector('[data-result]');
    if (!box) return;
    box.hidden = false;
    box.className = 'integ-result ' + (ok ? 'ok' : 'err');
    box.textContent = text;
  }

  function renderIntegrations(container) {
    const snap = {};
    container.querySelectorAll('.integ-card').forEach(function (card) {
      snap[card.dataset.channel] = {
        merchant: (card.querySelector('.integ-merchant') || {}).value,
        enabled: (card.querySelector('.integ-enabled') || {}).checked,
      };
    });
    const items = container._integrations || [];
    container.innerHTML = items.map(function (m) { return integCardHtml(m, container._storeId); }).join('');
    container.querySelectorAll('.integ-card').forEach(function (card) {
      const s = snap[card.dataset.channel];
      if (!s) return;
      const mi = card.querySelector('.integ-merchant');
      if (mi && s.merchant !== undefined && s.merchant !== null) mi.value = s.merchant;
    });
  }

  App.mountIntegrations = function (container, integrations, storeId, basePath) {
    container._integrations = integrations;
    container._storeId = storeId;
    container._basePath = basePath;
    renderIntegrations(container);
    if (container._integBound) return;
    container._integBound = true;

    container.addEventListener('change', async function (e) {
      const toggle = e.target.closest('.integ-enabled');
      if (!toggle) return;
      const card = toggle.closest('.integ-card');
      const ch = card.dataset.channel;
      const merchant = card.querySelector('.integ-merchant').value.trim();
      const btn = toggle;
      btn.disabled = true;
      try {
        const data = await App.api('PUT', container._basePath + '/integrations/' + ch, { enabled: toggle.checked, merchant_ext_id: merchant });
        const list = container._integrations.map(function (x) { return x.channel === ch ? data.integration : x; });
        container._integrations = list;
        const cardNow = container.querySelector('.integ-card[data-channel="' + ch + '"]');
        const resultText = cardNow && cardNow.querySelector('[data-result]') && !cardNow.querySelector('[data-result]').hidden
          ? cardNow.querySelector('[data-result]').textContent : '';
        const resultClass = cardNow && cardNow.querySelector('[data-result]') ? cardNow.querySelector('[data-result]').className : '';
        renderIntegrations(container);
        const newCard = container.querySelector('.integ-card[data-channel="' + ch + '"]');
        if (newCard && resultText) {
          const box = newCard.querySelector('[data-result]');
          box.hidden = false; box.className = resultClass; box.textContent = resultText;
        }
        App.toast((data.integration.channel_label || ch) + ' 연동이 ' + (data.integration.enabled ? '활성화되었습니다.' : '비활성화되었습니다.'), 'ok');
      } catch (err) {
        toggle.checked = !toggle.checked;
        setCardResult(card, false, err.message);
      } finally {
        btn.disabled = false;
      }
    });

    container.addEventListener('click', async function (e) {
      const btn = e.target.closest('[data-iact]');
      if (!btn) return;
      const card = btn.closest('.integ-card');
      const ch = card.dataset.channel;
      const act = btn.dataset.iact;
      const current = findInteg(container, ch) || { channel: ch, channel_label: ch };

      if (act === 'copy') {
        const url = card.querySelector('.webhook-url code').textContent;
        App.copyText(url, '웹훅 URL을 복사했습니다.');
        return;
      }

      if (act === 'save') {
        const merchant = card.querySelector('.integ-merchant').value.trim();
        const enabled = card.querySelector('.integ-enabled').checked;
        btn.disabled = true;
        try {
          const data = await App.api('PUT', container._basePath + '/integrations/' + ch, { merchant_ext_id: merchant, enabled: enabled });
          container._integrations = container._integrations.map(function (x) { return x.channel === ch ? data.integration : x; });
          renderIntegrations(container);
          const nc = container.querySelector('.integ-card[data-channel="' + ch + '"]');
          setCardResult(nc, true, '저장되었습니다.');
          App.toast('연동 설정을 저장했습니다.', 'ok');
        } catch (err) {
          setCardResult(card, false, err.message);
        } finally {
          btn.disabled = false;
        }
        return;
      }

      if (act === 'rotate') {
        const ok = await App.confirm({
          title: current.has_secret ? '시크릿 키 재발급' : '시크릿 키 발급',
          message: current.has_secret
            ? '기존 키는 즉시 무효화됩니다. 이 키를 사용하는 외부 연동도 새 키로 바꿔야 합니다. 계속할까요?'
            : '웹훅 인증에 사용할 시크릿 키를 발급합니다. 발급된 키는 한 번만 표시됩니다.',
          okLabel: current.has_secret ? '재발급' : '발급',
        });
        if (!ok) return;
        btn.disabled = true;
        try {
          const data = await App.api('POST', container._basePath + '/integrations/' + ch + '/rotate-secret', {});
          container._integrations = data.integrations;
          renderIntegrations(container);
          const secBox = document.getElementById('secretValue');
          if (secBox) secBox.textContent = data.secret;
          App.openModal('secretModal');
          const nc = container.querySelector('.integ-card[data-channel="' + ch + '"]');
          setCardResult(nc, true, '새 시크릿 키가 발급되었습니다. 이전 키는 더 이상 사용할 수 없습니다.');
        } catch (err) {
          setCardResult(card, false, err.message);
        } finally { btn.disabled = false; }
        return;
      }

      if (act === 'test') {
        const original = btn.textContent;
        btn.disabled = true;
        btn.textContent = '전송 중…';
        setCardResult(card, true, '테스트 주문을 웹훅으로 전송하고 있습니다…');
        try {
          const data = await App.api('POST', container._basePath + '/integrations/' + ch + '/test', {});
          const r = data.result || {};
          const dup = r.duplicate ? '중복 주문으로 감지됨' : '신규 주문 등록';
          const via = data.via === 'http' ? '실제 웹훅 HTTP 호출' : '내부 처리';
          setCardResult(card, true, '테스트 주문 수신 성공 · 주문 #' + (r.order_id || '-') + ' (' + dup + ', ' + via + '). 대시보드와 라이더 대기 콜에 [테스트] 표시로 나타납니다. 예치금은 차감되지 않았습니다.');
          App.toast('테스트 주문이 정상 접수되었습니다.', 'ok');
          document.dispatchEvent(new CustomEvent('ordercreated', { detail: { channel: ch } }));
        } catch (err) {
          const r = err && err.data ? err.data : null;
          setCardResult(card, false, err.message + (r && r.result && r.result.error ? ' (' + r.result.error + ')' : ''));
        } finally {
          btn.disabled = false;
          btn.textContent = original;
        }
      }
    });
  };

  /* ---------------- Bootstrap ---------------- */
  document.addEventListener('DOMContentLoaded', function () {
    const loginForm = document.getElementById('loginForm');
    if (loginForm) loginForm.addEventListener('submit', handleLogin);

    const logoutBtn = document.getElementById('logoutBtn');
    if (logoutBtn) logoutBtn.addEventListener('click', async function () {
      try { await App.api('POST', '/api/auth/logout', {}); } catch (e) { /* ignore */ }
      showLogin();
      App.toast('로그아웃되었습니다.');
    });

    document.querySelectorAll('[data-tab]').forEach(function (b) {
      b.addEventListener('click', function () { activateTab(b.dataset.tab); });
    });

    const secretCopyBtn = document.getElementById('secretCopyBtn');
    if (secretCopyBtn) secretCopyBtn.addEventListener('click', function () {
      const val = document.getElementById('secretValue');
      if (val) App.copyText(val.textContent, '시크릿 키를 복사했습니다.');
    });

    initPwdModal();

    if ('serviceWorker' in navigator && ['store', 'admin', 'rider'].indexOf(ROLE) !== -1) {
      navigator.serviceWorker.register('/' + ROLE + '/sw.js', { scope: '/' + ROLE }).catch(function () { /* ignore */ });
    }

    if (!document.getElementById('appView')) return; // portal / privacy pages
    App.api('GET', '/api/auth/me')
      .then(function (data) {
        if (!data.user || data.user.role !== ROLE) { showLogin(); return; }
        App.csrf = data.csrf;
        enterApp(data.user);
      })
      .catch(function () { showLogin(); });
  });
})();
