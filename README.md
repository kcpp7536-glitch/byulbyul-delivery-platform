# 🛵 별별딜리버리 배달대행 플랫폼 (상점 · 관리자 · 라이더)

별별딜리버리(BYEOLBYEOL DELIVERY)의 배달대행 통합 웹 플랫폼입니다. 하나의 Flask 백엔드(SQLite + REST API + SSE) 위에 역할별 앱 3개가 올라갑니다.

| 앱 | 경로 | 설명 |
|---|---|---|
| 포털 | `/` | 서비스 소개 · 요금 안내 · 앱 바로가기 |
| 상점 | `/store` | 콜 접수, 자사 주문 현황, 예치금·정산, 채널 연동 |
| 관리자 | `/admin` | 전체 콜 실시간 관제, 배차, 상점·라이더·지사·요금·보험 설정, 매출 요약, 채널 연동 |
| 라이더 | `/rider` | 출근/휴식, 대기 콜 수락 → 픽업 → 전달, 운행 내역·정산, 유상운송보험(개인/시간제) |

- **라이브 서비스**: https://byulbyul-delivery.onrender.com (Render Free 플랜, `gunicorn app:app`)
- **저장소**: https://github.com/kcpp7536-glitch/byulbyul-delivery-platform

---

## 1. 데모 계정 (최초 DB 생성 시 자동 생성)

| 역할 | 아이디 | 초기 비밀번호 |
|---|---|---|
| 관리자 | `admin` | `Admin!2345` |
| 상점 | `store1` | `Store!2345` |
| 라이더 | `rider1` | `Rider!2345` (개인 유상운송보험 승인 상태) |

> ⚠️ **초기 비밀번호를 사용 중인 계정에는 로그인 후 상단 경고 배너가 표시됩니다. 실제 영업 전 반드시 비밀번호를 변경하세요.**
> 비밀번호는 영문·숫자·특수문자를 포함한 8자 이상이어야 합니다.

---

## 2. 핵심 기능

### 상점 (`/store`)
- 상점 로그인, 초기 비밀번호 변경
- **+ 콜 접수**: 픽업지/도착지(주소·상세), 고객 연락처, 결제 방식(선불/착불/결제완료), 상품가, 거리(km), 요청사항, **주문 채널**(자체콜/배달의민족/쿠팡이츠/요기요/땡겨요 + 외부 주문번호)
- 배달료 **자동 계산**(관리자 요금 기준) 또는 **수동 입력**, 접수 시 예치금에서 배달료 차감(부족 시 거절)
- 주문 현황 실시간 조회(상태·채널 필터, 6초 폴링), 접수/배차 상태에서 취소(전액 환불)
- 예치금 잔액 · 충전/차감/환불 내역
- **채널 연동 관리**: 4개 플랫폼별 외부 매장 ID, 활성화 토글, 웹훅 URL 복사, 시크릿 키 발급/재발급, 테스트 주문 수신

### 관리자 (`/admin`)
- 전체 콜 실시간 관제(SSE + 10초 폴링): 상태·채널·지사·상점 필터, 검색
- 기사 수동 배차/변경/취소(취소 시 예치금 환불), 상태별 타임라인
- **상점 관리**: 목록, 추가, 수정, 활성/비활성, 예치금 충전, 소속 지사 지정
- **라이더 관리**: 추가/수정, 출근 상태, 수수료율, 지사, **유상운송보험 정보 · 가입증명서 보기/다운로드**, 등록 **승인/반려(사유)**
- **지사 관리**: 지사 개설(지사명·담당 구역·지사장·연락처·상태) 및 수정, 지사별 상점·라이더·진행 콜 수
- **요금 기준**: 기본 배달료(2km 포함 10,000원) · 추가 거리(100m당 100원) · 대기료 · 과적 · 계단 · 지역 외 특별배달 · 기본 수수료율 수정
- **시간제보험 설정**: 콜당 시간제보험료(기본 1,000원), 시간제 가입 즉시 승인(자동 승인, 기본 ON) ON/OFF
- **일별 매출·정산 요약**: 접수/완료/취소, 배달료 매출, 수수료 수입, 시간제보험료 차감, 라이더 실수령액
- **채널 연동 관리**: 상점 선택 후 4개 플랫폼 연동 설정·시크릿·테스트 주문

