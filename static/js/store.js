/* 별별딜리버리 상점 앱 */
(function () {
  'use strict';
  const App = window.App;
  const S = {
    pricing: null,
    balance: 0,
    orders: [],
    statusFilter: '',
    channelFilter: '',
    txLoaded: false,
    integLoaded: false,
    pollBusy: false,
    activeTab: 'new',
    today: null,
  };

  const el = (id) => document.getElementById(id);

  function money(n) { return App.won(n); }

  /* ---------- 요금 자동 계산 미리보기 ---------- */
  function currentFeeMode() {
    const checked = document.querySelector('input[name="fee_mode"]:checked');
    return checked ? checked.value : 'auto';
  }

  function computeAutoFee(distanceKm) {
    if (!S.pricing) return null;
    const base = Number(S.pricing.base_fee || 0);
    const baseKm = Number(S.pricing.base_distance_km || 0);
    const per = Number(S.pricing.extra_per_100m || 0);
    if (!isFinite(distanceKm) || distanceKm <= 0) return { total: null, extraFee: 0, extraUnits: 0, base: base, baseKm: baseKm };
    const extraKm = Math.max(0, distanceKm - baseKm);
    const units = Math.max(0, Math.ceil(extraKm * 10 - 1e-9));
    return { total: base + units * per, extraFee: units * per, extraUnits: units, base: base, baseKm: baseKm };
  }

  function updateFeePreview() {
    if (!S.pricing) return;
    const mode = currentFeeMode();
    const autoBox = el('autoFeeBox');
    const manualWrap = el('manualFeeWrap');
    autoBox.hidden = mode !== 'auto';
    manualWrap.hidden = mode !== 'manual';

    const distRaw = el('distanceKm').value;
    const dist = parseFloat(distRaw);
    const calc = computeAutoFee(dist);
    if (calc.total !== null) {
      el('feeBase').textContent = money(calc.base);
      el('feeExtraDesc').textContent = calc.extraUnits > 0
        ? (calc.baseKm + 'km 초과 ' + (calc.extraUnits * 100).toLocaleString('ko-KR') + 'm')
        : (calc.baseKm + 'km 이내');
      el('feeExtra').textContent = (calc.extraFee > 0 ? '+' : '') + money(calc.extraFee);
      el('feeAutoTotal').textContent = money(calc.total);
    } else {
      el('feeBase').textContent = money(calc.base);
      el('feeExtraDesc').textContent = '거리 입력 시 계산';
      el('feeExtra').textContent = '-';
      el('feeAutoTotal').textContent = '-';
    }

    let fee = null;
    if (mode === 'auto') fee = calc.total;
    else {
      const m = parseInt(el('deliveryFee').value, 10);
      fee = isFinite(m) && m > 0 ? m : null;
    }
    el('submitFee').textContent = fee !== null ? money(fee) : '-';
    el('submitBalance').textContent = money(S.balance);
    const after = fee !== null ? S.balance - fee : null;
    el('submitBalance').title = after !== null ? ('접수 후 예상 잔액 ' + money(after)) : '';
  }

  function updateChannelInputs() {
    const ch = el('orderChannel').value;
    const wrap = el('externalOrderWrap');
    wrap.hidden = ch === 'direct';
    if (ch === 'direct') el('externalOrderId').value = '';
  }

  /* ---------- 데이터 로드 ---------- */
  async function loadSummary() {
    const data = await App.api('GET', '/api/store/summary');
    S.pricing = data.pricing;
    S.balance = data.balance;
    S.today = data.today;
    App.user.balance = data.balance;
    el('balancePill').textContent = '예치금 ' + money(data.balance);
    el('statReceived').textContent = data.counts.received || 0;
    el('statAssigned').textContent = data.counts.assigned || 0;
    el('statPicked').textContent = data.counts.picked_up || 0;
    el('statDeliveredToday').textContent = data.today.delivered || 0;
    const active = (data.counts.received || 0) + (data.counts.assigned || 0) + (data.counts.picked_up || 0);
    const badge = el('tabBadgeOrders');
    badge.hidden = active === 0;
    badge.textContent = active;
    el('walletBalance').textContent = money(data.balance);
    el('walletTodaySpent').textContent = money(data.today.spent);
    el('walletTodayCount').textContent = '오늘 접수 ' + data.today.created + '건 · 완료 ' + data.today.delivered + '건';
    updateFeePreview();
  }

  function routeHtml(o) {
    const note = o.request_note ? '<div class="route-note">' + App.esc(o.request_note) + '</div>' : '';
    return '<div class="route">' +
      '<div class="route-line"><span class="route-tag route-pick">픽업</span><span>' + App.esc(o.pickup_address) + (o.pickup_detail ? ' ' + App.esc(o.pickup_detail) : '') + '</span></div>' +
      '<div class="route-line"><span class="route-tag route-drop">도착</span><span>' + App.esc(o.dropoff_address) + (o.dropoff_detail ? ' ' + App.esc(o.dropoff_detail) : '') + '</span></div>' +
      note + '</div>';
  }

  function renderOrders() {
    const wrap = el('storeOrders');
    wrap.querySelectorAll('.lt-row').forEach((n) => n.remove());
    const empty = el('storeOrdersEmpty');
    empty.hidden = S.orders.length > 0;
    const rows = S.orders.map(function (o) {
      let action = '<span class="row-sub">-</span>';
      if (o.status === 'received' || o.status === 'assigned') {
        action = '<button class="btn btn-ghost btn-mini" type="button" data-cancel="' + o.id + '">취소</button>';
      } else if (o.status === 'picked_up') {
        action = '<span class="row-sub">관리자 문의</span>';
      }
      return '<div class="lt-row" data-id="' + o.id + '">' +
        '<div class="cell" data-label="접수">' + App.fmtTime(o.created_at) + '<div class="row-sub">#' + o.id + '</div></div>' +
        '<div class="cell" data-label="상태">' + App.statusBadge(o.status, o.status_label) + '</div>' +
        '<div class="cell" data-label="경로">' + routeHtml(o) + '</div>' +
        '<div class="cell" data-label="고객">' + App.esc(o.customer_phone) + '</div>' +
        '<div class="cell" data-label="결제">' + App.esc(o.payment_label) + (o.product_price ? '<div class="row-sub">상품 ' + money(o.product_price) + '</div>' : '') + '</div>' +
        '<div class="cell" data-label="배달료"><span class="money money-gold">' + money(o.delivery_fee) + '</span>' + (o.distance_km ? '<div class="row-sub">' + o.distance_km + 'km</div>' : '') + '</div>' +
        '<div class="cell" data-label="라이더">' + (o.rider_name ? App.esc(o.rider_name) : '<span class="row-sub">배차 대기</span>') + '</div>' +
        '<div class="cell no-label">' + action + '</div>' +
        '</div>';
    }).join('');
    wrap.insertAdjacentHTML('beforeend', rows);
  }

  async function loadOrders() {
    const params = new URLSearchParams();
    if (S.statusFilter) params.set('status', S.statusFilter);
    if (S.channelFilter) params.set('channel', S.channelFilter);
    const qs = params.toString();
    const data = await App.api('GET', '/api/store/orders' + (qs ? '?' + qs : ''));
    const sig = JSON.stringify(data.orders);
    if (sig === S.ordersSig) return;
    S.ordersSig = sig;
    S.orders = data.orders;
    renderOrders();
  }

  async function loadTransactions() {
    const data = await App.api('GET', '/api/store/transactions?limit=100');
    S.balance = data.balance;
    const typeMap = { charge: '충전', order_fee: '배달료 차감', refund: '취소 환불', adjust: '조정' };
    const wrap = el('txTable');
    wrap.querySelectorAll('.lt-row').forEach((n) => n.remove());
    el('txEmpty').hidden = data.transactions.length > 0;
    const rows = data.transactions.map(function (t) {
      const amt = '<span class="money ' + (t.amount < 0 ? 'money-neg' : 'money-mint') + '">' + (t.amount > 0 ? '+' : '') + money(t.amount) + '</span>';
      return '<div class="lt-row">' +
        '<div class="cell" data-label="일시">' + App.esc(t.created_at) + '</div>' +
        '<div class="cell" data-label="구분">' + App.esc(typeMap[t.type] || t.type) + '</div>' +
        '<div class="cell" data-label="금액">' + amt + '</div>' +
        '<div class="cell" data-label="잔액">' + money(t.balance_after) + '</div>' +
        '<div class="cell" data-label="메모">' + App.esc(t.note) + '</div>' +
        '</div>';
    }).join('');
    wrap.insertAdjacentHTML('beforeend', rows);
  }

  async function loadIntegrations() {
    const data = await App.api('GET', '/api/store/integrations');
    App.mountIntegrations(el('storeIntegrations'), data.integrations, data.store_id, '/api/store');
    S.integLoaded = true;
  }

  /* ---------- 주문 접수 ---------- */
  async function submitOrder(e) {
    e.preventDefault();
    const errBox = el('orderError');
    const btn = el('orderSubmitBtn');
    errBox.hidden = true;

    const channel = el('orderChannel').value;
    const payload = {
      pickup_address: el('pickupAddress').value.trim(),
      pickup_detail: el('pickupDetail').value.trim(),
      dropoff_address: el('dropoffAddress').value.trim(),
      dropoff_detail: el('dropoffDetail').value.trim(),
      customer_phone: el('customerPhone').value.trim(),
      payment_method: (document.querySelector('input[name="payment_method"]:checked') || {}).value || 'prepaid',
      product_price: parseInt(el('productPrice').value || '0', 10) || 0,
      fee_mode: currentFeeMode(),
      request_note: el('requestNote').value.trim(),
      channel: channel,
      external_order_id: channel === 'direct' ? '' : el('externalOrderId').value.trim(),
    };
    const distRaw = el('distanceKm').value;
    if (distRaw !== '' && !isNaN(parseFloat(distRaw))) payload.distance_km = parseFloat(distRaw);
    if (payload.fee_mode === 'manual') payload.delivery_fee = parseInt(el('deliveryFee').value || '0', 10) || 0;

    if (!payload.pickup_address) return showFormError('픽업지 주소를 입력해 주세요.');
    if (!payload.dropoff_address) return showFormError('도착지 주소를 입력해 주세요.');
    if (!payload.customer_phone) return showFormError('고객 연락처를 입력해 주세요.');
    if (channel !== 'direct' && !payload.external_order_id) return showFormError('외부 채널 주문은 외부 주문번호를 입력해 주세요.');
    if (payload.fee_mode === 'auto' && !payload.distance_km) return showFormError('자동 배달료 계산을 위해 거리(km)를 입력해 주세요.');
    if (payload.fee_mode === 'manual' && (!payload.delivery_fee || payload.delivery_fee < 1000)) return showFormError('배달료는 1,000원 이상 입력해 주세요.');

    btn.disabled = true;
    const original = btn.textContent;
    btn.textContent = '접수 중…';
    try {
      const data = await App.api('POST', '/api/store/orders', payload);
      App.toast('콜 #' + data.order.id + ' 이(가) 접수되었습니다.', 'ok');
      el('orderForm').reset();
      el('orderChannel').value = 'direct';
      updateChannelInputs();
      await loadSummary();
      S.statusFilter = '';
      S.channelFilter = '';
      el('storeChannelFilter').value = '';
      document.querySelectorAll('#storeStatusFilter .chip').forEach((c) => c.classList.toggle('is-active', c.dataset.status === ''));
      await loadOrders();
      App.activateTab('orders');
    } catch (err) {
      showFormError(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = original;
    }
  }

  function showFormError(msg) {
    const box = el('orderError');
    box.textContent = msg;
    box.hidden = false;
    box.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  /* ---------- 이벤트 연결 ---------- */
  function bind() {
    el('orderForm').addEventListener('submit', submitOrder);
    ['distanceKm', 'deliveryFee'].forEach((id) => el(id).addEventListener('input', updateFeePreview));
    document.querySelectorAll('input[name="fee_mode"]').forEach((r) => r.addEventListener('change', updateFeePreview));
    el('orderChannel').addEventListener('change', updateChannelInputs);

    el('storeStatusFilter').addEventListener('click', function (e) {
      const chip = e.target.closest('.chip');
      if (!chip) return;
      S.statusFilter = chip.dataset.status;
      document.querySelectorAll('#storeStatusFilter .chip').forEach((c) => c.classList.toggle('is-active', c === chip));
      loadOrders().catch((err) => App.toast(err.message, 'error'));
    });
    el('storeChannelFilter').addEventListener('change', function () {
      S.channelFilter = el('storeChannelFilter').value;
      loadOrders().catch((err) => App.toast(err.message, 'error'));
    });
    el('storeRefreshBtn').addEventListener('click', function () { refreshCurrent(true); });
    el('walletRefreshBtn').addEventListener('click', function () { loadTransactions().catch((err) => App.toast(err.message, 'error')); loadSummary().catch(() => {}); });
    el('storeIntegRefreshBtn').addEventListener('click', function () { loadIntegrations().catch((err) => App.toast(err.message, 'error')); });

    el('storeOrders').addEventListener('click', async function (e) {
      const btn = e.target.closest('[data-cancel]');
      if (!btn) return;
      const id = btn.dataset.cancel;
      const ok = await App.confirm({ title: '콜 취소', message: '콜 #' + id + ' 을(를) 취소할까요? 차감된 배달료는 예치금으로 환불됩니다.', okLabel: '취소 확정', danger: true });
      if (!ok) return;
      btn.disabled = true;
      try {
        await App.api('POST', '/api/store/orders/' + id + '/cancel', {});
        App.toast('콜 #' + id + ' 이(가) 취소되었습니다.', 'ok');
        await loadSummary();
        await loadOrders();
      } catch (err) {
        App.toast(err.message, 'error');
        btn.disabled = false;
      }
    });

    document.addEventListener('tabchange', function (e) {
      S.activeTab = e.detail.tab;
      refreshCurrent(false);
    });
    document.addEventListener('ordercreated', function () { refreshCurrent(false); });
  }

  async function refreshCurrent(showToast) {
    try {
      await loadSummary();
      if (S.activeTab === 'orders') await loadOrders();
      if (S.activeTab === 'wallet') await loadTransactions();
      if (S.activeTab === 'channels' && !S.integLoaded) await loadIntegrations();
      if (showToast) App.toast('최신 상태로 새로고침했습니다.', 'ok');
    } catch (err) {
      if (showToast) App.toast(err.message, 'error');
    }
  }

  function startPolling() {
    stopPolling();
    App.pollTimer = setInterval(function () {
      if (document.visibilityState !== 'visible' || S.pollBusy) return;
      S.pollBusy = true;
      loadSummary().then(function () {
        if (S.activeTab === 'orders') return loadOrders();
        if (S.activeTab === 'wallet') return loadTransactions();
        return null;
      }).catch(function () { /* silent */ }).finally(function () { S.pollBusy = false; });
    }, 6000);
  }

  function stopPolling() {
    if (App.pollTimer) { clearInterval(App.pollTimer); App.pollTimer = null; }
  }

  window.RoleHooks = {
    onEnter: async function (user) {
      S.balance = user.balance || 0;
      try {
        await loadSummary();
        await loadOrders();
        updateChannelInputs();
        startPolling();
      } catch (err) {
        App.toast(err.message, 'error');
      }
    },
    onLeave: function () { stopPolling(); },
    onUserUpdate: function (user) { S.balance = user.balance; el('balancePill').textContent = '예치금 ' + money(user.balance); },
  };

  S.activeTab = 'new';
  document.addEventListener('DOMContentLoaded', bind);
})();
