/* 별별딜리버리 관리자 앱 */
(function () {
  'use strict';
  const App = window.App;
  const S = {
    overview: null,
    orders: [],
    stores: [],
    riders: [],
    branches: [],
    pricing: [],
    settings: null,
    filters: { status: '', channel: '', store_id: '', branch_id: '', q: '' },
    approvalFilter: '',
    activeTab: 'dashboard',
    assignOrderId: null,
    cancelOrderId: null,
    editStoreId: null,
    chargeStoreId: null,
    editRiderId: null,
    rejectRiderId: null,
    editBranchId: null,
    integStoreId: null,
    pollBusy: false,
    searchTimer: null,
    sse: null,
    sseRefreshTimer: null,
  };
  const el = (id) => document.getElementById(id);
  const money = (n) => App.won(n);

  /* ---------------- 개요 ---------------- */
  async function loadOverview() {
    const data = await App.api('GET', '/api/admin/overview');
    S.overview = data;
    el('ovReceived').textContent = data.counts.received || 0;
    el('ovAssigned').textContent = data.counts.assigned || 0;
    el('ovPicked').textContent = data.counts.picked_up || 0;
    el('ovDeliveredToday').textContent = data.today.delivered || 0;
    el('ovTodayCreated').textContent = '오늘 접수 ' + (data.today.created || 0) + '건 · 취소 ' + (data.today.cancelled || 0) + '건';
    el('ovRevenue').textContent = money(data.today.revenue || 0);
    el('ovCompany').textContent = '수수료 ' + money(data.today.commission || 0) + ' · 시간제보험 ' + money(data.today.insurance_deduction || 0) + ' · 라이더 실수령 ' + money(data.today.rider_payout || 0);
    el('ovRiders').textContent = data.riders.total || 0;
    el('ovRidersDetail').textContent = '대기 ' + (data.riders.available || 0) + ' · 운행 ' + (data.riders.busy || 0) + ' · 휴식 ' + (data.riders.rest || 0) + ' · 미출근 ' + (data.riders.offline || 0);
    const pending = data.riders_pending || 0;
    const pendingBadge = el('tabBadgePending');
    if (pendingBadge) { pendingBadge.hidden = pending === 0; pendingBadge.textContent = pending; }
    const chipCount = el('pendingCountChip');
    if (chipCount) chipCount.textContent = pending ? '(' + pending + ')' : '';
  }

  /* ---------------- 주문 관제 ---------------- */
  function routeHtml(o) {
    const note = o.request_note ? '<div class="route-note">' + App.esc(o.request_note) + '</div>' : '';
    return '<div class="route">' +
      '<div class="route-line"><span class="route-tag route-pick">픽업</span><span>' + App.esc(o.pickup_address) + (o.pickup_detail ? ' ' + App.esc(o.pickup_detail) : '') + '</span></div>' +
      '<div class="route-line"><span class="route-tag route-drop">도착</span><span>' + App.esc(o.dropoff_address) + (o.dropoff_detail ? ' ' + App.esc(o.dropoff_detail) : '') + '</span></div>' +
      note + '</div>';
  }

  function renderOrders() {
    const wrap = el('adminOrders');
    wrap.querySelectorAll('.lt-row').forEach((n) => n.remove());
    el('adminOrdersEmpty').hidden = S.orders.length > 0;
    const rows = S.orders.map(function (o) {
      let actions = '';
      if (o.status === 'received' || o.status === 'assigned') {
        actions += '<button class="btn btn-ghost btn-mini" type="button" data-assign="' + o.id + '">' + (o.status === 'received' ? '배차' : '변경') + '</button>';
      }
      if (o.status === 'received' || o.status === 'assigned' || o.status === 'picked_up') {
        actions += '<button class="btn btn-ghost btn-mini" type="button" data-cancel="' + o.id + '">취소</button>';
      }
      if (!actions) actions = '<span class="row-sub">-</span>';
      const extId = o.external_order_id ? '<div class="row-sub">외부 ' + App.esc(o.external_order_id) + '</div>' : '';
      const rider = o.rider_name
        ? App.esc(o.rider_name) + (o.rider_phone ? '<div class="row-sub">' + App.esc(o.rider_phone) + '</div>' : '') +
          (o.rider_net_payout !== null && o.rider_net_payout !== undefined
            ? '<div class="row-sub">실수령 ' + money(o.rider_net_payout) + (o.insurance_deduction ? ' (보험 -' + money(o.insurance_deduction) + ')' : '') + '</div>'
            : (o.rider_payout !== null && o.rider_payout !== undefined ? '<div class="row-sub">정산 ' + money(o.rider_payout) + '</div>' : ''))
        : '<span class="row-sub">' + (o.status === 'cancelled' ? '-' : '배차 대기') + '</span>';
      return '<div class="lt-row" data-id="' + o.id + '">' +
        '<div class="cell" data-label="접수">' + App.fmtTime(o.created_at) + '<div class="row-sub">#' + o.id + '</div></div>' +
        '<div class="cell" data-label="상태">' + App.statusBadge(o.status, o.status_label) + '</div>' +
        '<div class="cell" data-label="채널">' + App.channelBadge(o.channel, o.channel_short, o.is_test) + extId + '</div>' +
        '<div class="cell" data-label="상점·고객"><span class="row-main">' + App.esc(o.store_name) + '</span><div class="row-sub">' + App.esc(o.customer_phone) + (o.branch_name ? ' · ' + App.esc(o.branch_name) : '') + '</div></div>' +
        '<div class="cell" data-label="경로">' + routeHtml(o) + '</div>' +
        '<div class="cell" data-label="결제·금액">' + App.esc(o.payment_label) + ' · <span class="money money-gold">' + money(o.delivery_fee) + '</span>' +
          (o.distance_km ? '<div class="row-sub">' + o.distance_km + 'km · ' + (o.fee_mode === 'auto' ? '자동' : '수동') + '</div>' : '<div class="row-sub">' + (o.fee_mode === 'auto' ? '자동' : '수동') + '</div>') +
          (o.product_price ? '<div class="row-sub">상품 ' + money(o.product_price) + '</div>' : '') + '</div>' +
        '<div class="cell" data-label="라이더">' + rider + '</div>' +
        '<div class="cell no-label"><div class="row-actions">' + actions + '</div></div>' +
        '</div>';
    }).join('');
    wrap.insertAdjacentHTML('beforeend', rows);
  }

  async function loadOrders() {
    const params = new URLSearchParams();
    if (S.filters.status) params.set('status', S.filters.status);
    if (S.filters.channel) params.set('channel', S.filters.channel);
    if (S.filters.store_id) params.set('store_id', S.filters.store_id);
    if (S.filters.branch_id) params.set('branch_id', S.filters.branch_id);
    if (S.filters.q) params.set('q', S.filters.q);
    params.set('limit', '200');
    const data = await App.api('GET', '/api/admin/orders?' + params.toString());
    S.orders = data.orders;
    renderOrders();
  }

  function findOrder(id) { return S.orders.find((o) => String(o.id) === String(id)); }

  /* ---------------- 상점 관리 ---------------- */
  function renderStores() {
    const wrap = el('storesTable');
    wrap.querySelectorAll('.lt-row').forEach((n) => n.remove());
    el('storesEmpty').hidden = S.stores.length > 0;
    const rows = S.stores.map(function (s) {
      return '<div class="lt-row">' +
        '<div class="cell" data-label="ID">' + s.id + '</div>' +
        '<div class="cell" data-label="상점명"><span class="row-main">' + App.esc(s.name) + '</span>' + (s.branch_name ? '<div class="row-sub">' + App.esc(s.branch_name) + '</div>' : '') + '</div>' +
        '<div class="cell" data-label="아이디">' + App.esc(s.username) + '</div>' +
        '<div class="cell" data-label="대표·연락처">' + App.esc(s.owner_name || '-') + '<div class="row-sub">' + App.esc(s.phone || '-') + '</div></div>' +
        '<div class="cell" data-label="예치금"><span class="money money-gold">' + money(s.balance) + '</span></div>' +
        '<div class="cell" data-label="주문">' + s.order_count + '<div class="row-sub">진행 ' + s.active_orders + '</div></div>' +
        '<div class="cell" data-label="상태">' + (s.active ? '<span class="badge st-delivered">활성</span>' : '<span class="badge st-cancelled">비활성</span>') + '</div>' +
        '<div class="cell no-label"><div class="row-actions">' +
          '<button class="btn btn-ghost btn-mini" type="button" data-charge="' + s.id + '">충전</button>' +
          '<button class="btn btn-ghost btn-mini" type="button" data-edit-store="' + s.id + '">수정</button>' +
        '</div></div></div>';
    }).join('');
    wrap.insertAdjacentHTML('beforeend', rows);

    // 상점 필터 & 연동 상점 선택 채우기
    const filter = el('adminStoreFilter');
    const prevFilter = S.filters.store_id;
    filter.innerHTML = '<option value="">전체 상점</option>' + S.stores.map((s) => '<option value="' + s.id + '">' + App.esc(s.name) + ' (' + App.esc(s.username) + ')</option>').join('');
    filter.value = prevFilter || '';

    const integSel = el('adminIntegStore');
    const prevInteg = S.integStoreId;
    integSel.innerHTML = S.stores.map((s) => '<option value="' + s.id + '">' + App.esc(s.name) + ' (' + App.esc(s.username) + ')</option>').join('');
    if (!S.stores.length) {
      integSel.innerHTML = '<option value="">등록된 상점이 없습니다</option>';
      S.integStoreId = null;
    } else if (prevInteg && S.stores.some((s) => String(s.id) === String(prevInteg))) {
      S.integStoreId = Number(prevInteg);
      integSel.value = prevInteg;
    } else {
      S.integStoreId = S.stores[0].id;
      integSel.value = S.stores[0].id;
    }
  }

  async function loadStores() {
    const data = await App.api('GET', '/api/admin/stores');
    S.stores = data.stores;
    renderStores();
  }

  /* ---------------- 지사 관리 ---------------- */
  function fillBranchSelect(sel, selectedId) {
    if (!sel) return;
    sel.innerHTML = S.branches.length
      ? S.branches.map((b) => '<option value="' + b.id + '"' + (String(b.id) === String(selectedId) ? ' selected' : '') + '>' + App.esc(b.name) + (b.status === 'active' ? '' : ' (운영 중지)') + '</option>').join('')
      : '<option value="">등록된 지사 없음</option>';
  }

  function fillBranchSelects() {
    const bf = el('adminBranchFilter');
    if (bf) {
      const prev = S.filters.branch_id;
      bf.innerHTML = '<option value="">전체 지사</option>' + S.branches.map((b) => '<option value="' + b.id + '">' + App.esc(b.name) + '</option>').join('');
      bf.value = prev || '';
    }
    if (el('storeBranch')) fillBranchSelect(el('storeBranch'), el('storeBranch').value || (S.branches[0] && S.branches[0].id));
    if (el('riderBranch')) fillBranchSelect(el('riderBranch'), el('riderBranch').value || (S.branches[0] && S.branches[0].id));
  }

  function renderBranches() {
    const wrap = el('branchesTable');
    if (!wrap) return;
    wrap.querySelectorAll('.lt-row').forEach((n) => n.remove());
    el('branchesEmpty').hidden = S.branches.length > 0;
    const rows = S.branches.map(function (b) {
      return '<div class="lt-row">' +
        '<div class="cell" data-label="ID">' + b.id + '</div>' +
        '<div class="cell" data-label="지사명"><span class="row-main">' + App.esc(b.name) + '</span></div>' +
        '<div class="cell" data-label="담당 구역">' + App.esc(b.region) + '</div>' +
        '<div class="cell" data-label="지사장·연락처">' + App.esc(b.manager_name) + '<div class="row-sub">' + App.esc(b.phone) + '</div></div>' +
        '<div class="cell" data-label="상점·라이더">상점 ' + b.store_count + ' · 라이더 ' + b.rider_count + '</div>' +
        '<div class="cell" data-label="진행 콜">' + b.active_orders + '건</div>' +
        '<div class="cell" data-label="상태">' + (b.status === 'active' ? '<span class="badge st-delivered">운영 중</span>' : '<span class="badge st-cancelled">운영 중지</span>') + '</div>' +
        '<div class="cell no-label"><div class="row-actions"><button class="btn btn-ghost btn-mini" type="button" data-edit-branch="' + b.id + '">수정</button></div></div>' +
        '</div>';
    }).join('');
    wrap.insertAdjacentHTML('beforeend', rows);
  }

  async function loadBranches() {
    const data = await App.api('GET', '/api/admin/branches');
    S.branches = data.branches;
    renderBranches();
    fillBranchSelects();
  }

  function openBranchModal(id) {
    const b = id ? S.branches.find((x) => String(x.id) === String(id)) : null;
    S.editBranchId = b ? b.id : null;
    el('branchModalTitle').textContent = b ? '지사 정보 수정 · ' + b.name : '지사 개설';
    el('branchSubmitBtn').textContent = b ? '저장' : '지사 개설';
    el('branchName').value = b ? b.name : '';
    el('branchRegion').value = b ? b.region : '';
    el('branchManager').value = b ? b.manager_name : '';
    el('branchPhone').value = b ? b.phone : '';
    el('branchStatus').value = b ? b.status : 'active';
    el('branchFormError').hidden = true;
    App.openModal('branchModal');
  }

  async function submitBranch(e) {
    e.preventDefault();
    const errBox = el('branchFormError');
    errBox.hidden = true;
    const body = {
      name: el('branchName').value.trim(),
      region: el('branchRegion').value.trim(),
      manager_name: el('branchManager').value.trim(),
      phone: el('branchPhone').value.trim(),
      status: el('branchStatus').value,
    };
    try {
      if (S.editBranchId) await App.api('PATCH', '/api/admin/branches/' + S.editBranchId, body);
      else await App.api('POST', '/api/admin/branches', body);
      App.closeModal('branchModal');
      App.toast(S.editBranchId ? '지사 정보를 저장했습니다.' : '지사를 개설했습니다.', 'ok');
      await loadBranches();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    }
  }

  /* ---------------- 라이더 관리 ---------------- */
  function approvalBadge(status, label) {
    const cls = status === 'approved' ? 'st-delivered' : status === 'pending' ? 'st-received' : 'st-cancelled';
    return '<span class="badge ' + cls + '">' + App.esc(label || status) + '</span>';
  }

  function renderRiders() {
    const wrap = el('ridersTable');
    wrap.querySelectorAll('.lt-row').forEach((n) => n.remove());
    el('ridersEmpty').hidden = S.riders.length > 0;
    const rows = S.riders.map(function (r) {
      let actions = '';
      if (r.approval_status === 'pending') {
        actions += '<button class="btn btn-mint btn-mini" type="button" data-approve-rider="' + r.id + '">승인</button>';
        actions += '<button class="btn btn-ghost btn-mini" type="button" data-reject-rider="' + r.id + '">반려</button>';
      } else if (r.approval_status === 'rejected') {
        actions += '<button class="btn btn-mint btn-mini" type="button" data-approve-rider="' + r.id + '">재승인</button>';
      }
      actions += '<button class="btn btn-ghost btn-mini" type="button" data-edit-rider="' + r.id + '">수정</button>';
      const ins = r.insurance_type === 'hourly'
        ? '<span class="badge ' + (r.hourly_insurance_active ? 'st-delivered' : 'st-offline') + '">시간제 ' + (r.hourly_insurance_active ? 'ON' : 'OFF') + '</span>' +
          '<div class="row-sub">차량 ' + App.esc(r.vehicle_plate || '-') + '</div>'
        : (r.insurance_company
          ? '<span class="badge st-assigned">개인</span>' +
            '<div class="row-sub">' + App.esc(r.insurance_company) + ' · ' + App.esc(r.insurance_policy_no) + ' · 만료 ' + App.esc(r.insurance_expiry) + '</div>' +
            (r.has_insurance_doc
              ? '<div class="row-actions" style="margin-top:5px"><a class="btn btn-ghost btn-mini" href="/api/admin/riders/' + r.id + '/insurance-doc" target="_blank" rel="noopener">증명서 보기</a>' +
                '<a class="btn btn-ghost btn-mini" href="/api/admin/riders/' + r.id + '/insurance-doc?download=1">다운로드</a></div>'
              : '<div class="row-sub">가입증명서 미첨부</div>')
          : '<span class="row-sub">보험 정보 없음</span>');
      const approval = approvalBadge(r.approval_status, r.approval_label) +
        (r.approval_status === 'rejected' && r.rejection_reason ? '<div class="row-sub">사유: ' + App.esc(r.rejection_reason) + '</div>' : '') +
        (r.approval_status === 'pending' ? '<div class="row-sub">신청 ' + App.fmtTime(r.created_at) + '</div>' : '');
      return '<div class="lt-row">' +
        '<div class="cell" data-label="이름"><span class="row-main">' + App.esc(r.name) + '</span>' + (r.active ? '' : ' <span class="badge st-cancelled">비활성</span>') +
          '<div class="row-sub">' + App.esc(r.username) + ' · 수수료 ' + r.fee_rate + '%</div></div>' +
        '<div class="cell" data-label="지사·연락처">' + App.esc(r.branch_name || '-') + '<div class="row-sub">' + App.esc(r.phone || '-') + '</div></div>' +
        '<div class="cell" data-label="출근">' + App.riderStatusBadge(r.status, r.status_label) + '</div>' +
        '<div class="cell" data-label="승인">' + approval + '</div>' +
        '<div class="cell" data-label="유상운송보험">' + ins + '</div>' +
        '<div class="cell" data-label="오늘 운행">' + r.today_delivered + '건 · <span class="money money-mint">' + money(r.today_payout) + '</span>' +
          (r.active_orders ? '<div class="row-sub">진행 ' + r.active_orders + '건</div>' : '') + '</div>' +
        '<div class="cell no-label"><div class="row-actions">' + actions + '</div></div>' +
        '</div>';
    }).join('');
    wrap.insertAdjacentHTML('beforeend', rows);
  }

  async function loadRiders() {
    const qs = S.approvalFilter ? '?approval=' + encodeURIComponent(S.approvalFilter) : '';
    const data = await App.api('GET', '/api/admin/riders' + qs);
    S.riders = data.riders;
    renderRiders();
    if (el('assignModal').hidden === false) fillAssignSelect(S.assignOrderId);
  }

  async function approveRider(id) {
    const r = S.riders.find((x) => String(x.id) === String(id));
    const ok = await App.confirm({
      title: '라이더 등록 승인',
      message: (r ? r.name + ' (' + r.username + ') · ' + (r.insurance_company || '보험 정보') + ' · ' + (r.insurance_policy_no || '') : '라이더') + '\n유상운송보험 가입증명서를 확인했으며 등록을 승인할까요?',
      okLabel: '승인',
    });
    if (!ok) return;
    try {
      await App.api('POST', '/api/admin/riders/' + id + '/approve', {});
      App.toast('라이더 등록을 승인했습니다. 이제 출근과 콜 수락이 가능합니다.', 'ok');
      await loadRiders();
      await loadOverview();
    } catch (err) { App.toast(err.message, 'error'); }
  }

  function openReject(id) {
    const r = S.riders.find((x) => String(x.id) === String(id));
    if (!r) return;
    S.rejectRiderId = r.id;
    el('rejectError').hidden = true;
    el('rejectReasonInput').value = '';
    el('rejectRiderInfo').innerHTML = '<div><strong>' + App.esc(r.name) + '</strong> (' + App.esc(r.username) + ') · ' + App.esc(r.branch_name || '') + '</div>' +
      '<div>보험: ' + App.esc(r.insurance_company || '-') + ' · ' + App.esc(r.insurance_policy_no || '-') + ' · 만료 ' + App.esc(r.insurance_expiry || '-') + '</div>';
    App.openModal('rejectModal');
  }

  async function confirmReject() {
    const errBox = el('rejectError');
    errBox.hidden = true;
    const reason = el('rejectReasonInput').value.trim();
    if (!reason) { errBox.textContent = '반려 사유를 입력해 주세요.'; errBox.hidden = false; return; }
    try {
      await App.api('POST', '/api/admin/riders/' + S.rejectRiderId + '/reject', { reason: reason });
      App.closeModal('rejectModal');
      App.toast('등록을 반려했습니다.', 'ok');
      await loadRiders();
      await loadOverview();
    } catch (err) { errBox.textContent = err.message; errBox.hidden = false; }
  }

  /* ---------------- 요금 기준 ---------------- */
  function renderPricing() {
    const form = el('pricingForm');
    form.innerHTML = S.pricing.map(function (p) {
      return '<div class="pricing-row">' +
        '<label>' + App.esc(p.label) + '<small>' + App.esc(p.key) + '</small></label>' +
        '<input type="number" step="any" data-pkey="' + App.esc(p.key) + '" value="' + App.esc(p.value) + '">' +
        '<span class="unit">' + App.esc(p.unit) + '</span>' +
        '<span class="desc">' + App.esc(p.description) + '</span>' +
        '</div>';
    }).join('');
  }

  async function loadPricing() {
    const data = await App.api('GET', '/api/admin/pricing');
    S.pricing = data.pricing;
    renderPricing();
  }

  async function savePricing() {
    const errBox = el('pricingError');
    errBox.hidden = true;
    const body = {};
    el('pricingForm').querySelectorAll('input[data-pkey]').forEach(function (inp) {
      body[inp.dataset.pkey] = inp.value;
    });
    const btn = el('pricingSaveBtn');
    btn.disabled = true;
    try {
      const data = await App.api('PUT', '/api/admin/pricing', { pricing: body });
      S.pricing = data.pricing;
      renderPricing();
      // 시간제보험 설정도 함께 저장
      if (el('settingHourlyFee')) {
        const sdata = await App.api('PUT', '/api/admin/settings', {
          hourly_insurance_fee_per_call: el('settingHourlyFee').value,
          hourly_auto_approve: el('settingHourlyAuto').checked,
        });
        S.settings = sdata.settings;
        renderSettings();
      }
      App.toast('요금·보험 설정을 저장했습니다. 상점 콜 접수와 라이더 정산에 바로 반영됩니다.', 'ok');
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    } finally { btn.disabled = false; }
  }

  function renderSettings() {
    if (!S.settings || !el('settingHourlyFee')) return;
    el('settingHourlyFee').value = S.settings.hourly_insurance_fee_per_call;
    el('settingHourlyAuto').checked = !!S.settings.hourly_auto_approve;
    el('settingHourlySummary').textContent = '콜당 ' + money(S.settings.hourly_insurance_fee_per_call) + ' 차감 · 시간제 가입 즉시 적용 ' +
      (S.settings.hourly_auto_approve ? 'ON' : 'OFF (관리자 수동 승인)');
  }

  async function loadSettings() {
    const data = await App.api('GET', '/api/admin/settings');
    S.settings = data.settings;
    renderSettings();
  }

  /* ---------------- 매출 요약 ---------------- */
  async function loadDaily() {
    const data = await App.api('GET', '/api/admin/summary/daily?days=7');
    const wrap = el('dailyTable');
    wrap.querySelectorAll('.lt-row').forEach((n) => n.remove());
    const rows = data.daily.map(function (d) {
      return '<div class="lt-row">' +
        '<div class="cell" data-label="날짜"><span class="row-main">' + App.esc(d.day) + '</span></div>' +
        '<div class="cell" data-label="접수">' + d.created + '건</div>' +
        '<div class="cell" data-label="완료">' + d.delivered + '건</div>' +
        '<div class="cell" data-label="취소">' + d.cancelled + '건</div>' +
        '<div class="cell" data-label="배달료 매출"><span class="money money-gold">' + money(d.revenue) + '</span></div>' +
        '<div class="cell" data-label="수수료 수입"><span class="money money-mint">' + money(d.commission) + '</span></div>' +
        '<div class="cell" data-label="시간제보험 차감"><span class="money">' + money(d.insurance_deduction) + '</span></div>' +
        '<div class="cell" data-label="라이더 실수령"><span class="money money-sky">' + money(d.rider_payout) + '</span></div>' +
        '</div>';
    }).join('');
    wrap.insertAdjacentHTML('beforeend', rows);
  }

  /* ---------------- 채널 연동 ---------------- */
  async function loadIntegrations() {
    if (S.stores.length === 0) await loadStores();
    if (!S.integStoreId) {
      el('adminIntegrations').innerHTML = '<div class="empty-card">먼저 상점을 등록해 주세요.</div>';
      return;
    }
    const sid = S.integStoreId;
    const data = await App.api('GET', '/api/admin/stores/' + sid + '/integrations');
    App.mountIntegrations(el('adminIntegrations'), data.integrations, sid, '/api/admin/stores/' + sid);
  }

  /* ---------------- 배차 모달 ---------------- */
  function fillAssignSelect(orderId) {
    const sel = el('assignRiderSelect');
    const order = findOrder(orderId);
    const currentRider = order ? order.rider_id : null;
    const options = S.riders.filter((r) => r.active).map(function (r) {
      const label = r.name + ' (' + r.status_label + ' · 수수료 ' + r.fee_rate + '% · 오늘 ' + r.today_delivered + '건)';
      return '<option value="' + r.id + '"' + (String(r.id) === String(currentRider) ? ' selected' : '') + '>' + App.esc(label) + '</option>';
    }).join('');
    sel.innerHTML = options || '<option value="">배차 가능한 라이더가 없습니다</option>';
  }

  async function openAssign(orderId) {
    const order = findOrder(orderId);
    if (!order) return;
    S.assignOrderId = orderId;
    el('assignError').hidden = true;
    el('assignOrderInfo').innerHTML =
      '<div><strong>콜 #' + order.id + '</strong> · ' + App.esc(order.store_name) + ' · ' + App.esc(order.status_label) + '</div>' +
      '<div>픽업: ' + App.esc(order.pickup_address) + (order.pickup_detail ? ' ' + App.esc(order.pickup_detail) : '') + '</div>' +
      '<div>도착: ' + App.esc(order.dropoff_address) + (order.dropoff_detail ? ' ' + App.esc(order.dropoff_detail) : '') + '</div>' +
      '<div>배달료: ' + money(order.delivery_fee) + ' · 현재 라이더: ' + App.esc(order.rider_name || '없음') + '</div>';
    App.openModal('assignModal');
    if (!S.riders.length) {
      try { await loadRiders(); } catch (e) { /* ignore */ }
    }
    fillAssignSelect(orderId);
  }

  async function confirmAssign() {
    const errBox = el('assignError');
    errBox.hidden = true;
    const riderId = el('assignRiderSelect').value;
    if (!riderId) {
      errBox.textContent = '배차할 라이더를 선택해 주세요.';
      errBox.hidden = false;
      return;
    }
    const btn = el('assignConfirmBtn');
    btn.disabled = true;
    try {
      await App.api('POST', '/api/admin/orders/' + S.assignOrderId + '/assign', { rider_id: Number(riderId) });
      App.closeModal('assignModal');
      App.toast('콜 #' + S.assignOrderId + ' 배차가 완료되었습니다.', 'ok');
      await refreshDashboard();
      await loadRiders();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    } finally { btn.disabled = false; }
  }

  function openCancel(orderId) {
    const order = findOrder(orderId);
    if (!order) return;
    S.cancelOrderId = orderId;
    el('cancelError').hidden = true;
    el('cancelReasonInput').value = '';
    el('cancelOrderInfo').innerHTML =
      '<div><strong>콜 #' + order.id + '</strong> · ' + App.esc(order.store_name) + ' · ' + App.esc(order.status_label) + '</div>' +
      '<div>' + App.esc(order.pickup_address) + ' → ' + App.esc(order.dropoff_address) + '</div>' +
      '<div>배달료 ' + money(order.delivery_fee) + ' 전액이 상점 예치금으로 환불됩니다.</div>';
    App.openModal('cancelOrderModal');
  }

  async function confirmCancel() {
    const errBox = el('cancelError');
    errBox.hidden = true;
    const btn = el('cancelConfirmBtn');
    btn.disabled = true;
    try {
      await App.api('POST', '/api/admin/orders/' + S.cancelOrderId + '/cancel', { reason: el('cancelReasonInput').value.trim() });
      App.closeModal('cancelOrderModal');
      App.toast('콜 #' + S.cancelOrderId + ' 이(가) 취소되었습니다.', 'ok');
      await refreshDashboard();
      if (S.activeTab === 'stores') await loadStores();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    } finally { btn.disabled = false; }
  }

  /* ---------------- 상점 모달 ---------------- */
  function resetStoreForm() {
    el('storeForm').reset();
    el('storeFormError').hidden = true;
    el('storeUsername').disabled = false;
  }
  function openStoreAdd() {
    resetStoreForm();
    el('storeModalTitle').textContent = '상점 추가';
    fillBranchSelect(el('storeBranch'), S.branches[0] && S.branches[0].id);
    App.openModal('storeModal');
  }
  async function submitStoreAdd(e) {
    e.preventDefault();
    const errBox = el('storeFormError');
    errBox.hidden = true;
    const body = {
      username: el('storeUsername').value.trim(),
      name: el('storeName').value.trim(),
      owner_name: el('storeOwner').value.trim(),
      phone: el('storePhone').value.trim(),
      address: el('storeAddress').value.trim(),
      initial_balance: parseInt(el('storeInitialBalance').value || '0', 10) || 0,
      password: el('storePassword').value,
      branch_id: el('storeBranch').value || undefined,
    };
    try {
      await App.api('POST', '/api/admin/stores', body);
      App.closeModal('storeModal');
      App.toast('상점을 추가했습니다.', 'ok');
      await loadStores();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    }
  }
  function openStoreEdit(id) {
    const s = S.stores.find((x) => String(x.id) === String(id));
    if (!s) return;
    S.editStoreId = s.id;
    el('storeEditTitle').textContent = '상점 정보 수정 · ' + s.name;
    el('editStoreName').value = s.name;
    el('editStoreOwner').value = s.owner_name || '';
    el('editStorePhone').value = s.phone || '';
    el('editStoreAddress').value = s.address || '';
    el('editStorePassword').value = '';
    el('editStoreActive').checked = !!s.active;
    fillBranchSelect(el('editStoreBranch'), s.branch_id || (S.branches[0] && S.branches[0].id));
    el('storeEditError').hidden = true;
    App.openModal('storeEditModal');
  }
  async function submitStoreEdit(e) {
    e.preventDefault();
    const errBox = el('storeEditError');
    errBox.hidden = true;
    const body = {
      name: el('editStoreName').value.trim(),
      owner_name: el('editStoreOwner').value.trim(),
      phone: el('editStorePhone').value.trim(),
      address: el('editStoreAddress').value.trim(),
      active: el('editStoreActive').checked,
      branch_id: el('editStoreBranch').value || undefined,
    };
    const pw = el('editStorePassword').value;
    if (pw) body.password = pw;
    try {
      await App.api('PATCH', '/api/admin/stores/' + S.editStoreId, body);
      App.closeModal('storeEditModal');
      App.toast('상점 정보를 저장했습니다.', 'ok');
      await loadStores();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    }
  }
  function openCharge(id) {
    const s = S.stores.find((x) => String(x.id) === String(id));
    if (!s) return;
    S.chargeStoreId = s.id;
    el('chargeForm').reset();
    el('chargeError').hidden = true;
    el('chargeStoreInfo').innerHTML = '<div><strong>' + App.esc(s.name) + '</strong> (' + App.esc(s.username) + ')</div><div>현재 예치금: ' + money(s.balance) + '</div>';
    App.openModal('chargeModal');
  }
  async function submitCharge(e) {
    e.preventDefault();
    const errBox = el('chargeError');
    errBox.hidden = true;
    try {
      const data = await App.api('POST', '/api/admin/stores/' + S.chargeStoreId + '/charge', {
        amount: parseInt(el('chargeAmount').value || '0', 10) || 0,
        note: el('chargeNote').value.trim(),
      });
      App.closeModal('chargeModal');
      App.toast('충전 완료 · 현재 예치금 ' + money(data.balance), 'ok');
      await loadStores();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    }
  }

  /* ---------------- 라이더 모달 ---------------- */
  function openRiderAdd() {
    el('riderForm').reset();
    el('riderFeeRate').value = '20';
    fillBranchSelect(el('riderBranch'), S.branches[0] && S.branches[0].id);
    el('riderFormError').hidden = true;
    App.openModal('riderModal');
  }
  async function submitRiderAdd(e) {
    e.preventDefault();
    const errBox = el('riderFormError');
    errBox.hidden = true;
    try {
      await App.api('POST', '/api/admin/riders', {
        username: el('riderUsername').value.trim(),
        name: el('riderName').value.trim(),
        phone: el('riderPhone').value.trim(),
        fee_rate: parseFloat(el('riderFeeRate').value || '20'),
        password: el('riderPassword').value,
        branch_id: el('riderBranch').value || undefined,
      });
      App.closeModal('riderModal');
      App.toast('라이더를 추가했습니다.', 'ok');
      await loadRiders();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    }
  }
  function openRiderEdit(id) {
    const r = S.riders.find((x) => String(x.id) === String(id));
    if (!r) return;
    S.editRiderId = r.id;
    el('riderEditTitle').textContent = '라이더 정보 수정 · ' + r.name;
    el('editRiderName').value = r.name;
    el('editRiderPhone').value = r.phone || '';
    el('editRiderFeeRate').value = r.fee_rate;
    el('editRiderStatus').value = r.status;
    el('editRiderPassword').value = '';
    el('editRiderActive').checked = !!r.active;
    fillBranchSelect(el('editRiderBranch'), r.branch_id || (S.branches[0] && S.branches[0].id));
    el('riderEditError').hidden = true;
    App.openModal('riderEditModal');
  }
  async function submitRiderEdit(e) {
    e.preventDefault();
    const errBox = el('riderEditError');
    errBox.hidden = true;
    const body = {
      name: el('editRiderName').value.trim(),
      phone: el('editRiderPhone').value.trim(),
      fee_rate: parseFloat(el('editRiderFeeRate').value || '0'),
      status: el('editRiderStatus').value,
      active: el('editRiderActive').checked,
      branch_id: el('editRiderBranch').value || undefined,
    };
    const pw = el('editRiderPassword').value;
    if (pw) body.password = pw;
    try {
      await App.api('PATCH', '/api/admin/riders/' + S.editRiderId, body);
      App.closeModal('riderEditModal');
      App.toast('라이더 정보를 저장했습니다.', 'ok');
      await loadRiders();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    }
  }

  /* ---------------- 갱신 & 실시간 ---------------- */
  async function refreshDashboard() {
    await loadOverview();
    if (S.activeTab === 'dashboard') await loadOrders();
  }

  async function refreshCurrent(showToast) {
    try {
      if (S.activeTab === 'dashboard') {
        await loadOverview();
        await loadOrders();
      } else if (S.activeTab === 'stores') {
        await loadStores();
      } else if (S.activeTab === 'riders') {
        await loadRiders();
      } else if (S.activeTab === 'pricing') {
        await loadPricing();
        await loadSettings();
      } else if (S.activeTab === 'summary') {
        await loadDaily();
      } else if (S.activeTab === 'channels') {
        await loadStores();
        await loadIntegrations();
      }
      if (showToast) App.toast('최신 상태로 새로고침했습니다.', 'ok');
    } catch (err) {
      if (showToast) App.toast(err.message, 'error');
    }
  }

  function scheduleSseRefresh() {
    if (S.sseRefreshTimer) return;
    S.sseRefreshTimer = setTimeout(async function () {
      S.sseRefreshTimer = null;
      if (document.visibilityState !== 'visible') return;
      try {
        await loadOverview();
        if (S.activeTab === 'dashboard') await loadOrders();
      } catch (e) { /* silent */ }
    }, 700);
  }

  function openStream() {
    if (S.sse || !window.EventSource) return;
    try {
      S.sse = new EventSource('/api/admin/stream');
      S.sse.onmessage = function () { scheduleSseRefresh(); };
      S.sse.onerror = function () {
        if (S.sse) { S.sse.close(); S.sse = null; }
        setTimeout(function () { if (App.user) openStream(); }, 10000);
      };
    } catch (e) { S.sse = null; }
  }

  function closeStream() {
    if (S.sse) { S.sse.close(); S.sse = null; }
  }

  function startPolling() {
    stopPolling();
    App.pollTimer = setInterval(function () {
      if (document.visibilityState !== 'visible' || S.pollBusy) return;
      S.pollBusy = true;
      loadOverview().then(function () {
        if (S.activeTab === 'dashboard') return loadOrders();
        return null;
      }).catch(function () {}).finally(function () { S.pollBusy = false; });
    }, 10000);
  }
  function stopPolling() {
    if (App.pollTimer) { clearInterval(App.pollTimer); App.pollTimer = null; }
  }

  /* ---------------- 이벤트 ---------------- */
  function bind() {
    // dashboard filters
    el('adminStatusFilter').addEventListener('click', function (e) {
      const chip = e.target.closest('.chip');
      if (!chip) return;
      S.filters.status = chip.dataset.status;
      document.querySelectorAll('#adminStatusFilter .chip').forEach((c) => c.classList.toggle('is-active', c === chip));
      loadOrders().catch((err) => App.toast(err.message, 'error'));
    });
    el('adminChannelFilter').addEventListener('change', function () {
      S.filters.channel = el('adminChannelFilter').value;
      loadOrders().catch((err) => App.toast(err.message, 'error'));
    });
    el('adminStoreFilter').addEventListener('change', function () {
      S.filters.store_id = el('adminStoreFilter').value;
      loadOrders().catch((err) => App.toast(err.message, 'error'));
    });
    el('adminOrderSearch').addEventListener('input', function () {
      clearTimeout(S.searchTimer);
      S.searchTimer = setTimeout(function () {
        S.filters.q = el('adminOrderSearch').value.trim();
        loadOrders().catch((err) => App.toast(err.message, 'error'));
      }, 350);
    });
    el('adminRefreshBtn').addEventListener('click', function () { refreshCurrent(true); });
    el('summaryRefreshBtn').addEventListener('click', function () { loadDaily().then(() => App.toast('새로고침했습니다.', 'ok')).catch((e) => App.toast(e.message, 'error')); });
    el('adminIntegRefreshBtn').addEventListener('click', function () { loadIntegrations().catch((e) => App.toast(e.message, 'error')); });
    el('adminIntegStore').addEventListener('change', function () {
      S.integStoreId = Number(el('adminIntegStore').value) || null;
      loadIntegrations().catch((e) => App.toast(e.message, 'error'));
    });

    el('adminOrders').addEventListener('click', function (e) {
      const assign = e.target.closest('[data-assign]');
      if (assign) { openAssign(assign.dataset.assign); return; }
      const cancel = e.target.closest('[data-cancel]');
      if (cancel) openCancel(cancel.dataset.cancel);
    });
    el('assignConfirmBtn').addEventListener('click', confirmAssign);
    el('cancelConfirmBtn').addEventListener('click', confirmCancel);

    // stores
    el('addStoreBtn').addEventListener('click', openStoreAdd);
    el('storeForm').addEventListener('submit', submitStoreAdd);
    el('storeEditForm').addEventListener('submit', submitStoreEdit);
    el('chargeForm').addEventListener('submit', submitCharge);
    el('storesTable').addEventListener('click', function (e) {
      const charge = e.target.closest('[data-charge]');
      if (charge) { openCharge(charge.dataset.charge); return; }
      const edit = e.target.closest('[data-edit-store]');
      if (edit) openStoreEdit(edit.dataset.editStore);
    });

    // riders
    el('addRiderBtn').addEventListener('click', openRiderAdd);
    el('riderForm').addEventListener('submit', submitRiderAdd);
    el('riderEditForm').addEventListener('submit', submitRiderEdit);
    el('ridersTable').addEventListener('click', function (e) {
      const edit = e.target.closest('[data-edit-rider]');
      if (edit) openRiderEdit(edit.dataset.editRider);
    });

    // branches
    if (el('addBranchBtn')) el('addBranchBtn').addEventListener('click', function () { openBranchModal(null); });
    if (el('branchForm')) el('branchForm').addEventListener('submit', submitBranch);
    if (el('branchesTable')) el('branchesTable').addEventListener('click', function (e) {
      const btn = e.target.closest('[data-edit-branch]');
      if (btn) openBranchModal(btn.dataset.editBranch);
    });
    if (el('adminBranchFilter')) el('adminBranchFilter').addEventListener('change', function () {
      S.filters.branch_id = el('adminBranchFilter').value;
      loadOrders().catch((err) => App.toast(err.message, 'error'));
    });

    // riders approval filter + approve/reject
    if (el('riderApprovalFilter')) el('riderApprovalFilter').addEventListener('click', function (e) {
      const chip = e.target.closest('.chip');
      if (!chip) return;
      S.approvalFilter = chip.dataset.approval;
      document.querySelectorAll('#riderApprovalFilter .chip').forEach((c) => c.classList.toggle('is-active', c === chip));
      loadRiders().catch((err) => App.toast(err.message, 'error'));
    });
    el('ridersTable').addEventListener('click', function (e) {
      const approve = e.target.closest('[data-approve-rider]');
      if (approve) { approveRider(approve.dataset.approveRider); return; }
      const reject = e.target.closest('[data-reject-rider]');
      if (reject) { openReject(reject.dataset.rejectRider); return; }
      const edit = e.target.closest('[data-edit-rider]');
      if (edit) openRiderEdit(edit.dataset.editRider);
    });
    if (el('rejectConfirmBtn')) el('rejectConfirmBtn').addEventListener('click', confirmReject);

    // pricing
    el('pricingSaveBtn').addEventListener('click', savePricing);
    el('pricingResetBtn').addEventListener('click', function () { renderPricing(); App.toast('저장된 값으로 되돌렸습니다.'); });

    document.addEventListener('tabchange', function (e) {
      S.activeTab = e.detail.tab;
      refreshCurrent(false);
    });
    document.addEventListener('ordercreated', function () { scheduleSseRefresh(); });
  }

  window.RoleHooks = {
    onEnter: async function () {
      try {
        await loadBranches();
        await loadStores();
        await loadOverview();
        await loadOrders();
        openStream();
        startPolling();
      } catch (err) { App.toast(err.message, 'error'); }
    },
    onLeave: function () { stopPolling(); closeStream(); },
  };

  S.activeTab = 'dashboard';
  document.addEventListener('DOMContentLoaded', bind);
})();