### 라이더 (`/rider`)
- 로그인 · **라이더 등록 신청**(개인 유상운송보험 / 시간제 유상운송보험)
- 출근/휴식/퇴근 토글, 현재 상태 카드, 시간제보험 ON/OFF 배지 · 콜당 단가
- 배차 대기 콜(거리·배달료·수수료·시간제보험료·예상 실수령·상점·도착지·채널 배지)
- 원터치 **콜 수락 → 픽업 완료 → 전달 완료**
- 운행 내역: 배달료 / 수수료 / 시간제보험료 차감 / 실수령액 항목별 표시
- 수익: 오늘 실수령·최근 7일 일별 정산(배달료 합계·수수료·보험료 차감·실수령액)
- **유상운송보험 설정**: 내 보험 상태, 시간제보험 가입(콜비 차감) 및 ON/OFF

---

## 3. 주문 채널 연동 (배달의민족 · 쿠팡이츠 · 요기요 · 땡겨요)

### 중요 안내 (정직한 한계)
> **실제 배민·쿠팡이츠·요기요·땡겨요의 실시간 주문 자동 수신은 각 플랫폼의 공식 배달대행 제휴 API 계약 및 가맹점 인증 승인 후 웹훅/중계기를 연결해야 동작합니다.**
> 이 플랫폼은 그때 연결할 표준 웹훅 수신 규격(`POST /api/integrations/<channel>/webhook`)과 상점별 연동 설정·시크릿·테스트 주문 흐름을 미리 구현해 둔 것입니다. 플랫폼이 공식 승인 없이 임의로 주문을 가져오지 않습니다.

### 채널 코드
`direct`(자체콜) · `baemin`(배달의민족) · `coupangeats`(쿠팡이츠) · `yogiyo`(요기요) · `ddangyo`(땡겨요)

### 웹훅 규격
```
POST /api/integrations/{channel}/webhook?store={store_id}
Content-Type: application/json
X-API-Key: <발급된 시크릿 키>
또는
X-Signature: sha256=<hex(HMAC-SHA256(요청 본문 원문, 시크릿 키))>
```
```json
{
  "event": "order.created",
  "external_order_id": "BAEMIN-20261230-0001",
  "merchant_ext_id": "BAEMIN-STORE-001",
  "pickup_address": "서울 서대문구 북아현로 87",
  "pickup_detail": "별별분식 1층",
  "dropoff_address": "서울 마포구 월드컵북로 400",
  "dropoff_detail": "101동 1503호",
  "customer_phone": "010-1234-5678",
  "payment_method": "prepaid",
  "product_price": 18000,
  "distance_km": 2.4,
  "request_note": "문 앞에 두고 벨 눌러주세요"
}
```
- 인증: `X-API-Key`(시크릿 키, SHA-256 해시 비교) 또는 `X-Signature`(본문 원문에 대한 HMAC-SHA256, `sha256=` 접두 허용). 둘 다 실패 시 401.
- 상점 식별: 쿼리 `?store={store_id}` 또는 본문 `merchant_ext_id`.
- 중복 방지: `(store_id, channel, external_order_id)` 유니크 — 같은 주문이 다시 오면 `200 {"duplicate": true, "order_id": ...}`.
- `delivery_fee`를 보내면 수동 배달료, 없으면 `distance_km` 기준 자동 계산. 일반 주문은 상점 예치금에서 배달료 차감(부족 시 409).
- `is_test: true`인 주문은 예치금이 차감되지 않고 요청사항에 `[연동 테스트]`가 붙습니다(관리자/라이더 화면에 `테스트` 배지).
- 시크릿 키는 암호화(애플리케이션 키 기반) 후 저장하며 목록 API에는 끝 4자리만 노출합니다. 재발급 시 이전 키는 즉시 무효화됩니다.
- 상점·관리자 화면의 **"테스트 주문 수신"** 버튼은 실제로 공개 웹훅 URL로 HTTP 요청(X-API-Key + X-Signature 동시 전송)을 보내 전체 흐름을 검증합니다.

