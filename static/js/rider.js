/* 별별딜리버리 라이더 앱 */
(function () {
  'use strict';
  const App = window.App;
  const S = {
    me: null,
    settings: { hourly_insurance_fee_per_call: 1000, hourly_auto_approve: true },
    available: [],
    orders: [],
    historyFilter: '',
    activeTab: 'jobs',
    pollBusy: false,
    actionBusy: false,
  };
  const el = (id) => document.getElementById(id);
  const money = (n) => App.won(n);
  function setHtml(box, html) {
    if (!box) return;
    if (box._lastHtml === html) return;
    box._lastHtml = html;
    box.innerHTML = html;
  }

  const INSURERS = {
    companies: ['배달서비스공제조합', 'DB손해보험', '현대해상', 'KB손해보험', '삼성화재', '한화손해보험'],
    customOption: '__custom__',
    customLabel: '기타 직접입력',
  };
  const INSURER_FIELDS = [
    { sel: 'regInsuranceCompanySelect', wrap: 'regInsurerCustomWrap', custom: 'regInsuranceCompany' },
    { sel: 'regHourlyInsurer', wrap: 'regHourlyCustomWrap', custom: 'regHourlyCustom' },
    { sel: 'pendingInsurer', wrap: 'pendingInsurerCustomWrap', custom: 'pendingInsurerCustom' },
    { sel: 'insInsurer', wrap: 'insInsurerCustomWrap', custom: 'insInsurerCustom' },
  ];

  function populateInsurerSelect(sel) {
    if (!sel) return;
    sel.innerHTML = INSURERS.companies.map(function (c) {
      return '<option value="' + App.esc(c) + '">' + App.esc(c) + '</option>';
    }).join('') + '<option value="' + INSURERS.customOption + '">' + App.esc(INSURERS.customLabel) + '</option>';
  }

  function syncInsurerCustom(field) {
    const sel = el(field.sel);
    const wrap = el(field.wrap);
    if (!sel || !wrap) return;
    const isCustom = sel.value === INSURERS.customOption;
    wrap.hidden = !isCustom;
    if (!isCustom) {
      const inp = el(field.custom);
      if (inp) inp.value = '';
    }
  }

  function setupInsurers() {
    INSURER_FIELDS.forEach(function (f) {
      const sel = el(f.sel);
      if (!sel) return;
      populateInsurerSelect(sel);
      syncInsurerCustom(f);
      sel.addEventListener('change', function () { syncInsurerCustom(f); });
    });
  }

  function chosenInsurer(selId, customId) {
    const sel = el(selId);
    if (!sel) return INSURERS.companies[0];
    if (sel.value === INSURERS.customOption) {
      const custom = (el(customId) ? el(customId).value : '').trim();
      if (!custom) return '';
      return custom;
    }
    return sel.value;
  }

  function loadInsurerOptions() {
    fetch('/api/insurance-companies', { credentials: 'same-origin', cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data && data.ok && Array.isArray(data.companies) && data.companies.length) {
          INSURERS.companies = data.companies;
          INSURERS.customLabel = data.custom_option || INSURERS.customLabel;
          INSURER_FIELDS.forEach(function (f) {
            const sel = el(f.sel);
            if (!sel) return;
            const prev = sel.value;
            populateInsurerSelect(sel);
            if (prev && Array.from(sel.options).some(function (o) { return o.value === prev; })) sel.value = prev;
            syncInsurerCustom(f);
          });
        }
      })
      .catch(function () { /* keep defaults */ });
  }

  const STATUS_INFO = {
    offline: { label: '미출근', desc: '출근하기를 누르면 배차 대기 상태가 됩니다.' },
    available: { label: '배차 대기 중', desc: '새 콜이 들어오면 바로 수락할 수 있습니다.' },
    rest: { label: '휴식 중', desc: '출근하기를 누르면 다시 배차를 받습니다.' },
    busy: { label: '운행 중', desc: '진행 중인 콜을 완료하면 자동으로 배차 대기로 전환됩니다.' },
  };

  function setMe(user) {
    S.me = Object.assign({}, S.me || {}, user || {});
    if (!S.me.today) S.me.today = { delivered: 0, gross: 0, commission: 0, insurance_deduction: 0, payout: 0 };
  }
  function negMoney(n) { return n ? '-' + money(n) : '0원'; }
  function isApproved() { return !!(S.me && S.me.approval_status === 'approved'); }
  function isHourlyActive() { return !!(S.me && S.me.insurance_type === 'hourly' && S.me.hourly_insurance_active); }
  function hourlyFee() { return S.settings ? S.settings.hourly_insurance_fee_per_call : 1000; }

  /* ---------------- 승인 상태 화면 ---------------- */
  function renderApprovalState() {
    if (!S.me) return;
    const approved = isApproved();
    el('riderApprovedArea').hidden = !approved;
    el('riderPendingView').hidden = approved;
    if (approved) return;
    const rejected = S.me.approval_status === 'rejected';
    const pill = el('pendingPill');
    const title = el('pendingTitle');
    const desc = el('pendingDesc');
    const reason = el('pendingReason');
    if (rejected) {
      pill.className = 'pill pill-danger';
      pill.textContent = '등록 반려';
      title.textContent = '등록 신청이 반려되었습니다';
      desc.textContent = '아래 사유를 확인하고, 개인 유상운송보험 가입증명서를 다시 제출하거나 시간제 유상운송보험으로 가입해 바로 운행할 수 있습니다.';
      reason.hidden = false;
      reason.textContent = '반려 사유: ' + (S.me.rejection_reason || '사유 미기재');
    } else {
      pill.className = 'pill pill-gold';
      pill.textContent = '승인 대기';
      title.textContent = '관리자 승인을 기다리고 있습니다';
      desc.textContent = '제출하신 유상운송보험 가입증명서를 관리자가 확인한 뒤 승인해 드립니다. 승인되면 이 화면이 자동으로 바뀝니다.';
      reason.hidden = true;
    }
    const info = [];
    info.push('<div><span>아이디</span> <strong>' + App.esc(S.me.username) + '</strong> · ' + App.esc(S.me.name) + '</div>');
    info.push('<div><span>소속 지사</span> <strong>' + App.esc(S.me.branch_name || '-') + '</strong></div>');
    if (S.me.insurance_company) {
      info.push('<div><span>보험</span> <strong>개인 유상운송보험</strong> · ' + App.esc(S.me.insurance_company) + ' · ' + App.esc(S.me.insurance_policy_no) + ' (만료 ' + App.esc(S.me.insurance_expiry) + ')</div>');
      info.push('<div><span>가입증명서</span> ' + (S.me.has_insurance_doc ? '제출 완료' : '미첨부') + '</div>');
    } else if (S.me.insurance_type === 'hourly') {
      info.push('<div><span>보험</span> <strong>시간제 유상운송보험</strong> · ' + App.esc(S.me.insurance_company || '배달서비스공제조합') + ' · 차량 ' + App.esc(S.me.vehicle_plate || '-') + ' (승인 대기)</div>');
    }
    el('pendingInfo').innerHTML = info.join('');
    el('pendingHourlyBox').hidden = S.me.insurance_type === 'hourly' && S.me.approval_status === 'pending';
  }

  /* ---------------- 상태 카드 ---------------- */
  function renderStatus() {
    if (!S.me) return;
    const st = S.me.status;
    const info = STATUS_INFO[st] || STATUS_INFO.offline;
    el('riderStatusText').textContent = info.label;
    el('riderStatusDesc').textContent = info.desc;
    el('riderStatusOrb').className = 'status-orb is-' + st;
    const today = S.me.today || {};
    el('riderTodayDelivered').textContent = (today.delivered || 0) + '건';
    el('riderTodayPayout').textContent = money(today.payout || 0);
    el('riderFeeRate').textContent = S.me.fee_rate + '%';
    el('earningTodayDelivered').textContent = (today.delivered || 0) + '건';
    el('earningTodayPayout').textContent = money(today.payout || 0);
    el('earningTodayBreakdown').innerHTML =
      '<div>배달료 합계 <strong>' + money(today.gross || 0) + '</strong> · 수수료 <strong>' + money(today.commission || 0) +
      '</strong> · 시간제보험료 차감 <strong>' + money(today.insurance_deduction || 0) + '</strong></div>' +
      '<div>오늘 실수령액 <strong>' + money(today.payout || 0) + '</strong></div>';
    if (el('insPlate') && !el('insPlate').value) el('insPlate').value = S.me.vehicle_plate || '';

    const insBadge = el('riderInsuranceBadge');
    if (S.me.insurance_type === 'hourly') {
      const on = isHourlyActive();
      insBadge.innerHTML = '<span class="badge ' + (on ? 'ins-badge-on' : 'ins-badge-off') + '">시간제 유상운송보험 ' + (on ? 'ON' : 'OFF') + '</span>' +
        '<span>콜당 <strong>' + money(hourlyFee()) + '</strong>' + (on ? ' 차감' : ' (적용 시 차감)') + '</span>';
    } else {
      insBadge.innerHTML = '<span class="badge st-assigned">개인 유상운송보험</span><span>증명서 제출·승인됨 · 시간제보험료 차감 없음</span>';
    }

    const busy = st === 'busy';
    const go = el('btnGoAvailable');
    const rest = el('btnRest');
    const off = el('btnOffline');
    go.hidden = st === 'available';
    rest.hidden = st !== 'available';
    off.hidden = st === 'offline';
    [go, rest, off].forEach(function (b) { b.disabled = busy; });
    go.textContent = st === 'rest' ? '출근하기 (휴식 종료)' : '출근하기';
    renderInsurance();
  }

  function renderInsurance() {
    if (!S.me || !el('insStatusPill')) return;
    const hourly = S.me.insurance_type === 'hourly';
    const on = isHourlyActive();
    el('insFeePerCall').textContent = money(hourlyFee()) + ' / 콜';
    const pill = el('insStatusPill');
    const box = el('insInfoBox');
    if (hourly) {
      pill.className = 'pill ' + (on ? 'pill-mint' : '');
      pill.textContent = '시간제보험 ' + (on ? 'ON' : 'OFF');
      box.innerHTML =
        '<div>보험 유형: <strong>시간제 유상운송보험</strong></div>' +
        '<div>보험사: <strong>' + App.esc(S.me.insurance_company || '배달서비스공제조합') + '</strong></div>' +
        '<div>차량 번호판: <strong>' + App.esc(S.me.vehicle_plate || '-') + '</strong></div>' +
        '<div>적용 상태: <strong>' + (on ? '적용 중 (콜 완료 시 보험료 차감)' : '꺼짐 (보험료 차감 없음)') + '</strong></div>' +
        '<div>승인 상태: <strong>' + App.esc(S.me.approval_label || S.me.approval_status) + '</strong></div>';
      el('insToggleBtn').hidden = false;
      el('insToggleBtn').textContent = on ? '시간제보험 끄기' : '시간제보험 켜기';
    } else {
      pill.className = 'pill pill-sky';
      pill.textContent = '개인 유상운송보험';
      box.innerHTML =
        '<div>보험 유형: <strong>개인 유상운송보험</strong></div>' +
        '<div>보험사: <strong>' + App.esc(S.me.insurance_company || '-') + '</strong> · 증권번호 <strong>' + App.esc(S.me.insurance_policy_no || '-') + '</strong></div>' +
        '<div>만료일: <strong>' + App.esc(S.me.insurance_expiry || '-') + '</strong> · 가입증명서 ' + (S.me.has_insurance_doc ? '제출됨' : '미첨부') + '</div>' +
        '<div>승인 상태: <strong>' + App.esc(S.me.approval_label || S.me.approval_status) + '</strong></div>';
      el('insToggleBtn').hidden = true;
    }
    if (el('insPlate') && !el('insPlate').value) el('insPlate').value = S.me.vehicle_plate || '';
  }

  function routeLines(o) {
    return '<div class="oc-route">' +
      '<div class="route-line"><span class="route-tag route-pick">픽업</span><span>' + App.esc(o.pickup_address) + (o.pickup_detail ? ' ' + App.esc(o.pickup_detail) : '') + '</span></div>' +
      '<div class="route-line"><span class="route-tag route-drop">도착</span><span>' + App.esc(o.dropoff_address) + (o.dropoff_detail ? ' ' + App.esc(o.dropoff_detail) : '') + '</span></div>' +
      '</div>';
  }

  function availableCard(o) {
    const ded = o.insurance_deduction || 0;
    return '<div class="order-card" data-id="' + o.id + '">' +
      '<div class="oc-top"><span class="oc-store">' + App.esc(o.store_name) + '</span>' +
        '<div class="oc-badges">' + App.channelBadge(o.channel, o.channel_short, o.is_test) + '<span class="pill pill-gold">' + App.esc(o.payment_label) + '</span></div></div>' +
      routeLines(o) +
      '<div class="oc-meta">' +
        (o.distance_km ? '<span>거리 <strong>' + o.distance_km + 'km</strong></span>' : '') +
        '<span>접수 <strong>' + App.fmtTime(o.created_at) + '</strong></span>' +
        '<span>고객 <strong>' + App.esc(o.customer_phone) + '</strong></span>' +
      '</div>' +
      (o.request_note ? '<div class="oc-note">요청사항: ' + App.esc(o.request_note) + '</div>' : '') +
      '<div class="oc-breakdown">' +
        '<div><span>배달료</span><strong>' + money(o.delivery_fee) + '</strong></div>' +
        '<div><span>수수료 ' + (S.me ? S.me.fee_rate : 0) + '%</span><strong>' + negMoney(o.commission_fee || 0) + '</strong></div>' +
        '<div><span>시간제보험</span><strong>' + (ded ? '-' + money(ded) : '0원') + '</strong></div>' +
        '<div class="is-net"><span>예상 실수령</span><strong>' + money(o.rider_net_payout !== undefined && o.rider_net_payout !== null ? o.rider_net_payout : (o.delivery_fee - (o.commission_fee || 0))) + '</strong></div>' +
      '</div>' +
      '<div class="oc-actions"><button class="btn btn-sky" type="button" data-accept="' + o.id + '">콜 수락</button></div>' +
      '</div>';
  }

  function activeCard(o) {
    const actionBtn = o.status === 'assigned'
      ? '<button class="btn btn-gold" type="button" data-pickup="' + o.id + '">픽업 완료</button>'
      : '<button class="btn btn-mint" type="button" data-deliver="' + o.id + '">전달 완료</button>';
    return '<div class="order-card is-active-call" data-id="' + o.id + '">' +
      '<div class="oc-top"><span class="oc-store">' + App.esc(o.store_name) + ' <span class="row-sub">#' + o.id + '</span></span>' +
        '<div class="oc-badges">' + App.channelBadge(o.channel, o.channel_short, o.is_test) + App.statusBadge(o.status, o.status_label) + '</div></div>' +
      routeLines(o) +
      '<div class="oc-meta">' +
        (o.distance_km ? '<span>거리 <strong>' + o.distance_km + 'km</strong></span>' : '') +
        '<span>고객 <strong>' + App.esc(o.customer_phone) + '</strong></span>' +
        '<span>결제 <strong>' + App.esc(o.payment_label) + '</strong></span>' +
        (o.product_price ? '<span>상품가 <strong>' + money(o.product_price) + '</strong></span>' : '') +
      '</div>' +
      (o.request_note ? '<div class="oc-note">요청사항: ' + App.esc(o.request_note) + '</div>' : '') +
      '<div class="oc-fee-row"><span>배달료</span><strong>' + money(o.delivery_fee) + '</strong></div>' +
      '<div class="oc-actions">' + actionBtn + '</div>' +
      '</div>';
  }

  function historyCard(o) {
    const cancelled = o.status === 'cancelled';
    let extra = '';
    if (o.status === 'delivered') {
      const net = o.rider_net_payout !== null && o.rider_net_payout !== undefined ? o.rider_net_payout : o.rider_payout;
      extra = '<div class="oc-breakdown">' +
        '<div><span>배달료</span><strong>' + money(o.delivery_fee) + '</strong></div>' +
        '<div><span>수수료</span><strong>' + negMoney(o.commission_fee || 0) + '</strong></div>' +
        '<div><span>시간제보험</span><strong>' + (o.insurance_deduction ? '-' + money(o.insurance_deduction) : '0원') + '</strong></div>' +
        '<div class="is-net"><span>실수령</span><strong>' + money(net || 0) + '</strong></div>' +
        '</div>';
    } else if (o.status === 'cancelled') {
      extra = '<div class="oc-note">취소 사유: ' + App.esc(o.cancel_reason || '취소') + '</div>';
    }
    const when = o.delivered_at || o.cancelled_at || o.picked_up_at || o.assigned_at || o.created_at;
    return '<div class="order-card' + (cancelled ? ' oc-cancelled' : '') + '">' +
      '<div class="oc-top"><span class="oc-store">' + App.esc(o.store_name) + ' <span class="row-sub">#' + o.id + '</span></span>' +
        '<div class="oc-badges">' + App.channelBadge(o.channel, o.channel_short, o.is_test) + App.statusBadge(o.status, o.status_label) + '</div></div>' +
      routeLines(o) +
      '<div class="oc-meta"><span>' + App.esc(when) + '</span><span>배달료 <strong>' + money(o.delivery_fee) + '</strong></span></div>' +
      extra +
      '</div>';
  }

  function renderAvailable() {
    const box = el('riderAvailableOrders');
    el('availableCount').textContent = S.available.length + '건';
    setHtml(box, S.available.length
      ? S.available.map(availableCard).join('')
      : '<div class="empty-card">' + (S.me && S.me.status === 'available' ? '지금은 배차 대기 중인 콜이 없습니다. 새 콜이 들어오면 자동으로 표시됩니다.' : (S.me && S.me.status === 'busy' ? '진행 중인 콜을 완료하면 새 대기 콜이 표시됩니다.' : '출근(배차 대기) 상태가 되면 대기 콜이 표시됩니다.')) + '</div>');
  }

  function renderActive() {
    const box = el('riderActiveOrders');
    const active = S.orders.filter((o) => o.status === 'assigned' || o.status === 'picked_up');
    setHtml(box, active.length
      ? active.map(activeCard).join('')
      : '<div class="empty-card">진행 중인 콜이 없습니다.</div>');
    const badgeCount = active.length > 0 ? active.length : S.available.length;
    const badge = el('bnavBadge');
    badge.hidden = badgeCount === 0;
    badge.textContent = badgeCount;
  }

  function renderHistory() {
    const box = el('riderHistory');
    let list = S.orders;
    if (S.historyFilter === 'delivered' || S.historyFilter === 'cancelled') list = list.filter((o) => o.status === S.historyFilter);
    else if (S.historyFilter === 'active') list = list.filter((o) => o.status === 'assigned' || o.status === 'picked_up');
    setHtml(box, list.length
      ? list.map(historyCard).join('')
      : '<div class="empty-card">표시할 운행 내역이 없습니다.</div>');
  }

  async function loadMe() {
    const data = await App.api('GET', '/api/rider/me');
    S.me = Object.assign({}, data.user, { today: data.today || {} });
    S.settings = data.settings || S.settings;
    App.user = data.user;
    renderApprovalState();
    renderStatus();
  }

  async function loadAvailable() {
    if (!isApproved()) { S.available = []; renderAvailable(); return; }
    const data = await App.api('GET', '/api/rider/available');
    if (data.settings) S.settings = data.settings;
    S.available = data.orders;
    renderAvailable();
  }

  async function loadMyOrders() {
    const data = await App.api('GET', '/api/rider/orders');
    S.orders = data.orders;
    renderActive();
    renderHistory();
  }

  async function loadEarnings() {
    const data = await App.api('GET', '/api/rider/earnings?days=7');
    const wrap = el('earningsTable');
    wrap.querySelectorAll('.lt-row').forEach((n) => n.remove());
    const rows = data.days.slice().reverse().map(function (d) {
      return '<div class="lt-row">' +
        '<div class="cell" data-label="날짜">' + App.esc(d.day) + '</div>' +
        '<div class="cell" data-label="완료">' + d.delivered + '건</div>' +
        '<div class="cell" data-label="배달료 합계">' + money(d.gross) + '</div>' +
        '<div class="cell" data-label="수수료">' + negMoney(d.commission || 0) + '</div>' +
        '<div class="cell" data-label="보험료 차감">' + (d.insurance_deduction ? '-' + money(d.insurance_deduction) : '0원') + '</div>' +
        '<div class="cell" data-label="실수령액"><span class="money money-sky">' + money(d.payout) + '</span></div>' +
        '</div>';
    }).join('');
    wrap.insertAdjacentHTML('beforeend', rows);
  }

  async function refreshAll() {
    await loadMe();
    if (isApproved()) {
      await loadAvailable();
      await loadMyOrders();
      if (S.activeTab === 'earnings') await loadEarnings();
    }
  }

  async function changeStatus(target) {
    if (S.actionBusy) return;
    S.actionBusy = true;
    try {
      const data = await App.api('POST', '/api/rider/status', { status: target });
      setMe(data.user);
      App.user = data.user;
      renderStatus();
      const msg = target === 'available' ? '출근 완료 · 배차 대기 상태입니다.' : target === 'rest' ? '휴식 상태로 전환했습니다.' : '퇴근 처리했습니다.';
      App.toast(msg, 'ok');
      await loadAvailable();
    } catch (err) {
      App.toast(err.message, 'error');
    } finally { S.actionBusy = false; }
  }

  async function acceptOrder(id, btn) {
    if (S.actionBusy) return;
    S.actionBusy = true;
    btn.disabled = true;
    btn.textContent = '수락 중…';
    try {
      await App.api('POST', '/api/rider/orders/' + id + '/accept', {});
      App.toast('콜 #' + id + ' 을(를) 수락했습니다. 픽업 후 "픽업 완료"를 눌러주세요.', 'ok');
      await refreshAll();
    } catch (err) {
      App.toast(err.message, 'error');
      btn.disabled = false;
      btn.textContent = '콜 수락';
    } finally { S.actionBusy = false; }
  }

  async function pickupOrder(id, btn) {
    if (S.actionBusy) return;
    S.actionBusy = true;
    btn.disabled = true;
    btn.textContent = '처리 중…';
    try {
      await App.api('POST', '/api/rider/orders/' + id + '/pickup', {});
      App.toast('픽업 완료 처리했습니다. 전달 후 "전달 완료"를 눌러주세요.', 'ok');
      await refreshAll();
    } catch (err) {
      App.toast(err.message, 'error');
      btn.disabled = false;
      btn.textContent = '픽업 완료';
    } finally { S.actionBusy = false; }
  }

  async function deliverOrder(id, btn) {
    if (S.actionBusy) return;
    S.actionBusy = true;
    btn.disabled = true;
    btn.textContent = '처리 중…';
    try {
      const data = await App.api('POST', '/api/rider/orders/' + id + '/deliver', {});
      const o = data.order;
      const net = o.rider_net_payout !== null && o.rider_net_payout !== undefined ? o.rider_net_payout : o.rider_payout;
      let msg = '전달 완료! 실수령액 ' + money(net) + ' 이(가) 적립되었습니다.';
      if (o.insurance_deduction) msg += ' (시간제보험료 ' + money(o.insurance_deduction) + ' 차감)';
      App.toast(msg, 'ok');
      await refreshAll();
    } catch (err) {
      App.toast(err.message, 'error');
      btn.disabled = false;
      btn.textContent = '전달 완료';
    } finally { S.actionBusy = false; }
  }

  /* ---------------- 시간제보험 가입/토글 ---------------- */
  async function applyHourly(plateEl, licenseEl, termsEl, errEl, btn, insurerSelId, insurerCustomId) {
    if (errEl) errEl.hidden = true;
    const insurer = chosenInsurer(insurerSelId, insurerCustomId);
    if (!insurer) return showErr(errEl, '보험사명을 직접 입력해 주세요.');
    const body = {
      vehicle_plate: (plateEl.value || '').trim(),
      license_confirm: !!(licenseEl && licenseEl.checked),
      terms_agree: !!(termsEl && termsEl.checked),
      insurance_company: insurer,
    };
    if (!body.vehicle_plate) return showErr(errEl, '차량(이륜차) 번호판을 입력해 주세요.');
    if (!body.license_confirm) return showErr(errEl, '운전면허 보유·본인 확인에 체크해 주세요.');
    if (!body.terms_agree) return showErr(errEl, '시간제보험 약관 및 콜비 차감에 동의해 주세요.');
    btn.disabled = true;
    const original = btn.textContent;
    btn.textContent = '처리 중…';
    try {
      const data = await App.api('POST', '/api/rider/insurance/hourly', body);
      setMe(data.user);
      S.settings = data.settings || S.settings;
      App.user = data.user;
      App.toast(data.message, 'ok');
      renderApprovalState();
      renderStatus();
      if (isApproved()) {
        await loadAvailable();
        await loadMyOrders();
      }
    } catch (err) {
      showErr(errEl, err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = original;
    }
  }

  function showErr(errEl, msg) {
    if (errEl) { errEl.textContent = msg; errEl.hidden = false; }
    App.toast(msg, 'error');
  }

  async function toggleHourly() {
    if (!S.me || S.me.insurance_type !== 'hourly') return;
    const target = !isHourlyActive();
    try {
      const data = await App.api('POST', '/api/rider/insurance/hourly/toggle', { active: target });
      setMe(data.user);
      S.settings = data.settings || S.settings;
      App.user = data.user;
      renderStatus();
      App.toast(data.message, 'ok');
    } catch (err) { App.toast(err.message, 'error'); }
  }

  /* ---------------- 라이더 등록 신청 화면 ---------------- */
  function setRegisterType() {
    const checked = document.querySelector('input[name="reg_insurance_type"]:checked');
    const type = checked ? checked.value : 'personal';
    el('regPersonalBox').hidden = type !== 'personal';
    el('regHourlyBox').hidden = type !== 'hourly';
    INSURER_FIELDS.forEach(syncInsurerCustom);
  }

  function showView(view) {
    el('loginView').hidden = view !== 'login';
    el('registerView').hidden = view !== 'register';
  }

  async function loadBranchOptions() {
    try {
      const res = await fetch('/api/branches', { credentials: 'same-origin', cache: 'no-store' });
      const data = await res.json();
      const sel = el('regBranch');
      sel.innerHTML = (data.branches || []).map((b) => '<option value="' + b.id + '">' + App.esc(b.name) + (b.region ? ' · ' + App.esc(b.region) : '') + '</option>').join('') || '<option value="">운영 중인 지사 없음</option>';
    } catch (e) { /* ignore */ }
  }

  async function submitRegister(e) {
    e.preventDefault();
    const errBox = el('regError');
    const okBox = el('regSuccess');
    const btn = el('regSubmit');
    errBox.hidden = true;
    okBox.hidden = true;
    const type = (document.querySelector('input[name="reg_insurance_type"]:checked') || {}).value || 'personal';
    const password = el('regPassword').value;
    if (password !== el('regPasswordConfirm').value) {
      errBox.textContent = '비밀번호와 비밀번호 확인이 일치하지 않습니다.';
      errBox.hidden = false;
      return;
    }
    const fd = new FormData();
    fd.append('insurance_type', type);
    fd.append('username', el('regUsername').value.trim());
    fd.append('password', password);
    fd.append('name', el('regName').value.trim());
    fd.append('phone', el('regPhone').value.trim());
    fd.append('branch_id', el('regBranch').value);
    if (type === 'personal') {
      const insurer = chosenInsurer('regInsuranceCompanySelect', 'regInsuranceCompany');
      if (!insurer) {
        errBox.textContent = '보험사명을 선택하거나 직접 입력해 주세요.';
        errBox.hidden = false;
        return;
      }
      fd.append('insurance_company', insurer);
      fd.append('insurance_policy_no', el('regInsurancePolicy').value.trim());
      fd.append('insurance_expiry', el('regInsuranceExpiry').value);
      const fileInput = el('regInsuranceDoc');
      if (fileInput.files && fileInput.files[0]) fd.append('insurance_doc', fileInput.files[0]);
    } else {
      const insurer = chosenInsurer('regHourlyInsurer', 'regHourlyCustom');
      if (!insurer) {
        errBox.textContent = '보험사명을 선택하거나 직접 입력해 주세요.';
        errBox.hidden = false;
        return;
      }
      fd.append('insurance_company', insurer);
      fd.append('vehicle_plate', el('regVehiclePlate').value.trim());
      fd.append('license_confirm', el('regLicenseConfirm').checked ? '1' : '');
      fd.append('terms_agree', el('regTermsAgree').checked ? '1' : '');
    }
    btn.disabled = true;
    const original = btn.textContent;
    btn.textContent = '신청 중…';
    try {
      const res = await fetch('/api/rider/register', { method: 'POST', body: fd, credentials: 'same-origin' });
      let data = null;
      try { data = await res.json(); } catch (err) { data = null; }
      if (!res.ok || !data || data.ok === false) {
        throw new Error((data && data.error) || ('등록 신청에 실패했습니다. (HTTP ' + res.status + ')'));
      }
      let msg = data.message || '등록 신청이 접수되었습니다.';
      if (data.auto_approved) {
        msg += ' 지금 바로 로그인해 출근할 수 있습니다.';
      }
      okBox.textContent = msg;
      okBox.hidden = false;
      el('registerForm').reset();
      setRegisterType();
      App.toast(msg, 'ok');
      setTimeout(function () { if (!el('registerView').hidden) showView('login'); }, 2200);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
      errBox.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    } finally {
      btn.disabled = false;
      btn.textContent = original;
    }
  }

  function bind() {
    setupInsurers();
    loadInsurerOptions();
    el('btnGoAvailable').addEventListener('click', function () { changeStatus('available'); });
    el('btnRest').addEventListener('click', function () { changeStatus('rest'); });
    el('btnOffline').addEventListener('click', function () { changeStatus('offline'); });
    el('riderRefreshBtn').addEventListener('click', function () {
      refreshAll().then(() => App.toast('새로고침했습니다.', 'ok')).catch((e) => App.toast(e.message, 'error'));
    });

    el('riderAvailableOrders').addEventListener('click', function (e) {
      const btn = e.target.closest('[data-accept]');
      if (btn) acceptOrder(btn.dataset.accept, btn);
    });
    el('riderActiveOrders').addEventListener('click', function (e) {
      const pick = e.target.closest('[data-pickup]');
      if (pick) { pickupOrder(pick.dataset.pickup, pick); return; }
      const del = e.target.closest('[data-deliver]');
      if (del) deliverOrder(del.dataset.deliver, del);
    });
    el('riderHistoryFilter').addEventListener('click', function (e) {
      const chip = e.target.closest('.chip');
      if (!chip) return;
      S.historyFilter = chip.dataset.status;
      document.querySelectorAll('#riderHistoryFilter .chip').forEach((c) => c.classList.toggle('is-active', c === chip));
      renderHistory();
    });

    // 보험 설정
    el('insApplyBtn').addEventListener('click', function () {
      applyHourly(el('insPlate'), el('insLicense'), el('insTerms'), el('insError'), el('insApplyBtn'), 'insInsurer', 'insInsurerCustom');
    });
    el('insToggleBtn').addEventListener('click', toggleHourly);
    el('pendingHourlyBtn').addEventListener('click', function () {
      applyHourly(el('pendingPlate'), el('pendingLicense'), el('pendingTerms'), el('pendingHourlyError'), el('pendingHourlyBtn'), 'pendingInsurer', 'pendingInsurerCustom');
    });
    el('pendingRefreshBtn').addEventListener('click', function () {
      loadMe().then(function () {
        if (isApproved()) { loadAvailable(); loadMyOrders(); App.toast('승인되었습니다. 환영합니다!', 'ok'); }
        else App.toast('아직 승인 대기 중입니다.');
      }).catch((e) => App.toast(e.message, 'error'));
    });

    // 등록 신청 화면
    el('showRegisterBtn').addEventListener('click', function () {
      el('regError').hidden = true;
      el('regSuccess').hidden = true;
      setRegisterType();
      showView('register');
      loadBranchOptions();
    });    el('showLoginLink').addEventListener('click', function (e) { e.preventDefault(); showView('login'); });
    document.querySelectorAll('input[name="reg_insurance_type"]').forEach((r) => r.addEventListener('change', setRegisterType));
    el('registerForm').addEventListener('submit', submitRegister);

    document.addEventListener('tabchange', function (e) {
      S.activeTab = e.detail.tab;
      if (S.activeTab === 'earnings') loadEarnings().catch(() => {});
      if (S.activeTab === 'history') loadMyOrders().catch(() => {});
    });
    document.addEventListener('ordercreated', function () { if (isApproved()) refreshAll().catch(() => {}); });
  }

  function startPolling() {
    stopPolling();
    App.pollTimer = setInterval(function () {
      if (document.visibilityState !== 'visible' || S.pollBusy) return;
      S.pollBusy = true;
      loadMe().then(function () {
        if (isApproved()) return loadAvailable().then(loadMyOrders);
        return null;
      }).catch(function () {}).finally(function () { S.pollBusy = false; });
    }, 5000);
  }
  function stopPolling() {
    if (App.pollTimer) { clearInterval(App.pollTimer); App.pollTimer = null; }
  }

  window.RoleHooks = {
    onEnter: async function () {
      try {
        await loadMe();
        if (isApproved()) {
          await loadAvailable();
          await loadMyOrders();
        }
        startPolling();
      } catch (err) { App.toast(err.message, 'error'); }
    },
    onLeave: function () { stopPolling(); },
    onUserUpdate: function (user) { setMe(user); renderStatus(); renderApprovalState(); },
  };

  document.addEventListener('DOMContentLoaded', bind);
})();