---

## 4. 지사 · 라이더 등록 · 유상운송보험

### 지사 (branches)
- 기본 지사 **본사(서대문구)** 1개가 DB 초기화 시 생성됩니다.
- 관리자 `/admin → 지사 관리`에서 지사 개설/수정. 상점·라이더·주문에 `branch_id`가 연결되며, 관제 화면에서 지사별 필터가 가능합니다.

### 라이더 등록 신청 (`/rider → 라이더 등록 신청`)
`POST /api/rider/register` (multipart/form-data)

| 항목 | 설명 |
|---|---|
| `insurance_type` | `personal`(개인 유상운송보험) 또는 `hourly`(시간제 유상운송보험) |
| 기본 정보 | 아이디, 비밀번호(영문+숫자+특수문자 8자+), 이름, 연락처, 소속 지사(`branch_id`) |

**① 개인 유상운송보험 (`personal`)**
- 보험사명, 증권번호, 보험 만료일(오늘 이후), **유상운송보험 가입증명서 파일 필수**
- 파일: PNG · JPG · WEBP · PDF, **최대 5MB**, 확장자와 매직바이트(실제 파일 형식)를 모두 검증. 누락·형식 오류·위장 확장자는 **400 거부**.
- 등록 직후 `approval_status = pending` → 관리자 승인 후 출근·콜 수락 가능. 반려 시 사유가 라이더 화면에 표시됩니다.
- 보험사 선택 목록: **배달서비스공제조합(기본)**, DB손해보험, 현대해상, KB손해보험, 삼성화재, 한화손해보험, 기타 직접입력 (`GET /api/insurance-companies`).

**② 시간제 유상운송보험 (`hourly`)**
- 차량(이륜차) 번호판, 운전면허 보유·본인 확인 체크, 시간제보험 약관·콜비 차감 동의 체크 (증명서 파일 불필요)
- 관리자 설정 `hourly_auto_approve`(기본 **ON**)이면 신청 **즉시 `approved` + `hourly_insurance_active = 1`로 바로 운행 가능**
- OFF이면 `pending`으로 접수되어 관리자 승인 후 시간제보험 활성화
- 라이더 로그인 후 **보험 설정** 탭(또는 승인 대기 화면)에서도 시간제보험 가입 신청·ON/OFF 전환이 가능합니다.

> ⚠️ **시간제 유상운송보험 안내**: 실제 법적 보장을 위해서는 **보험사 제휴 API 연동이 필요**하며, 현재는 플랫폼 내 **시간제보험 적용·콜비 차감 정산 모드**로 동작합니다. 실제 영업 전에는 보험사(예: 배달서비스공제조합 등)와 정식 계약·연동을 확인하세요.

### 승인 · 증명서 관리 (관리자)
- `GET /api/admin/riders?approval=pending|approved|rejected` — 승인 대기 우선 정렬
- `POST /api/admin/riders/<id>/approve` — 등록 승인(시간제는 승인 시 시간제보험 활성화)
- `POST /api/admin/riders/<id>/reject` `{ "reason": "..." }` — 반려(사유 필수, 진행 중 콜 있으면 409)
- `GET /api/admin/riders/<id>/insurance-doc` (보기), `?download=1` (다운로드) — **관리자 세션 필수**, 저장 경로는 basename + realpath 검사로 경로 탈출 차단
- `pending` / `rejected` 라이더는 로그인 후 대기/반려 안내 화면만 보이며, **출근 전환 · 대기 콜 조회 · 콜 수락 API가 서버에서 403 차단**됩니다.

---

## 5. 정산 구조 (배달료 · 수수료 · 시간제보험료 · 실수령액)

콜 전달 완료 시점에 서버가 스냅샷으로 계산합니다.

```
commission_fee     = round(배달료 × 수수료율 / 100)          # 회사 수수료
rider_payout       = 배달료 − commission_fee                 # 보험료 차감 전 정산액
insurance_deduction = 시간제보험 ON ? min(rider_payout, hourly_insurance_fee_per_call) : 0
rider_net_payout   = rider_payout − insurance_deduction      # 라이더 실수령액
company_fee        = commission_fee + insurance_deduction    # 회사 수취 합계
```
- `orders` 테이블에 `commission_fee`, `insurance_deduction`, `rider_net_payout` 컬럼으로 저장됩니다.
- 예시: 배달료 11,000원 · 수수료율 20% · 시간제보험 ON(콜당 1,000원)
  → 수수료 2,200 / 보험료 차감 1,000 / **실수령 7,800원**
- 개인 유상운송보험 라이더는 `insurance_deduction = 0`.
- 라이더 수익·내역 화면과 관리자 매출 요약·주문 목록 모두 **배달료 / 수수료 / 시간제보험료 차감 / 실수령액**을 항목별로 표시합니다.

---

## 6. 요금 기준 (기본값 · 관리자 수정 가능)

| 항목 | 기본값 | 설명 |
|---|---|---|
| 기본 배달료 `base_fee` | 10,000원 | 기본 거리(2km) 및 출발비 포함 |
| 기본 거리 `base_distance_km` | 2km | 기본 배달료 포함 거리 |
| 추가 거리 `extra_per_100m` | 100원 / 100m | 기본 거리 초과 시 (100m 단위 올림) |
| 대기료 `waiting_per_10min` | 3,000원 / 10분 | 전달지 도착 후 |
| 과적 할증 `heavy_surcharge` | 10,000원 | 10kg 이상 또는 가로·세로·높이 10cm 이상 |
| 계단 할증 `stair_per_floor` | 15,000원 / 층 | 엘리베이터 없는 5층 이상 각 층 |
| 지역 외 특별배달 `out_of_area_surcharge` | 5,000원 | 기본 지역(용산·마포·서대문·중구) 외 수도권 |
| 기본 수수료율 `default_fee_rate` | 20% | 신규 라이더 기본 수수료율 |

### 설정 (`settings` 테이블 · `/admin → 요금 기준`)

| 키 | 기본값 | 설명 |
|---|---|---|
| `hourly_insurance_fee_per_call` | 1000 | 시간제보험 ON 라이더 콜 완료 시 차감액(원/콜) |
| `hourly_auto_approve` | 1 (ON) | 시간제보험 가입 즉시 승인·적용 여부 |

`GET/PUT /api/admin/settings`

---

## 7. 보안

- **비밀번호**: `werkzeug.security` `scrypt` 단방향 해시. 변경 시 현재 비밀번호 확인 + 복잡도 검증
- **세션**: HMAC-SHA256 서명 쿠키(`HttpOnly`, `SameSite=Lax`, HTTPS에서 `Secure`), 12시간 만료, 로그아웃 시 삭제
- **RBAC**: `@require_role` 데코레이터 — 상점은 자사 주문만, 라이더는 본인 배정 콜만 상태 변경, 관리자만 전체 관제·계정·요금·설정·증명서 접근
- **CSRF/Origin**: 상태 변경 API는 동일 Origin/Referer 필수 + 세션별 `X-CSRF-Token` 헤더 검증(로그인·라이더 등록 제외, 웹훅은 API 키/서명으로 별도 인증)
- **로그인 rate limit**: IP+계정 10분 5회 실패 또는 IP 10분 30회 실패 시 429, 등록 신청 IP당 시간당 20회 제한
- **입력 검증**: 모든 입력 길이·형식·범위 검증, SQLite 파라미터 바인딩 쿼리, `BEGIN IMMEDIATE` 트랜잭션(콜 수락 동시성 보호)
- **업로드 검증**: 확장자 화이트리스트 + 매직바이트 일치 + 5MB 상한 + 무작위 저장 파일명. 보관 경로는 `realpath` 검사로 경로 탈출 방지, 조회는 관리자 전용
- **보안 헤더**: `Content-Security-Policy`(script-src 'self', frame-ancestors 'none' 등), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, HTTPS에서 `Strict-Transport-Security`
- **비밀값**: 세션 서명 키는 DB `meta`에 무작위 생성, CHANNEL 시크릿은 애플리케이션 키로 암호화 저장 + SHA-256 해시 — 저장소·코드에 어떤 개인키/비밀값도 없음

---

## 8. 3개 앱 PWA 구성

| 항목 | 상점 | 관리자 | 라이더 |
|---|---|---|---|
| 매니페스트 | `/store/manifest.json` | `/admin/manifest.json` | `/rider/manifest.json` |
| start_url / scope | `/store` | `/admin` | `/rider` |
| name | 별별딜리버리 상점 | 별별딜리버리 관리자 | 별별딜리버리 라이더 |
| 서비스워커 | `/store/sw.js` | `/admin/sw.js` | `/rider/sw.js` |
| 개인정보처리방침 | `/store/privacy` | `/admin/privacy` | `/rider/privacy` |

- 아이콘: `static/icons/{store,admin,rider}-{192,512}.png` (브랜드 로고 기반, 다크 + 골드/민트/스카이 포인트)
- 서비스워커: 앱 셸·정적 자산 캐시(오프라인 시 셸 표시), `/api/*`는 항상 네트워크
- 개인정보처리방침에 상호 `별별딜리버리`, 사업자등록번호 `120-26-01787`, 대표자 `전현철`, 연락처 `kcpp7536@gmail.com` / `010-7536-5943`, 주소 `서울특별시 서대문구 북아현로 87, 301호` 기재
- Google Play용 서명된 `.aab` 3종(PWABuilder 생성): 상점 `kr.byulbyul.store`, 관리자 `kr.byulbyul.admin`, 라이더 `kr.byulbyul.rider`
- `GET /.well-known/assetlinks.json` — 세 패키지의 업로드 키 인증서 SHA-256 지문을 담은 Digital Asset Links 파일(`application/json`, `Cache-Control: no-cache`). Play App Signing 도입 후에는 Play Console의 앱 서명 키 지문도 함께 추가해야 합니다.

---

## 9. API 요약

### 인증
| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/auth/login` | `{role, username, password}` 로그인(세션 쿠키) |
| POST | `/api/auth/logout` | 로그아웃 |
| GET | `/api/auth/me` | 현재 사용자 + CSRF 토큰 |
| POST | `/api/auth/change-password` | `{current_password, new_password}` |
| GET | `/api/pricing` · `/api/branches` · `/api/insurance-companies` | 공개 기준 정보 |

### 상점
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/store/summary` | 예치금·상태별 건수·오늘 요약·요금 |
| GET/POST | `/api/store/orders` | 주문 목록(필터)/콜 접수 |
| POST | `/api/store/orders/<id>/cancel` | 접수·배차 상태 콜 취소(환불) |
| GET | `/api/store/transactions` | 예치금 거래 내역 |
| GET | `/api/store/integrations` | 채널 연동 목록 |
| PUT | `/api/store/integrations/<channel>` | 매장 ID·활성화 |
| POST | `/api/store/integrations/<channel>/rotate-secret` | 시크릿 발급/재발급(1회 표시) |
| POST | `/api/store/integrations/<channel>/test` | 테스트 주문 수신 |

### 라이더
| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/rider/register` | 라이더 등록 신청(multipart, 개인/시간제) |
| GET | `/api/rider/me` | 내 정보·보험 상태·오늘 정산(수수료/보험 차감 포함)·설정 |
| POST | `/api/rider/status` | `{status: available|rest|offline}` 출근/휴식/퇴근 |
| GET | `/api/rider/available` | 배차 대기 콜(예상 실수령 포함) |
| GET | `/api/rider/orders` | 내 운행 내역 |
| POST | `/api/rider/orders/<id>/accept` · `/pickup` · `/deliver` | 수락 → 픽업 → 전달(정산 계산) |
| GET | `/api/rider/earnings?days=7` | 일별 정산(배달료·수수료·보험 차감·실수령) |
| POST | `/api/rider/insurance/hourly` | 시간제보험 가입(번호판·면허확인·약관동의) |
| POST | `/api/rider/insurance/hourly/toggle` | `{active}` 시간제보험 ON/OFF |

### 관리자
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/admin/overview` | 관제 통계·오늘 매출·일별 요약 |
| GET | `/api/admin/orders` | 전체 콜(`status`, `channel`, `store_id`, `rider_id`, `branch_id`, `q`) |
| POST | `/api/admin/orders/<id>/assign` · `/cancel` | 배차/변경, 취소(환불) |
| GET | `/api/admin/stream` | SSE 실시간 이벤트 |
| GET/POST/PATCH | `/api/admin/stores[/<id>]` · `POST .../charge` | 상점 관리 |
| GET/POST/PATCH | `/api/admin/riders[/<id>]` | 라이더 관리 |
| POST | `/api/admin/riders/<id>/approve` · `/reject` | 등록 승인/반려 |
| GET | `/api/admin/riders/<id>/insurance-doc[?download=1]` | 가입증명서 보기/다운로드 |
| GET/POST/PATCH | `/api/admin/branches[/<id>]` | 지사 관리 |
| GET/PUT | `/api/admin/pricing` | 요금 기준 |
| GET/PUT | `/api/admin/settings` | 시간제보험 설정 |
| GET | `/api/admin/summary/daily?days=7` | 일별 매출·정산 요약 |
| GET/PUT | `/api/admin/stores/<id>/integrations[/<channel>]` | 채널 연동 관리(+ `/rotate-secret`, `/test`) |

### 웹훅 (외부 연동)
| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/integrations/<channel>/webhook` | 채널 주문 수신(`X-API-Key` 또는 `X-Signature`) |

---

## 10. 로컬 실행 · 배포

```bash
cd exports/byulbyul-delivery-platform
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 app.py            # http://127.0.0.1:5000
# 또는
gunicorn --workers 1 --threads 8 --timeout 120 app:app
```

### 환경변수
| 변수 | 기본값 | 설명 |
|---|---|---|
| `BBDL_DB_PATH` | `./data/platform.db` | SQLite 파일 경로 |
| `BBDL_UPLOAD_DIR` | `./data/uploads` | 유상운송보험 가입증명서 저장 디렉터리 |
| `PORT` | `5000` | `python3 app.py` 실행 포트 |

### Render 배포
- 플랜: Free ($0/month), Start Command: `gunicorn --workers 1 --threads 8 --timeout 120 app:app` (SSE 동시 연결을 위해 threads 사용)
- Build Command: `pip install -r requirements.txt`

### ⚠️ 상용 영업 전 꼭 확인하세요
1. **영구 데이터베이스**: Render 무료 인스턴스의 파일 시스템은 임시(ephemeral)입니다. 재배포·재시작 시 SQLite DB와 업로드된 가입증명서가 사라질 수 있으므로, 실제 상용 영업 전에는 **외부 영구 DB(PostgreSQL 등)와 오브젝트 스토리지**로 전환하세요.
2. **초기 비밀번호 변경**: 데모 계정의 초기 비밀번호를 반드시 변경하세요.
3. **4대 플랫폼 연동**: 배민·쿠팡이츠·요기요·땡겨요의 실시간 자동 수신은 각 플랫폼의 공식 배달대행 제휴 API 계약·가맹점 인증 승인 후 웹훅/중계기를 연결해야 동작합니다.
4. **시간제 유상운송보험**: 실제 법적 보장을 위해서는 보험사 제휴 API 연동이 필요하며, 현재는 플랫폼 내 시간제보험 적용·콜비 차감 정산 모드로 동작합니다.

---

## 11. 프로젝트 구조

```
exports/byulbyul-delivery-platform/
├── app.py                       # Flask 백엔드 (SQLite, REST API, SSE, 웹훅, 업로드)
├── requirements.txt
├── README.md
├── templates/
│   ├── base.html / portal.html
│   ├── store.html / admin.html / rider.html
│   ├── privacy.html
│   └── partials/_pwd_modal.html
└── static/
    ├── css/app.css              # 다크/차콜 + 골드/민트/스카이 디자인 시스템
    ├── js/common.js / store.js / admin.js / rider.js
    ├── sw/store-sw.js / admin-sw.js / rider-sw.js
    ├── icons/*-192.png, *-512.png, favicon.ico
    └── img/logo.png, logo-200.png
```
