# -*- coding: utf-8 -*-
"""
별별딜리버리 배달대행 플랫폼 (상점 · 관리자 · 라이더)
Flask + SQLite + REST API + SSE
"""
import base64
import hashlib
import hmac
import json
import math
import os
import queue
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlparse
import urllib.request
import urllib.error

from flask import (Flask, Response, g, jsonify, make_response, render_template,
                   request, send_file, send_from_directory)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KST = timezone(timedelta(hours=9))

DB_PATH = os.environ.get("BBDL_DB_PATH", os.path.join(BASE_DIR, "data", "platform.db"))
UPLOAD_DIR = os.environ.get("BBDL_UPLOAD_DIR", os.path.join(BASE_DIR, "data", "uploads"))
MAX_INSURANCE_BYTES = 5 * 1024 * 1024
INSURANCE_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "pdf": "application/pdf",
}
COOKIE_NAME = "bbdl_session"
COOKIE_MAX_AGE = 12 * 3600
LOGIN_WINDOW_SEC = 600
LOGIN_MAX_FAIL_PER_ACCOUNT = 5
LOGIN_MAX_FAIL_PER_IP = 30

ROLE_LABELS = {"store": "상점", "admin": "관리자", "rider": "라이더"}

STATUS_LABELS = {
    "received": "접수 대기",
    "assigned": "배차 완료",
    "picked_up": "픽업 완료 · 운행 중",
    "delivered": "전달 완료",
    "cancelled": "취소",
}

PAYMENT_LABELS = {"prepaid": "선불", "collect": "착불", "paid": "결제 완료"}

# 배달 채널 (주문 유입 경로)
CHANNEL_LABELS = {
    "direct": "자체콜",
    "baemin": "배달의민족",
    "coupangeats": "쿠팡이츠",
    "yogiyo": "요기요",
    "ddangyo": "땡겨요",
}
CHANNELS = tuple(CHANNEL_LABELS.keys())
EXTERNAL_CHANNELS = ("baemin", "coupangeats", "yogiyo", "ddangyo")
CHANNEL_SHORT = {"direct": "자체", "baemin": "배민", "coupangeats": "쿠팡이츠",
                 "yogiyo": "요기요", "ddangyo": "땡겨요"}

RIDER_STATUS_LABELS = {
    "offline": "미출근",
    "available": "배차 대기",
    "rest": "휴식 중",
    "busy": "운행 중",
}

APPROVAL_LABELS = {"pending": "승인 대기", "approved": "승인됨", "rejected": "반려됨"}
BRANCH_STATUS_LABELS = {"active": "운영 중", "paused": "운영 중지"}
INSURANCE_TYPE_LABELS = {"personal": "개인 유상운송보험", "hourly": "시간제 유상운송보험"}
INSURANCE_COMPANIES = [
    "배달서비스공제조합",
    "DB손해보험",
    "현대해상",
    "KB손해보험",
    "삼성화재",
    "한화손해보험",
]
INSURANCE_COMPANY_CUSTOM = "기타 직접입력"
DEFAULT_HOURLY_INSURER = "배달서비스공제조합"
DEFAULT_SETTINGS = {
    "hourly_insurance_fee_per_call": "1000",
    "hourly_auto_approve": "1",
}

BUSINESS = {
    "name": "별별딜리버리",
    "name_en": "BYEOLBYEOL DELIVERY",
    "ceo": "전현철",
    "biz_no": "120-26-01787",
    "phone": "010-7536-5943",
    "email": "kcpp7536@gmail.com",
    "address": "서울특별시 서대문구 북아현로 87, 301호",
    "areas": "서울 용산구 · 마포구 · 서대문구 · 중구 (그 외 수도권 특별배달 +5,000원)",
    "hours": "화~토 11:00~20:00 (매주 일·월 휴무)",
    "opened": "2024-05-09",
}

DEFAULT_PRICING = [
    ("base_fee", "기본 배달료", 10000, "원", "기본 거리(2km) 및 출발비 포함", 1, 1),
    ("base_distance_km", "기본 거리", 2, "km", "기본 배달료에 포함되는 거리", 1, 2),
    ("extra_per_100m", "추가 거리 요금", 100, "원 / 100m", "기본 거리 초과 시 100m마다 추가", 1, 3),
    ("waiting_per_10min", "대기료", 3000, "원 / 10분", "전달지 도착 후 대기 시간 10분당", 1, 4),
    ("heavy_surcharge", "과적 할증", 10000, "원", "10kg 이상 또는 가로·세로·높이 10cm 이상", 1, 5),
    ("stair_per_floor", "계단 할증", 15000, "원 / 층", "엘리베이터 없는 5층 이상 건물의 각 층", 1, 6),
    ("out_of_area_surcharge", "지역 외 특별배달", 5000, "원", "기본 지역(용산·마포·서대문·중구) 외 수도권", 1, 7),
    ("default_fee_rate", "라이더 기본 수수료율", 20, "%", "배달료 중 회사가 수취하는 비율 (신규 라이더 기본값)", 1, 8),
]

PRICING_RANGES = {
    "base_fee": (0, 100000),
    "base_distance_km": (0.5, 20),
    "extra_per_100m": (0, 10000),
    "waiting_per_10min": (0, 100000),
    "heavy_surcharge": (0, 100000),
    "stair_per_floor": (0, 100000),
    "out_of_area_surcharge": (0, 100000),
    "default_fee_rate": (0, 50),
}

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["JSON_AS_ASCII"] = False
app.json.ensure_ascii = False
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
_db_lock = threading.RLock()


def now_kst():
    return datetime.now(KST)


def fmt_dt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def now_str():
    return fmt_dt(now_kst())


def today_str():
    return now_kst().strftime("%Y-%m-%d")


def get_db():
    if "db" not in g:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None,
                               check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 15000")
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(exc):
    conn = g.pop("db", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


@contextmanager
def tx(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


SCHEMA = """
CREATE TABLE IF NOT EXISTS stores(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  name TEXT NOT NULL,
  owner_name TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  address TEXT NOT NULL DEFAULT '',
  balance INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1,
  must_change_password INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  branch_id INTEGER
);
CREATE TABLE IF NOT EXISTS riders(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  name TEXT NOT NULL,
  phone TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'offline',
  fee_rate REAL NOT NULL DEFAULT 20,
  active INTEGER NOT NULL DEFAULT 1,
  must_change_password INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  branch_id INTEGER,
  approval_status TEXT NOT NULL DEFAULT 'approved',
  rejection_reason TEXT NOT NULL DEFAULT '',
  insurance_company TEXT NOT NULL DEFAULT '',
  insurance_policy_no TEXT NOT NULL DEFAULT '',
  insurance_expiry TEXT NOT NULL DEFAULT '',
  insurance_doc_path TEXT NOT NULL DEFAULT '',
  insurance_doc_mime TEXT NOT NULL DEFAULT '',
  insurance_doc_name TEXT NOT NULL DEFAULT '',
  insurance_uploaded_at TEXT NOT NULL DEFAULT '',
  insurance_type TEXT NOT NULL DEFAULT 'personal',
  hourly_insurance_active INTEGER NOT NULL DEFAULT 0,
  vehicle_plate TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS branches(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  region TEXT NOT NULL DEFAULT '',
  manager_name TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'active',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admins(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  name TEXT NOT NULL,
  must_change_password INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  store_id INTEGER NOT NULL REFERENCES stores(id),
  pickup_address TEXT NOT NULL,
  pickup_detail TEXT NOT NULL DEFAULT '',
  dropoff_address TEXT NOT NULL,
  dropoff_detail TEXT NOT NULL DEFAULT '',
  customer_phone TEXT NOT NULL,
  payment_method TEXT NOT NULL,
  product_price INTEGER NOT NULL DEFAULT 0,
  distance_km REAL,
  fee_mode TEXT NOT NULL DEFAULT 'auto',
  delivery_fee INTEGER NOT NULL,
  request_note TEXT NOT NULL DEFAULT '',
  channel TEXT NOT NULL DEFAULT 'direct',
  external_order_id TEXT NOT NULL DEFAULT '',
  is_test INTEGER NOT NULL DEFAULT 0,
  branch_id INTEGER,
  status TEXT NOT NULL DEFAULT 'received',
  rider_id INTEGER REFERENCES riders(id),
  rider_fee_rate REAL,
  rider_payout INTEGER,
  commission_fee INTEGER,
  insurance_deduction INTEGER,
  rider_net_payout INTEGER,
  company_fee INTEGER,
  created_at TEXT NOT NULL,
  assigned_at TEXT,
  picked_up_at TEXT,
  delivered_at TEXT,
  cancelled_at TEXT,
  cancel_reason TEXT NOT NULL DEFAULT '',
  cancelled_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_orders_store ON orders(store_id, id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_rider ON orders(rider_id);
CREATE TABLE IF NOT EXISTS channel_integrations(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  store_id INTEGER NOT NULL REFERENCES stores(id),
  channel TEXT NOT NULL,
  merchant_ext_id TEXT NOT NULL DEFAULT '',
  webhook_secret_hash TEXT NOT NULL DEFAULT '',
  webhook_secret_enc TEXT NOT NULL DEFAULT '',
  webhook_secret_last4 TEXT NOT NULL DEFAULT '',
  enabled INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(store_id, channel)
);
CREATE TABLE IF NOT EXISTS transactions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  store_id INTEGER NOT NULL REFERENCES stores(id),
  order_id INTEGER,
  type TEXT NOT NULL,
  amount INTEGER NOT NULL,
  balance_after INTEGER NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_store ON transactions(store_id, id);
CREATE TABLE IF NOT EXISTS pricing(
  key TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  value REAL NOT NULL,
  unit TEXT NOT NULL,
  description TEXT NOT NULL,
  editable INTEGER NOT NULL DEFAULT 1,
  sort INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS login_attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ip TEXT NOT NULL,
  username TEXT NOT NULL,
  role TEXT NOT NULL,
  at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_at ON login_attempts(at);
CREATE TABLE IF NOT EXISTS register_attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ip TEXT NOT NULL,
  at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS settings(
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS meta(
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

DEMO_ACCOUNTS = {
    "admin": {"username": "admin", "password": "Admin!2345", "name": "관리자"},
    "store": {"username": "store1", "password": "Store!2345", "name": "별별분식 (데모)"},
    "rider": {"username": "rider1", "password": "Rider!2345", "name": "김별별"},
}


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        # lightweight migrations for databases created before newer columns existed
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(orders)").fetchall()}
        if "channel" not in cols:
            conn.execute("ALTER TABLE orders ADD COLUMN channel TEXT NOT NULL DEFAULT 'direct'")
        if "external_order_id" not in cols:
            conn.execute("ALTER TABLE orders ADD COLUMN external_order_id TEXT NOT NULL DEFAULT ''")
        if "is_test" not in cols:
            conn.execute("ALTER TABLE orders ADD COLUMN is_test INTEGER NOT NULL DEFAULT 0")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_channel ON orders(channel)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_external"
                     " ON orders(store_id, channel, external_order_id) WHERE external_order_id != ''")
        ts = now_str()
        # branch seed + migrations (branches, insurance/approval columns)
        if conn.execute("SELECT COUNT(*) AS c FROM branches").fetchone()["c"] == 0:
            conn.execute(
                "INSERT INTO branches(name,region,manager_name,phone,status,created_at) VALUES(?,?,?,?,?,?)",
                ("본사(서대문구)", "서울 서대문구 · 마포구 · 용산구 · 중구", "전현철", "010-7536-5943",
                 "active", ts))
        default_branch = conn.execute("SELECT id FROM branches ORDER BY id ASC LIMIT 1").fetchone()["id"]
        for table, coldefs in (
            ("stores", [("branch_id", "INTEGER")]),
            ("orders", [("branch_id", "INTEGER")]),
            ("riders", [
                ("branch_id", "INTEGER"),
                ("approval_status", "TEXT NOT NULL DEFAULT 'approved'"),
                ("rejection_reason", "TEXT NOT NULL DEFAULT ''"),
                ("insurance_company", "TEXT NOT NULL DEFAULT ''"),
                ("insurance_policy_no", "TEXT NOT NULL DEFAULT ''"),
                ("insurance_expiry", "TEXT NOT NULL DEFAULT ''"),
                ("insurance_doc_path", "TEXT NOT NULL DEFAULT ''"),
                ("insurance_doc_mime", "TEXT NOT NULL DEFAULT ''"),
                ("insurance_doc_name", "TEXT NOT NULL DEFAULT ''"),
                ("insurance_uploaded_at", "TEXT NOT NULL DEFAULT ''"),
                ("insurance_type", "TEXT NOT NULL DEFAULT 'personal'"),
                ("hourly_insurance_active", "INTEGER NOT NULL DEFAULT 0"),
                ("vehicle_plate", "TEXT NOT NULL DEFAULT ''"),
            ]),
        ):
            have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for col, ddl in coldefs:
                if col not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
        have_orders = {r["name"] for r in conn.execute("PRAGMA table_info(orders)").fetchall()}
        for col in ("commission_fee", "insurance_deduction", "rider_net_payout"):
            if col not in have_orders:
                conn.execute(f"ALTER TABLE orders ADD COLUMN {col} INTEGER")
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings(key,value,updated_at) VALUES(?,?,?)",
                         (key, value, ts))
        conn.execute("UPDATE stores SET branch_id=? WHERE branch_id IS NULL", (default_branch,))
        conn.execute("UPDATE riders SET branch_id=? WHERE branch_id IS NULL", (default_branch,))
        conn.execute("UPDATE orders SET branch_id=(SELECT branch_id FROM stores WHERE stores.id=orders.store_id) WHERE branch_id IS NULL")
        # pricing
        for key, label, value, unit, desc, editable, sort in DEFAULT_PRICING:
            conn.execute(
                "INSERT OR IGNORE INTO pricing(key,label,value,unit,description,editable,sort) VALUES(?,?,?,?,?,?,?)",
                (key, label, value, unit, desc, editable, sort),
            )
        # secret key
        row = conn.execute("SELECT value FROM meta WHERE key='secret_key'").fetchone()
        if not row:
            conn.execute("INSERT INTO meta(key,value) VALUES('secret_key',?)",
                         (secrets.token_hex(32),))
        # demo accounts only when the DB is brand new
        fresh = conn.execute("SELECT COUNT(*) AS c FROM admins").fetchone()["c"] == 0 and \
                conn.execute("SELECT COUNT(*) AS c FROM stores").fetchone()["c"] == 0 and \
                conn.execute("SELECT COUNT(*) AS c FROM riders").fetchone()["c"] == 0
        if fresh:
            a = DEMO_ACCOUNTS["admin"]
            conn.execute(
                "INSERT INTO admins(username,password_hash,name,must_change_password,created_at) VALUES(?,?,?,1,?)",
                (a["username"], generate_password_hash(a["password"], method="scrypt"),
                 a["name"], ts),
            )
            s = DEMO_ACCOUNTS["store"]
            conn.execute(
                "INSERT INTO stores(username,password_hash,name,owner_name,phone,address,balance,active,must_change_password,created_at,branch_id)"
                " VALUES(?,?,?,?,?,?,?,1,1,?,?)",
                (s["username"], generate_password_hash(s["password"], method="scrypt"),
                 s["name"], "전현철", "010-7536-5943", "서울특별시 서대문구 북아현로 87", 500000, ts, default_branch),
            )
            sid = conn.execute("SELECT id FROM stores WHERE username=?", (s["username"],)).fetchone()["id"]
            conn.execute(
                "INSERT INTO transactions(store_id,order_id,type,amount,balance_after,note,created_at)"
                " VALUES(?,NULL,'charge',500000,500000,'데모 운영 예치금 충전',?)",
                (sid, ts),
            )
            r = DEMO_ACCOUNTS["rider"]
            conn.execute(
                "INSERT INTO riders(username,password_hash,name,phone,status,fee_rate,active,must_change_password,created_at,"
                " branch_id,approval_status,rejection_reason,insurance_company,insurance_policy_no,insurance_expiry,insurance_uploaded_at)"
                " VALUES(?,?,?,?,'offline',20,1,1,?,?,'approved','','배달서비스공제조합','DEMO-POLICY-0001','2027-12-31',?)",
                (r["username"], generate_password_hash(r["password"], method="scrypt"),
                 r["name"], "010-0000-0000", ts, default_branch, ts),
            )
    finally:
        conn.close()


def get_secret_key():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    try:
        row = conn.execute("SELECT value FROM meta WHERE key='secret_key'").fetchone()
        if row:
            return str(row[0]).encode("utf-8")
    finally:
        conn.close()
    return secrets.token_hex(32).encode("utf-8")


init_db()
SECRET_KEY = get_secret_key()

# ---------------------------------------------------------------------------
# Events (SSE)
# ---------------------------------------------------------------------------
_subs = set()
_subs_lock = threading.Lock()


def publish(event="update"):
    payload = json.dumps({"event": event, "at": now_str()})
    with _subs_lock:
        subs = list(_subs)
    for q in subs:
        try:
            q.put_nowait(payload)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Session / auth helpers
# ---------------------------------------------------------------------------
def _b64e(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


def _b64d(raw):
    return base64.urlsafe_b64decode(raw + b"=" * (-len(raw) % 4))


def sign_session(payload):
    raw = _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(SECRET_KEY, raw, hashlib.sha256).digest()
    return (raw + b"." + _b64e(sig)).decode("ascii")


def read_session():
    token = request.cookies.get(COOKIE_NAME)
    if not token or "." not in token:
        return None
    raw, sig = token.encode("ascii", "ignore").split(b".", 1)
    expected = _b64e(hmac.new(SECRET_KEY, raw, hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(_b64d(raw))
    except Exception:
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return payload


def set_session_cookie(resp, payload):
    token = sign_session(payload)
    secure = request.is_secure or os.environ.get("RENDER") == "true" or \
        request.headers.get("X-Forwarded-Proto") == "https"
    resp.set_cookie(COOKIE_NAME, token, max_age=COOKIE_MAX_AGE, httponly=True,
                    samesite="Lax", secure=bool(secure), path="/")
    return resp


def clear_session_cookie(resp):
    resp.delete_cookie(COOKIE_NAME, path="/")


def make_session(role, uid, username):
    now = int(time.time())
    return {"role": role, "uid": uid, "username": username, "csrf": secrets.token_urlsafe(24),
            "iat": now, "exp": now + COOKIE_MAX_AGE}


ROLE_TABLES = {"store": "stores", "admin": "admins", "rider": "riders"}


def load_user(role, uid):
    table = ROLE_TABLES.get(role)
    if not table:
        return None
    row = get_db().execute(f"SELECT * FROM {table} WHERE id=?", (uid,)).fetchone()
    return row


def public_user(role, row):
    if role == "store":
        return {"id": row["id"], "role": "store", "username": row["username"], "name": row["name"],
                "owner_name": row["owner_name"], "phone": row["phone"], "address": row["address"],
                "balance": row["balance"], "active": bool(row["active"]),
                "must_change_password": bool(row["must_change_password"])}
    if role == "admin":
        return {"id": row["id"], "role": "admin", "username": row["username"], "name": row["name"],
                "must_change_password": bool(row["must_change_password"])}
    branch_name = ""
    if row["branch_id"]:
        br = get_db().execute("SELECT name FROM branches WHERE id=?", (row["branch_id"],)).fetchone()
        branch_name = br["name"] if br else ""
    return {"id": row["id"], "role": "rider", "username": row["username"], "name": row["name"],
            "phone": row["phone"], "status": row["status"], "fee_rate": row["fee_rate"],
            "active": bool(row["active"]), "branch_id": row["branch_id"], "branch_name": branch_name,
            "approval_status": row["approval_status"],
            "approval_label": APPROVAL_LABELS.get(row["approval_status"], row["approval_status"]),
            "rejection_reason": row["rejection_reason"],
            "insurance_company": row["insurance_company"],
            "insurance_policy_no": row["insurance_policy_no"],
            "insurance_expiry": row["insurance_expiry"],
            "has_insurance_doc": bool(row["insurance_doc_path"]),
            "insurance_type": row["insurance_type"],
            "insurance_type_label": INSURANCE_TYPE_LABELS.get(row["insurance_type"], row["insurance_type"]),
            "hourly_insurance_active": bool(row["hourly_insurance_active"]),
            "vehicle_plate": row["vehicle_plate"],
            "must_change_password": bool(row["must_change_password"])}


def require_role(role):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            sess = read_session()
            if not sess:
                return jsonify(ok=False, error="로그인이 필요합니다."), 401
            if sess.get("role") != role:
                return jsonify(ok=False, error="이 페이지에 접근할 권한이 없습니다."), 403
            user = load_user(role, sess.get("uid"))
            if not user or (role in ("store", "rider") and not user["active"]):
                resp = jsonify(ok=False, error="계정이 비활성화되었거나 로그인이 만료되었습니다.")
                resp.status_code = 401
                clear_session_cookie(resp)
                return resp
            g.sess = sess
            g.user = user
            return fn(*args, **kwargs)
        return wrapper
    return deco


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def err(msg, status=400):
    return jsonify(ok=False, error=msg), status


def clean_text(value, max_len, field, required=False):
    if value is None:
        value = ""
    if not isinstance(value, (str, int, float)):
        raise ValueError(f"{field} 형식이 올바르지 않습니다.")
    value = str(value).strip()
    if required and not value:
        raise ValueError(f"{field}을(를) 입력해 주세요.")
    if len(value) > max_len:
        raise ValueError(f"{field}은(는) {max_len}자 이하로 입력해 주세요.")
    return value


def parse_int(value, field, minimum=None, maximum=None):
    try:
        if isinstance(value, bool):
            raise ValueError
        if isinstance(value, float):
            if not value.is_integer():
                raise ValueError
            num = int(value)
        else:
            num = int(str(value).strip())
    except Exception:
        raise ValueError(f"{field}은(는) 정수로 입력해 주세요.")
    if minimum is not None and num < minimum:
        raise ValueError(f"{field}은(는) {minimum:,} 이상이어야 합니다.")
    if maximum is not None and num > maximum:
        raise ValueError(f"{field}은(는) {maximum:,} 이하여야 합니다.")
    return num


def parse_float(value, field, minimum=None, maximum=None):
    try:
        if isinstance(value, bool) or value is None or str(value).strip() == "":
            raise ValueError
        num = float(value)
    except Exception:
        raise ValueError(f"{field}은(는) 숫자로 입력해 주세요.")
    if math.isnan(num) or math.isinf(num):
        raise ValueError(f"{field}은(는) 올바른 숫자가 아닙니다.")
    if minimum is not None and num < minimum:
        raise ValueError(f"{field}은(는) {minimum} 이상이어야 합니다.")
    if maximum is not None and num > maximum:
        raise ValueError(f"{field}은(는) {maximum} 이하여야 합니다.")
    return num


PHONE_RE = re.compile(r"^[0-9+\-() ]{8,20}$")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.\-]{3,32}$")


def validate_phone(value, field="연락처", required=False):
    v = clean_text(value, 20, field, required=required)
    if not v:
        return ""
    digits = re.sub(r"\D", "", v)
    if not PHONE_RE.match(v) or not (8 <= len(digits) <= 13):
        raise ValueError(f"{field} 형식을 확인해 주세요. (예: 010-1234-5678)")
    return v


def validate_password(password, field="비밀번호"):
    if not isinstance(password, str) or not (8 <= len(password) <= 72):
        raise ValueError(f"{field}는 8자 이상 72자 이하로 입력해 주세요.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise ValueError(f"{field}는 영문과 숫자를 모두 포함해야 합니다.")
    if not re.search(r"[^A-Za-z0-9]", password):
        raise ValueError(f"{field}는 특수문자를 하나 이상 포함해야 합니다.")
    return password


def validate_username(value, field="아이디"):
    v = clean_text(value, 32, field, required=True)
    if not USERNAME_RE.match(v):
        raise ValueError(f"{field}는 영문·숫자·._- 조합 3~32자로 입력해 주세요.")
    return v.lower()


def validate_insurance_file(fs):
    """Validate the rider's commercial insurance certificate upload (PNG/JPG/WEBP/PDF, max 5MB)."""
    if fs is None or not getattr(fs, "filename", ""):
        raise ValueError("유상운송보험 가입증명서 파일을 첨부해 주세요.")
    filename = os.path.basename(str(fs.filename)).strip()
    ext = filename.rsplit(".", 1)[1].lower() if "." in filename else ""
    if ext not in INSURANCE_TYPES:
        raise ValueError("유상운송보험 가입증명서는 PNG·JPG·WEBP·PDF 파일만 업로드할 수 있습니다.")
    data = fs.read(MAX_INSURANCE_BYTES + 1)
    if not data:
        raise ValueError("유상운송보험 가입증명서 파일이 비어 있습니다.")
    if len(data) > MAX_INSURANCE_BYTES:
        raise ValueError("유상운송보험 가입증명서는 5MB 이하 파일만 업로드할 수 있습니다.")
    detected = None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        detected = "jpg"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        detected = "webp"
    elif data[:5] == b"%PDF-":
        detected = "pdf"
    if detected is None:
        raise ValueError("파일 내용이 손상되었거나 허용되지 않은 형식입니다. PNG·JPG·WEBP·PDF 파일을 업로드해 주세요.")
    ext_norm = "jpg" if ext in ("jpg", "jpeg") else ext
    if detected != ext_norm:
        raise ValueError("파일 확장자와 실제 파일 형식이 일치하지 않습니다.")
    safe_name = re.sub(r"[^\w.\-가-니() ]", "_", filename)[:120] or f"insurance.{ext_norm}"
    return ext_norm, INSURANCE_TYPES[ext], data, safe_name


# ---------------------------------------------------------------------------
# Pricing helpers
# ---------------------------------------------------------------------------
def get_pricing(conn=None):
    conn = conn or get_db()
    rows = conn.execute("SELECT * FROM pricing ORDER BY sort ASC").fetchall()
    return {r["key"]: r["value"] for r in rows}


def pricing_list(conn=None):
    conn = conn or get_db()
    rows = conn.execute("SELECT * FROM pricing ORDER BY sort ASC").fetchall()
    return [dict(r) for r in rows]


def get_settings(conn=None):
    conn = conn or get_db()
    raw = dict(DEFAULT_SETTINGS)
    for r in conn.execute("SELECT key, value FROM settings").fetchall():
        raw[r["key"]] = r["value"]
    try:
        fee = int(float(raw.get("hourly_insurance_fee_per_call", 1000)))
    except (TypeError, ValueError):
        fee = 1000
    return {
        "hourly_insurance_fee_per_call": fee,
        "hourly_auto_approve": str(raw.get("hourly_auto_approve", "1")).lower() in ("1", "true", "on", "yes"),
    }


def calc_auto_fee(distance_km, pricing):
    base = int(round(float(pricing["base_fee"])))
    base_km = float(pricing["base_distance_km"])
    per = int(round(float(pricing["extra_per_100m"])))
    extra_km = max(0.0, float(distance_km) - base_km)
    units = math.ceil(extra_km * 10 - 1e-9)
    return base + max(0, units) * per


# ---------------------------------------------------------------------------
# Order helpers
# ---------------------------------------------------------------------------
ORDER_SELECT = """
SELECT o.*, s.name AS store_name, s.phone AS store_phone, r.name AS rider_name,
       r.phone AS rider_phone, b.name AS branch_name
FROM orders o
JOIN stores s ON s.id = o.store_id
LEFT JOIN riders r ON r.id = o.rider_id
LEFT JOIN branches b ON b.id = o.branch_id
"""


def serialize_order(row):
    return {
        "id": row["id"],
        "store_id": row["store_id"],
        "store_name": row["store_name"],
        "store_phone": row["store_phone"],
        "branch_id": row["branch_id"],
        "branch_name": row["branch_name"] or "",
        "pickup_address": row["pickup_address"],
        "pickup_detail": row["pickup_detail"],
        "dropoff_address": row["dropoff_address"],
        "dropoff_detail": row["dropoff_detail"],
        "customer_phone": row["customer_phone"],
        "payment_method": row["payment_method"],
        "payment_label": PAYMENT_LABELS.get(row["payment_method"], row["payment_method"]),
        "product_price": row["product_price"],
        "distance_km": row["distance_km"],
        "fee_mode": row["fee_mode"],
        "delivery_fee": row["delivery_fee"],
        "request_note": row["request_note"],
        "channel": row["channel"],
        "channel_label": CHANNEL_LABELS.get(row["channel"], row["channel"]),
        "channel_short": CHANNEL_SHORT.get(row["channel"], row["channel"]),
        "external_order_id": row["external_order_id"],
        "is_test": bool(row["is_test"]),
        "status": row["status"],
        "status_label": STATUS_LABELS.get(row["status"], row["status"]),
        "rider_id": row["rider_id"],
        "rider_name": row["rider_name"],
        "rider_phone": row["rider_phone"],
        "rider_fee_rate": row["rider_fee_rate"],
        "rider_payout": row["rider_payout"],
        "commission_fee": row["commission_fee"],
        "insurance_deduction": row["insurance_deduction"],
        "rider_net_payout": row["rider_net_payout"],
        "company_fee": row["company_fee"],
        "created_at": row["created_at"],
        "assigned_at": row["assigned_at"],
        "picked_up_at": row["picked_up_at"],
        "delivered_at": row["delivered_at"],
        "cancelled_at": row["cancelled_at"],
        "cancel_reason": row["cancel_reason"],
        "cancelled_by": row["cancelled_by"],
    }


def get_order(conn, order_id):
    return conn.execute(ORDER_SELECT + " WHERE o.id=?", (order_id,)).fetchone()


def add_transaction(conn, store_id, tx_type, amount, note="", order_id=None):
    conn.execute("UPDATE stores SET balance = balance + ? WHERE id=?", (amount, store_id))
    bal = conn.execute("SELECT balance FROM stores WHERE id=?", (store_id,)).fetchone()["balance"]
    conn.execute(
        "INSERT INTO transactions(store_id,order_id,type,amount,balance_after,note,created_at)"
        " VALUES(?,?,?,?,?,?,?)",
        (store_id, order_id, tx_type, amount, bal, note, now_str()),
    )
    return bal


def rider_release_if_idle(conn, rider_id):
    if not rider_id:
        return
    active = conn.execute(
        "SELECT COUNT(*) AS c FROM orders WHERE rider_id=? AND status IN ('assigned','picked_up')",
        (rider_id,),
    ).fetchone()["c"]
    if active == 0:
        conn.execute("UPDATE riders SET status='available' WHERE id=? AND status='busy' AND active=1", (rider_id,))


# ---------------------------------------------------------------------------
# Before / after request
# ---------------------------------------------------------------------------
@app.before_request
def security_guards():
    if request.path.startswith("/api/integrations/") and request.path.endswith("/webhook"):
        # external channel webhooks authenticate with X-API-Key / X-Signature instead of a browser session
        return None
    if request.path.startswith("/api/") and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("Origin", "")
        referer = request.headers.get("Referer", "")
        host = request.host
        src = origin or referer
        if not src:
            return err("허용되지 않은 요청 출처입니다.", 403)
        if urlparse(src).netloc != host:
            return err("허용되지 않은 요청 출처입니다.", 403)
        if request.path not in ("/api/auth/login", "/api/rider/register"):
            sess = read_session()
            token = request.headers.get("X-CSRF-Token", "")
            if not sess or not token or not hmac.compare_digest(str(sess.get("csrf", "")), token):
                return err("CSRF 검증에 실패했습니다. 페이지를 새로고침한 뒤 다시 시도해 주세요.", 403)


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=(), payment=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    resp.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    if request.is_secure or request.headers.get("X-Forwarded-Proto") == "https":
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    if request.path in ("/", "/store", "/admin", "/rider") or request.path.endswith("/privacy"):
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
            "manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'; object-src 'none'",
        )
    return resp


# ---------------------------------------------------------------------------
# Page routes
# ---------------------------------------------------------------------------
@app.route("/")
def portal():
    conn = get_db()
    return render_template("portal.html", business=BUSINESS, pricing=pricing_list(conn),
                           role="portal")


@app.route("/store")
def store_page():
    return render_template("store.html", business=BUSINESS, role="store")


@app.route("/admin")
def admin_page():
    return render_template("admin.html", business=BUSINESS, role="admin")


@app.route("/rider")
def rider_page():
    return render_template("rider.html", business=BUSINESS, role="rider")


@app.route("/<any(store, admin, rider):role>/privacy")
def privacy_page(role):
    return render_template("privacy.html", business=BUSINESS, role=role,
                           role_label=ROLE_LABELS[role])


@app.route("/privacy")
def portal_privacy():
    return render_template("privacy.html", business=BUSINESS, role="portal", role_label="포털")


@app.route("/healthz")
def healthz():
    return jsonify(ok=True, time=now_str())


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(os.path.join(BASE_DIR, "static", "icons"), "favicon.ico",
                               mimetype="image/x-icon")


# ---------------------------------------------------------------------------
# PWA: manifests, service workers
# ---------------------------------------------------------------------------
MANIFESTS = {
    "store": {
        "name": "별별딜리버리 상점",
        "short_name": "별별 상점",
        "description": "별별딜리버리 배달대행 상점용 콜 접수·주문 현황·예치금 정산 앱",
        "start_url": "/store",
        "scope": "/store",
        "id": "/store",
        "display": "standalone",
        "orientation": "any",
        "background_color": "#0b0d10",
        "theme_color": "#0e1116",
        "lang": "ko",
        "categories": ["business", "productivity"],
    },
    "admin": {
        "name": "별별딜리버리 관리자",
        "short_name": "별별 관리자",
        "description": "별별딜리버리 배달대행 관리자 관제·상점·라이더·요금 관리 앱",
        "start_url": "/admin",
        "scope": "/admin",
        "id": "/admin",
        "display": "standalone",
        "orientation": "any",
        "background_color": "#0b0d10",
        "theme_color": "#0e1116",
        "lang": "ko",
        "categories": ["business", "productivity"],
    },
    "rider": {
        "name": "별별딜리버리 라이더",
        "short_name": "별별 라이더",
        "description": "별별딜리버리 배달대행 라이더 콜 수락·픽업·전달·수익 확인 앱",
        "start_url": "/rider",
        "scope": "/rider",
        "id": "/rider",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#0b0d10",
        "theme_color": "#0e1116",
        "lang": "ko",
        "categories": ["business", "navigation"],
    },
    "portal": {
        "name": "별별딜리버리",
        "short_name": "별별딜리버리",
        "description": "별별딜리버리 배달대행·퀵서비스 통합 포털",
        "start_url": "/",
        "scope": "/",
        "id": "/",
        "display": "standalone",
        "background_color": "#0b0d10",
        "theme_color": "#0e1116",
        "lang": "ko",
    },
}


@app.route("/portal-manifest.json")
def portal_manifest():
    role = "portal"
    data = dict(MANIFESTS[role])
    data["icons"] = [
        {"src": f"/static/icons/{role}-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": f"/static/icons/{role}-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": f"/static/icons/{role}-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ]
    resp = make_response(json.dumps(data, ensure_ascii=False, indent=2))
    resp.headers["Content-Type"] = "application/manifest+json; charset=utf-8"
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.route("/<any(store, admin, rider):role>/manifest.json")
def manifest(role):
    data = dict(MANIFESTS[role])
    data["icons"] = [
        {"src": f"/static/icons/{role}-192.png", "sizes": "192x192", "type": "image/png",
         "purpose": "any"},
        {"src": f"/static/icons/{role}-512.png", "sizes": "512x512", "type": "image/png",
         "purpose": "any"},
        {"src": f"/static/icons/{role}-512.png", "sizes": "512x512", "type": "image/png",
         "purpose": "maskable"},
    ]
    resp = make_response(json.dumps(data, ensure_ascii=False, indent=2))
    resp.headers["Content-Type"] = "application/manifest+json; charset=utf-8"
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.route("/<any(store, admin, rider):role>/sw.js")
def service_worker(role):
    resp = send_from_directory(os.path.join(BASE_DIR, "static", "sw"), f"{role}-sw.js",
                               mimetype="application/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Service-Worker-Allowed"] = f"/{role}"
    return resp


@app.route("/.well-known/assetlinks.json")
def well_known_assetlinks():
    """Google Digital Asset Links: TWA(상점·관리자·라이더 앱) 도메인 검증 파일."""
    resp = send_from_directory(BASE_DIR, "assetlinks.json", mimetype="application/json")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


# ---------------------------------------------------------------------------
# Auth API
# ---------------------------------------------------------------------------
def client_ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "0.0.0.0").split(",")[0].strip()


def too_many_attempts(conn, ip, role, username):
    now = time.time()
    since = now - LOGIN_WINDOW_SEC
    conn.execute("DELETE FROM login_attempts WHERE at < ?", (now - 86400,))
    acc = conn.execute(
        "SELECT COUNT(*) AS c FROM login_attempts WHERE ip=? AND role=? AND username=? AND at>=?",
        (ip, role, username, since)).fetchone()["c"]
    if acc >= LOGIN_MAX_FAIL_PER_ACCOUNT:
        return True
    ipc = conn.execute("SELECT COUNT(*) AS c FROM login_attempts WHERE ip=? AND at>=?",
                       (ip, since)).fetchone()["c"]
    return ipc >= LOGIN_MAX_FAIL_PER_IP


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    role = str(data.get("role", "")).strip()
    if role not in ROLE_TABLES:
        return err("로그인 유형이 올바르지 않습니다.")
    username = str(data.get("username", "")).strip().lower()
    password = str(data.get("password", ""))
    if not username or not password:
        return err("아이디와 비밀번호를 입력해 주세요.")
    if len(username) > 64 or len(password) > 200:
        return err("아이디 또는 비밀번호가 올바르지 않습니다.", 401)

    conn = get_db()
    ip = client_ip()
    if too_many_attempts(conn, ip, role, username):
        return err("로그인 시도가 너무 많습니다. 10분 후 다시 시도해 주세요.", 429)

    table = ROLE_TABLES[role]
    row = conn.execute(f"SELECT * FROM {table} WHERE username=?", (username,)).fetchone()
    valid = bool(row) and check_password_hash(row["password_hash"], password)
    if valid and role in ("store", "rider") and not row["active"]:
        return err("비활성화된 계정입니다. 관리자에게 문의해 주세요.", 403)
    if not valid:
        conn.execute("INSERT INTO login_attempts(ip,username,role,at) VALUES(?,?,?,?)",
                     (ip, username, role, time.time()))
        # small uniform delay against enumeration
        time.sleep(0.15)
        return err("아이디 또는 비밀번호가 올바르지 않습니다.", 401)

    conn.execute("DELETE FROM login_attempts WHERE ip=? AND role=? AND username=?",
                 (ip, role, username))
    sess = make_session(role, row["id"], row["username"])
    resp = jsonify(ok=True, user=public_user(role, row), csrf=sess["csrf"])
    set_session_cookie(resp, sess)
    return resp


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    resp = jsonify(ok=True)
    clear_session_cookie(resp)
    return resp


@app.route("/api/auth/me")
def api_me():
    sess = read_session()
    if not sess:
        return jsonify(ok=False, error="로그인이 필요합니다."), 401
    row = load_user(sess.get("role"), sess.get("uid"))
    if not row or (sess["role"] in ("store", "rider") and not row["active"]):
        resp = jsonify(ok=False, error="로그인이 만료되었습니다.")
        resp.status_code = 401
        clear_session_cookie(resp)
        return resp
    return jsonify(ok=True, user=public_user(sess["role"], row), csrf=sess["csrf"])


@app.route("/api/auth/change-password", methods=["POST"])
def api_change_password():
    sess = read_session()
    if not sess:
        return err("로그인이 필요합니다.", 401)
    role = sess.get("role")
    conn = get_db()
    row = load_user(role, sess.get("uid"))
    if not row:
        return err("로그인이 만료되었습니다.", 401)
    data = request.get_json(silent=True) or {}
    current = str(data.get("current_password", ""))
    new = str(data.get("new_password", ""))
    if not check_password_hash(row["password_hash"], current):
        return err("현재 비밀번호가 올바르지 않습니다.", 400)
    try:
        validate_password(new, "새 비밀번호")
    except ValueError as e:
        return err(str(e), 400)
    if current == new:
        return err("기존과 다른 새 비밀번호를 입력해 주세요.", 400)
    table = ROLE_TABLES[role]
    conn.execute(f"UPDATE {table} SET password_hash=?, must_change_password=0 WHERE id=?",
                 (generate_password_hash(new, method="scrypt"), row["id"]))
    fresh = load_user(role, row["id"])
    return jsonify(ok=True, user=public_user(role, fresh))


@app.route("/api/pricing")
def api_pricing_public():
    conn = get_db()
    return jsonify(ok=True, pricing=pricing_list(conn))


# ---------------------------------------------------------------------------
# 공개: 지사 목록 · 라이더 등록 신청 (유상운송보험 가입증명서 필수)
# ---------------------------------------------------------------------------
@app.route("/api/branches")
def api_branches_public():
    rows = get_db().execute(
        "SELECT id, name, region, status FROM branches WHERE status='active' ORDER BY id ASC").fetchall()
    return jsonify(ok=True, branches=[dict(r) for r in rows])


@app.route("/api/insurance-companies")
def api_insurance_companies():
    return jsonify(ok=True, companies=INSURANCE_COMPANIES, custom_option=INSURANCE_COMPANY_CUSTOM,
                   default=INSURANCE_COMPANIES[0])


@app.route("/api/rider/register", methods=["POST"])
def api_rider_register():
    conn = get_db()
    ip = client_ip()
    now_ts = time.time()
    conn.execute("DELETE FROM register_attempts WHERE at < ?", (now_ts - 86400,))
    cnt = conn.execute("SELECT COUNT(*) AS c FROM register_attempts WHERE ip=? AND at>=?",
                       (ip, now_ts - 3600)).fetchone()["c"]
    if cnt >= 20:
        return err("등록 신청 시도가 너무 많습니다. 잠시 후 다시 시도해 주세요.", 429)
    conn.execute("INSERT INTO register_attempts(ip, at) VALUES(?,?)", (ip, now_ts))
    insurance_type = str(request.form.get("insurance_type", "personal")).strip() or "personal"
    if insurance_type not in INSURANCE_TYPE_LABELS:
        return err("보험 유형이 올바르지 않습니다.", 400)
    try:
        username = validate_username(request.form.get("username"), "아이디")
        password = validate_password(request.form.get("password"), "비밀번호")
        name = clean_text(request.form.get("name"), 40, "이름", required=True)
        phone = validate_phone(request.form.get("phone"), "연락처", required=True)
        branch_id = parse_int(request.form.get("branch_id"), "소속 지사", 1)
        insurance_company = insurance_policy_no = expiry = ""
        vehicle_plate = ""
        doc = None
        if insurance_type == "personal":
            insurance_company = clean_text(request.form.get("insurance_company"), 80, "보험사명", required=True)
            insurance_policy_no = clean_text(request.form.get("insurance_policy_no"), 64, "보험 증권번호", required=True)
            expiry = clean_text(request.form.get("insurance_expiry"), 10, "보험 만료일", required=True)
            try:
                exp_date = datetime.strptime(expiry, "%Y-%m-%d").date()
            except ValueError:
                raise ValueError("보험 만료일은 YYYY-MM-DD 형식으로 입력해 주세요.")
            if exp_date < now_kst().date():
                raise ValueError("보험 만료일이 지났습니다. 유효한 유상운송보험 가입증명서를 제출해 주세요.")
            doc = validate_insurance_file(request.files.get("insurance_doc"))
        else:
            vehicle_plate = clean_text(request.form.get("vehicle_plate"), 20, "차량 번호판", required=True)
            if not re.match(r"^[0-9가-니A-Za-z ]{4,20}$", vehicle_plate) or len(re.findall(r"\d", vehicle_plate)) < 4:
                raise ValueError("차량(이륜차) 번호판 형식을 확인해 주세요. (예: 123가 4567)")
            if str(request.form.get("license_confirm", "")).lower() not in ("1", "true", "on", "yes"):
                raise ValueError("운전면허 보유·본인 확인에 체크해 주세요.")
            if str(request.form.get("terms_agree", "")).lower() not in ("1", "true", "on", "yes"):
                raise ValueError("시간제보험 약관 및 콜비 차감에 동의해 주세요.")
            if str(request.form.get("insurance_company", "")).strip() == INSURANCE_COMPANY_CUSTOM:
                raise ValueError("보험사명을 직접 입력해 주세요.")
            insurance_company = clean_text(request.form.get("insurance_company", ""), 80, "보험사명") or DEFAULT_HOURLY_INSURER
    except ValueError as e:
        return err(str(e), 400)

    branch = conn.execute("SELECT * FROM branches WHERE id=?", (branch_id,)).fetchone()
    if not branch or branch["status"] != "active":
        return err("운영 중인 소속 지사를 선택해 주세요.", 400)
    if conn.execute("SELECT 1 FROM riders WHERE username=?", (username,)).fetchone():
        return err("이미 사용 중인 아이디입니다.", 400)

    stored_name = mime = safe_name = full_path = ""
    if doc is not None:
        ext, mime, data, safe_name = doc
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        stored_name = f"insurance_{secrets.token_hex(8)}_{int(time.time())}.{ext}"
        full_path = os.path.join(UPLOAD_DIR, stored_name)
        with open(full_path, "wb") as f:
            f.write(data)

    settings = get_settings(conn)
    auto_approve = settings["hourly_auto_approve"]
    if insurance_type == "hourly" and auto_approve:
        approval_status = "approved"
        hourly_active = 1
    else:
        approval_status = "pending"
        hourly_active = 0
    fee_rate = float(get_pricing(conn).get("default_fee_rate", 20))
    ts = now_str()
    try:
        with tx(conn):
            cur = conn.execute(
                "INSERT INTO riders(username,password_hash,name,phone,status,fee_rate,active,must_change_password,created_at,"
                "branch_id,approval_status,rejection_reason,insurance_company,insurance_policy_no,insurance_expiry,"
                "insurance_doc_path,insurance_doc_mime,insurance_doc_name,insurance_uploaded_at,"
                "insurance_type,hourly_insurance_active,vehicle_plate)"
                " VALUES(?,?,?,?,'offline',?,1,0,?,?,?,'',?,?,?,?,?,?,?,?,?,?)",
                (username, generate_password_hash(password, method="scrypt"), name, phone,
                 round(fee_rate, 2), ts, branch_id, approval_status, insurance_company, insurance_policy_no, expiry,
                 stored_name, mime, safe_name, ts, insurance_type, hourly_active, vehicle_plate))
            rid = cur.lastrowid
    except sqlite3.IntegrityError:
        if full_path:
            try:
                os.remove(full_path)
            except OSError:
                pass
        return err("이미 사용 중인 아이디입니다.", 400)
    publish("rider_registered")
    if insurance_type == "hourly" and auto_approve:
        message = "시간제 유상운송보험 가입이 접수되어 즉시 승인·적용되었습니다. 바로 출근하고 콜을 수락할 수 있습니다. (콜 완료 시 시간제보험료가 차감됩니다)"
    elif insurance_type == "hourly":
        message = "시간제보험 가입 신청이 접수되었습니다. 관리자 승인 후 적용됩니다."
    else:
        message = "라이더 등록 신청이 접수되었습니다. 관리자 승인 후 출근·콜 수락이 가능합니다."
    return jsonify(ok=True, rider_id=rid, approval_status=approval_status,
                   hourly_insurance_active=bool(hourly_active), insurance_type=insurance_type,
                   auto_approved=bool(insurance_type == "hourly" and auto_approve),
                   hourly_insurance_fee_per_call=settings["hourly_insurance_fee_per_call"],
                   message=message), 201


# ---------------------------------------------------------------------------
# Store API
# ---------------------------------------------------------------------------
@app.route("/api/store/summary")
@require_role("store")
def api_store_summary():
    conn = get_db()
    sid = g.user["id"]
    today = today_str()
    counts = {k: 0 for k in STATUS_LABELS}
    for r in conn.execute("SELECT status, COUNT(*) AS c FROM orders WHERE store_id=? GROUP BY status", (sid,)):
        counts[r["status"]] = r["c"]
    t = conn.execute(
        "SELECT COUNT(*) AS created,"
        " SUM(CASE WHEN status='delivered' THEN 1 ELSE 0 END) AS delivered,"
        " SUM(CASE WHEN status='cancelled' THEN 1 ELSE 0 END) AS cancelled,"
        " COALESCE(SUM(CASE WHEN status='delivered' THEN delivery_fee ELSE 0 END),0) AS spent"
        " FROM orders WHERE store_id=? AND substr(created_at,1,10)=?",
        (sid, today),
    ).fetchone()
    return jsonify(ok=True, balance=g.user["balance"], counts=counts,
                   today={"created": t["created"] or 0, "delivered": t["delivered"] or 0,
                          "cancelled": t["cancelled"] or 0, "spent": t["spent"] or 0},
                   pricing=get_pricing(conn), today_date=today)


@app.route("/api/store/orders", methods=["GET"])
@require_role("store")
def api_store_orders():
    conn = get_db()
    sid = g.user["id"]
    status = request.args.get("status", "").strip()
    limit = min(max(parse_int(request.args.get("limit", 100), "limit", 1, 200), 1), 200)
    channel = request.args.get("channel", "").strip()
    sql = ORDER_SELECT + " WHERE o.store_id=?"
    args = [sid]
    if status in STATUS_LABELS:
        sql += " AND o.status=?"
        args.append(status)
    if channel in CHANNELS:
        sql += " AND o.channel=?"
        args.append(channel)
    sql += " ORDER BY o.id DESC LIMIT ?"
    args.append(limit)
    rows = conn.execute(sql, args).fetchall()
    return jsonify(ok=True, orders=[serialize_order(r) for r in rows],
                   server_time=now_str())


@app.route("/api/store/orders", methods=["POST"])
@require_role("store")
def api_store_create_order():
    data = request.get_json(silent=True) or {}
    try:
        pickup_address = clean_text(data.get("pickup_address"), 200, "픽업지 주소", required=True)
        pickup_detail = clean_text(data.get("pickup_detail"), 100, "픽업지 상세")
        dropoff_address = clean_text(data.get("dropoff_address"), 200, "도착지 주소", required=True)
        dropoff_detail = clean_text(data.get("dropoff_detail"), 100, "도착지 상세")
        customer_phone = validate_phone(data.get("customer_phone"), "고객 연락처", required=True)
        payment_method = str(data.get("payment_method", "")).strip()
        if payment_method not in PAYMENT_LABELS:
            raise ValueError("결제 방식을 선택해 주세요.")
        request_note = clean_text(data.get("request_note"), 500, "요청사항")
        product_price = parse_int(data.get("product_price", 0) or 0, "상품가", 0, 10000000)
        fee_mode = str(data.get("fee_mode", "auto")).strip()
        if fee_mode not in ("auto", "manual"):
            raise ValueError("배달료 계산 방식이 올바르지 않습니다.")
        channel = str(data.get("channel", "direct")).strip()
        if channel not in CHANNELS:
            raise ValueError("주문 채널이 올바르지 않습니다.")
        external_order_id = clean_text(data.get("external_order_id", ""), 64, "외부 주문번호")
        if channel == "direct":
            external_order_id = ""
        elif not external_order_id:
            raise ValueError("외부 채널 주문은 외부 주문번호를 입력해 주세요.")
        distance_raw = data.get("distance_km")
        distance_km = None
        if distance_raw not in (None, ""):
            distance_km = round(parse_float(distance_raw, "거리", 0, 100), 2)
    except ValueError as e:
        return err(str(e), 400)

    conn = get_db()
    pricing = get_pricing(conn)
    if fee_mode == "auto":
        if distance_km is None or distance_km <= 0:
            return err("자동 계산에는 0보다 큰 거리(km)를 입력해 주세요.", 400)
        delivery_fee = calc_auto_fee(distance_km, pricing)
    else:
        try:
            delivery_fee = parse_int(data.get("delivery_fee"), "배달료", 1000, 500000)
        except ValueError as e:
            return err(str(e), 400)

    sid = g.user["id"]
    ts = now_str()
    try:
        with tx(conn):
            store = conn.execute("SELECT * FROM stores WHERE id=? AND active=1", (sid,)).fetchone()
            if not store:
                raise PermissionError("상점 계정이 비활성화되었습니다.")
            if store["balance"] < delivery_fee:
                raise ValueError("예치금이 부족합니다. 예치금 충전 후 다시 시도해 주세요.")
            cur = conn.execute(
                "INSERT INTO orders(store_id,pickup_address,pickup_detail,dropoff_address,dropoff_detail,"
                "customer_phone,payment_method,product_price,distance_km,fee_mode,delivery_fee,request_note,"
                "channel,external_order_id,branch_id,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'received',?)",
                (sid, pickup_address, pickup_detail, dropoff_address, dropoff_detail, customer_phone,
                 payment_method, product_price, distance_km, fee_mode, delivery_fee, request_note,
                 channel, external_order_id, store["branch_id"], ts),
            )
            order_id = cur.lastrowid
            tx_note = (f"{CHANNEL_LABELS[channel]} 주문 #{order_id} 배달료 차감"
                       if channel != "direct" else f"콜 #{order_id} 배달료 차감")
            add_transaction(conn, sid, "order_fee", -delivery_fee, tx_note, order_id)
    except PermissionError as e:
        return err(str(e), 403)
    except sqlite3.IntegrityError:
        return err("같은 외부 주문번호로 이미 접수된 주문이 있습니다.", 409)
    except ValueError as e:
        return err(str(e), 400)
    publish("order_created")
    row = get_order(conn, order_id)
    return jsonify(ok=True, order=serialize_order(row)), 201


@app.route("/api/store/orders/<int:order_id>/cancel", methods=["POST"])
@require_role("store")
def api_store_cancel_order(order_id):
    conn = get_db()
    sid = g.user["id"]
    ts = now_str()
    try:
        with tx(conn):
            row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            if not row or row["store_id"] != sid:
                return err("주문을 찾을 수 없습니다.", 404)
            if row["status"] == "cancelled":
                return err("이미 취소된 콜입니다.", 409)
            if row["status"] == "delivered":
                return err("전달 완료된 콜은 취소할 수 없습니다.", 409)
            if row["status"] == "picked_up":
                return err("픽업이 완료된 콜은 상점에서 취소할 수 없습니다. 관리자에게 문의해 주세요.", 409)
            conn.execute(
                "UPDATE orders SET status='cancelled', cancelled_at=?, cancel_reason=?, cancelled_by='store' WHERE id=?",
                (ts, "상점 요청 취소", order_id))
            add_transaction(conn, sid, "refund", row["delivery_fee"],
                            f"콜 #{order_id} 취소 환불", order_id)
            rider_release_if_idle(conn, row["rider_id"])
    except ValueError as e:
        return err(str(e), 400)
    publish("order_cancelled")
    return jsonify(ok=True, order=serialize_order(get_order(conn, order_id)))


@app.route("/api/store/transactions")
@require_role("store")
def api_store_transactions():
    conn = get_db()
    sid = g.user["id"]
    limit = min(max(parse_int(request.args.get("limit", 100), "limit", 1, 300), 1), 300)
    rows = conn.execute(
        "SELECT * FROM transactions WHERE store_id=? ORDER BY id DESC LIMIT ?", (sid, limit)).fetchall()
    return jsonify(ok=True, balance=g.user["balance"], transactions=[dict(r) for r in rows])


# ---------------------------------------------------------------------------
# Rider API
# ---------------------------------------------------------------------------
@app.route("/api/rider/me")
@require_role("rider")
def api_rider_me():
    conn = get_db()
    rid = g.user["id"]
    today = today_str()
    t = conn.execute(
        "SELECT COUNT(*) AS delivered, COALESCE(SUM(delivery_fee),0) AS gross,"
        " COALESCE(SUM(COALESCE(rider_net_payout, rider_payout, 0)),0) AS payout,"
        " COALESCE(SUM(COALESCE(commission_fee, 0)),0) AS commission,"
        " COALESCE(SUM(COALESCE(insurance_deduction, 0)),0) AS insurance_deduction"
        " FROM orders WHERE rider_id=? AND status='delivered' AND substr(delivered_at,1,10)=?",
        (rid, today)).fetchone()
    active = conn.execute(
        "SELECT COUNT(*) AS c FROM orders WHERE rider_id=? AND status IN ('assigned','picked_up')",
        (rid,)).fetchone()["c"]
    return jsonify(ok=True, user=public_user("rider", g.user),
                   today={"delivered": t["delivered"] or 0, "gross": t["gross"] or 0,
                          "commission": t["commission"] or 0,
                          "insurance_deduction": t["insurance_deduction"] or 0,
                          "payout": t["payout"] or 0},
                   active_count=active, pricing=get_pricing(conn), settings=get_settings(conn),
                   server_time=now_str())


@app.route("/api/rider/status", methods=["POST"])
@require_role("rider")
def api_rider_status():
    data = request.get_json(silent=True) or {}
    target = str(data.get("status", "")).strip()
    if target not in ("available", "rest", "offline"):
        return err("변경할 수 없는 상태입니다.", 400)
    if g.user["approval_status"] != "approved":
        return err("관리자 등록 승인 후 출근할 수 있습니다.", 403)
    conn = get_db()
    rid = g.user["id"]
    with tx(conn):
        row = conn.execute("SELECT * FROM riders WHERE id=?", (rid,)).fetchone()
        if row["status"] == "busy":
            active = conn.execute(
                "SELECT COUNT(*) AS c FROM orders WHERE rider_id=? AND status IN ('assigned','picked_up')",
                (rid,)).fetchone()["c"]
            if active > 0:
                return err("운행 중인 콜을 완료한 뒤 상태를 변경할 수 있습니다.", 409)
        conn.execute("UPDATE riders SET status=? WHERE id=?", (target, rid))
    publish("rider_status")
    return jsonify(ok=True, user=public_user("rider", load_user("rider", rid)))


@app.route("/api/rider/available")
@require_role("rider")
def api_rider_available():
    if g.user["approval_status"] != "approved":
        return err("관리자 등록 승인 후 배차 콜을 확인할 수 있습니다.", 403)
    conn = get_db()
    rows = conn.execute(
        ORDER_SELECT + " WHERE o.status='received' AND o.rider_id IS NULL ORDER BY o.id DESC LIMIT 100"
    ).fetchall()
    rate = float(g.user["fee_rate"])
    settings = get_settings(conn)
    hourly = (g.user["insurance_type"] == "hourly" and int(g.user["hourly_insurance_active"]) == 1)
    out = []
    for r in rows:
        o = serialize_order(r)
        commission = int(round(o["delivery_fee"] * rate / 100))
        gross = o["delivery_fee"] - commission
        ded = min(gross, settings["hourly_insurance_fee_per_call"]) if hourly else 0
        o["commission_fee"] = commission
        o["insurance_deduction"] = ded
        o["rider_payout"] = gross
        o["rider_net_payout"] = gross - ded
        out.append(o)
    return jsonify(ok=True, orders=out, settings=settings, server_time=now_str())


@app.route("/api/rider/orders")
@require_role("rider")
def api_rider_orders():
    conn = get_db()
    rid = g.user["id"]
    rows = conn.execute(
        ORDER_SELECT + " WHERE o.rider_id=? ORDER BY o.id DESC LIMIT 200", (rid,)).fetchall()
    return jsonify(ok=True, orders=[serialize_order(r) for r in rows], server_time=now_str())


@app.route("/api/rider/orders/<int:order_id>/accept", methods=["POST"])
@require_role("rider")
def api_rider_accept(order_id):
    conn = get_db()
    rid = g.user["id"]
    ts = now_str()
    try:
        with tx(conn):
            rider = conn.execute("SELECT * FROM riders WHERE id=? AND active=1", (rid,)).fetchone()
            if not rider:
                return err("라이더 계정이 비활성화되었습니다.", 403)
            if rider["approval_status"] != "approved":
                return err("관리자 등록 승인 후 콜을 수락할 수 있습니다.", 403)
            if rider["status"] != "available":
                return err("배차 대기(출근) 상태에서만 콜을 수락할 수 있습니다.", 409)
            cur = conn.execute(
                "UPDATE orders SET rider_id=?, status='assigned', assigned_at=?, rider_fee_rate=?"
                " WHERE id=? AND status='received' AND rider_id IS NULL",
                (rid, ts, rider["fee_rate"], order_id))
            if cur.rowcount != 1:
                return err("이미 다른 기사님이 수락했거나 접수 대기 중인 콜이 아닙니다.", 409)
            conn.execute("UPDATE riders SET status='busy' WHERE id=?", (rid,))
    except Exception:
        raise
    publish("order_assigned")
    return jsonify(ok=True, order=serialize_order(get_order(conn, order_id)),
                   user=public_user("rider", load_user("rider", rid)))


@app.route("/api/rider/orders/<int:order_id>/pickup", methods=["POST"])
@require_role("rider")
def api_rider_pickup(order_id):
    conn = get_db()
    rid = g.user["id"]
    with tx(conn):
        row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not row or row["rider_id"] != rid:
            return err("배정된 콜을 찾을 수 없습니다.", 404)
        if row["status"] != "assigned":
            return err("배차 완료 상태의 콜만 픽업 완료 처리할 수 있습니다.", 409)
        conn.execute("UPDATE orders SET status='picked_up', picked_up_at=? WHERE id=?", (now_str(), order_id))
    publish("order_picked_up")
    return jsonify(ok=True, order=serialize_order(get_order(conn, order_id)))


@app.route("/api/rider/orders/<int:order_id>/deliver", methods=["POST"])
@require_role("rider")
def api_rider_deliver(order_id):
    conn = get_db()
    rid = g.user["id"]
    ts = now_str()
    with tx(conn):
        row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not row or row["rider_id"] != rid:
            return err("배정된 콜을 찾을 수 없습니다.", 404)
        if row["status"] != "picked_up":
            return err("픽업 완료 상태의 콜만 전달 완료 처리할 수 있습니다.", 409)
        rate = row["rider_fee_rate"]
        rider = conn.execute("SELECT * FROM riders WHERE id=?", (rid,)).fetchone()
        if rate is None:
            rate = rider["fee_rate"]
        fee = int(row["delivery_fee"])
        commission = int(round(fee * float(rate) / 100))
        gross = fee - commission
        settings = get_settings(conn)
        hourly_active = (rider["insurance_type"] == "hourly" and int(rider["hourly_insurance_active"]) == 1)
        deduction = min(gross, int(settings["hourly_insurance_fee_per_call"])) if hourly_active else 0
        net = gross - deduction
        company = commission + deduction
        conn.execute(
            "UPDATE orders SET status='delivered', delivered_at=?, rider_fee_rate=?, rider_payout=?,"
            " commission_fee=?, insurance_deduction=?, rider_net_payout=?, company_fee=? WHERE id=?",
            (ts, rate, gross, commission, deduction, net, company, order_id))
        rider_release_if_idle(conn, rid)
    publish("order_delivered")
    return jsonify(ok=True, order=serialize_order(get_order(conn, order_id)),
                   user=public_user("rider", load_user("rider", rid)))


@app.route("/api/rider/earnings")
@require_role("rider")
def api_rider_earnings():
    conn = get_db()
    rid = g.user["id"]
    days = min(max(parse_int(request.args.get("days", 7), "days", 1, 60), 1), 60)
    start = (now_kst() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    rows = conn.execute(
        "SELECT substr(delivered_at,1,10) AS day, COUNT(*) AS delivered,"
        " COALESCE(SUM(delivery_fee),0) AS gross,"
        " COALESCE(SUM(COALESCE(commission_fee, 0)),0) AS commission,"
        " COALESCE(SUM(COALESCE(insurance_deduction, 0)),0) AS insurance_deduction,"
        " COALESCE(SUM(COALESCE(rider_net_payout, rider_payout, 0)),0) AS payout"
        " FROM orders WHERE rider_id=? AND status='delivered' AND substr(delivered_at,1,10)>=?"
        " GROUP BY day", (rid, start)).fetchall()
    by_day = {r["day"]: dict(r) for r in rows}
    out = []
    for i in range(days - 1, -1, -1):
        day = (now_kst() - timedelta(days=i)).strftime("%Y-%m-%d")
        d = by_day.get(day, {"day": day, "delivered": 0, "gross": 0, "commission": 0,
                             "insurance_deduction": 0, "payout": 0})
        out.append({"day": day, "delivered": d["delivered"], "gross": d["gross"],
                    "commission": d["commission"], "insurance_deduction": d["insurance_deduction"],
                    "payout": d["payout"]})
    return jsonify(ok=True, days=out, settings=get_settings(get_db()))


# ---------------------------------------------------------------------------
# 라이더: 시간제 유상운송보험 가입 · 즉시 적용 · ON/OFF
# ---------------------------------------------------------------------------
@app.route("/api/rider/insurance/hourly", methods=["POST"])
@require_role("rider")
def api_rider_hourly_apply():
    data = request.get_json(silent=True) or {}
    try:
        plate = clean_text(data.get("vehicle_plate"), 20, "차량 번호판", required=True)
        if not re.match(r"^[0-9가-니A-Za-z ]{4,20}$", plate) or len(re.findall(r"\d", plate)) < 4:
            raise ValueError("차량(이륜차) 번호판 형식을 확인해 주세요. (예: 123가 4567)")
        if data.get("license_confirm") not in (True, 1, "1", "true", "on", "True"):
            raise ValueError("운전면허 보유·본인 확인에 체크해 주세요.")
        if data.get("terms_agree") not in (True, 1, "1", "true", "on", "True"):
            raise ValueError("시간제보험 약관 및 콜비 차감에 동의해 주세요.")
        insurer = clean_text(data.get("insurance_company", ""), 80, "보험사명") or DEFAULT_HOURLY_INSURER
        if insurer == INSURANCE_COMPANY_CUSTOM:
            raise ValueError("보험사명을 직접 입력해 주세요.")
    except ValueError as e:
        return err(str(e), 400)
    conn = get_db()
    settings = get_settings(conn)
    rid = g.user["id"]
    ts = now_str()
    auto = settings["hourly_auto_approve"]
    with tx(conn):
        if auto:
            conn.execute(
                "UPDATE riders SET insurance_type='hourly', vehicle_plate=?, insurance_company=?, hourly_insurance_active=1,"
                " approval_status='approved', rejection_reason='', active=1, insurance_uploaded_at=? WHERE id=?",
                (plate, insurer, ts, rid))
        else:
            conn.execute(
                "UPDATE riders SET insurance_type='hourly', vehicle_plate=?, insurance_company=?, hourly_insurance_active=0,"
                " approval_status=CASE WHEN approval_status='approved' THEN 'approved' ELSE 'pending' END,"
                " rejection_reason='' WHERE id=?", (plate, insurer, rid))
    publish("rider_insurance")
    fresh = load_user("rider", rid)
    return jsonify(ok=True, user=public_user("rider", fresh), settings=settings,
                   auto_approved=bool(auto),
                   message=("시간제 유상운송보험 가입이 즉시 승인·적용되었습니다. 콜 완료 시 시간제보험료가 차감됩니다."
                            if auto else "시간제보험 가입 신청이 접수되었습니다. 관리자 승인 후 적용됩니다."))


@app.route("/api/rider/insurance/hourly/toggle", methods=["POST"])
@require_role("rider")
def api_rider_hourly_toggle():
    data = request.get_json(silent=True) or {}
    active = 1 if data.get("active") in (True, 1, "1", "true", "on", "True") else 0
    conn = get_db()
    rid = g.user["id"]
    row = conn.execute("SELECT * FROM riders WHERE id=?", (rid,)).fetchone()
    if row["insurance_type"] != "hourly":
        return err("시간제 유상운송보험에 가입한 라이더만 켜고 끌 수 있습니다.", 400)
    if active and row["approval_status"] != "approved":
        return err("관리자 승인 후 시간제보험을 켤 수 있습니다.", 403)
    if active and not row["vehicle_plate"]:
        return err("차량 번호판 정보를 먼저 등록해 주세요.", 400)
    conn.execute("UPDATE riders SET hourly_insurance_active=? WHERE id=?", (active, rid))
    publish("rider_insurance")
    fresh = load_user("rider", rid)
    return jsonify(ok=True, user=public_user("rider", fresh), settings=get_settings(conn),
                   message=("시간제 유상운송보험을 켰습니다. 이제 콜 완료 시 보험료가 차감됩니다."
                            if active else "시간제 유상운송보험을 꺼습니다. 보험료가 차감되지 않습니다."))


# ---------------------------------------------------------------------------
# Admin API
# ---------------------------------------------------------------------------
def daily_summary(conn, days=7):
    out = []
    for i in range(days - 1, -1, -1):
        day = (now_kst() - timedelta(days=i)).strftime("%Y-%m-%d")
        created = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(delivery_fee),0) AS fees FROM orders WHERE substr(created_at,1,10)=?",
            (day,)).fetchone()
        delivered = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(delivery_fee),0) AS revenue,"
            " COALESCE(SUM(COALESCE(commission_fee, 0)),0) AS commission,"
            " COALESCE(SUM(COALESCE(insurance_deduction, 0)),0) AS insurance,"
            " COALESCE(SUM(COALESCE(rider_net_payout, rider_payout, 0)),0) AS payout,"
            " COALESCE(SUM(company_fee),0) AS company"
            " FROM orders WHERE status='delivered' AND substr(delivered_at,1,10)=?", (day,)).fetchone()
        cancelled = conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE status='cancelled' AND substr(cancelled_at,1,10)=?",
            (day,)).fetchone()["c"]
        out.append({"day": day, "created": created["c"] or 0, "fees_created": created["fees"] or 0,
                    "delivered": delivered["c"] or 0, "revenue": delivered["revenue"] or 0,
                    "commission": delivered["commission"] or 0,
                    "insurance_deduction": delivered["insurance"] or 0,
                    "rider_payout": delivered["payout"] or 0, "company_fee": delivered["company"] or 0,
                    "cancelled": cancelled})
    return out


@app.route("/api/admin/overview")
@require_role("admin")
def api_admin_overview():
    conn = get_db()
    counts = {k: 0 for k in STATUS_LABELS}
    for r in conn.execute("SELECT status, COUNT(*) AS c FROM orders GROUP BY status"):
        counts[r["status"]] = r["c"]
    today = today_str()
    t = conn.execute(
        "SELECT"
        " (SELECT COUNT(*) FROM orders WHERE substr(created_at,1,10)=?) AS created,"
        " (SELECT COUNT(*) FROM orders WHERE status='delivered' AND substr(delivered_at,1,10)=?) AS delivered,"
        " (SELECT COUNT(*) FROM orders WHERE status='cancelled' AND substr(cancelled_at,1,10)=?) AS cancelled,"
        " (SELECT COALESCE(SUM(delivery_fee),0) FROM orders WHERE status='delivered' AND substr(delivered_at,1,10)=?) AS revenue,"
        " (SELECT COALESCE(SUM(COALESCE(commission_fee,0)),0) FROM orders WHERE status='delivered' AND substr(delivered_at,1,10)=?) AS commission,"
        " (SELECT COALESCE(SUM(COALESCE(insurance_deduction,0)),0) FROM orders WHERE status='delivered' AND substr(delivered_at,1,10)=?) AS insurance_deduction,"
        " (SELECT COALESCE(SUM(COALESCE(rider_net_payout, rider_payout, 0)),0) FROM orders WHERE status='delivered' AND substr(delivered_at,1,10)=?) AS rider_payout,"
        " (SELECT COALESCE(SUM(company_fee),0) FROM orders WHERE status='delivered' AND substr(delivered_at,1,10)=?) AS company_fee",
        (today, today, today, today, today, today, today, today)).fetchone()
    stores = conn.execute("SELECT COUNT(*) AS c, COALESCE(SUM(active),0) AS a FROM stores").fetchone()
    rider_status = {"total": 0, "offline": 0, "available": 0, "rest": 0, "busy": 0}
    for r in conn.execute("SELECT status, COUNT(*) AS c FROM riders WHERE active=1 GROUP BY status"):
        rider_status[r["status"]] = r["c"]
        rider_status["total"] += r["c"]
    riders = rider_status
    pending = conn.execute("SELECT COUNT(*) AS c FROM riders WHERE approval_status='pending'").fetchone()["c"]
    branches_count = conn.execute("SELECT COUNT(*) AS c FROM branches").fetchone()["c"]
    return jsonify(ok=True, counts=counts, today=dict(t), stores={"total": stores["c"], "active": stores["a"]},
                   riders=riders, riders_pending=pending, branches=branches_count,
                   daily=daily_summary(conn, 7), server_time=now_str())


@app.route("/api/admin/orders")
@require_role("admin")
def api_admin_orders():
    conn = get_db()
    status = request.args.get("status", "").strip()
    channel = request.args.get("channel", "").strip()
    store_id = request.args.get("store_id", "").strip()
    rider_id = request.args.get("rider_id", "").strip()
    branch_id = request.args.get("branch_id", "").strip()
    q = request.args.get("q", "").strip()[:80]
    limit = min(max(parse_int(request.args.get("limit", 200), "limit", 1, 300), 1), 300)
    sql = ORDER_SELECT + " WHERE 1=1"
    args = []
    if status in STATUS_LABELS:
        sql += " AND o.status=?"
        args.append(status)
    if channel in CHANNELS:
        sql += " AND o.channel=?"
        args.append(channel)
    if branch_id:
        try:
            args.append(parse_int(branch_id, "branch_id", 1))
            sql += " AND o.branch_id=?"
        except ValueError:
            return err("branch_id 형식이 올바르지 않습니다.", 400)
    if store_id:
        try:
            args.append(parse_int(store_id, "store_id", 1))
            sql += " AND o.store_id=?"
        except ValueError:
            return err("store_id 형식이 올바르지 않습니다.", 400)
    if rider_id:
        try:
            args.append(parse_int(rider_id, "rider_id", 1))
            sql += " AND o.rider_id=?"
        except ValueError:
            return err("rider_id 형식이 올바르지 않습니다.", 400)
    if q:
        like = f"%{q}%"
        sql += (" AND (o.pickup_address LIKE ? OR o.dropoff_address LIKE ? OR o.customer_phone LIKE ?"
                " OR s.name LIKE ? OR COALESCE(r.name,'') LIKE ?)")
        args.extend([like] * 5)
    sql += " ORDER BY o.id DESC LIMIT ?"
    args.append(limit)
    rows = conn.execute(sql, args).fetchall()
    return jsonify(ok=True, orders=[serialize_order(r) for r in rows], server_time=now_str())


@app.route("/api/admin/orders/<int:order_id>/assign", methods=["POST"])
@require_role("admin")
def api_admin_assign(order_id):
    data = request.get_json(silent=True) or {}
    try:
        rider_id = parse_int(data.get("rider_id"), "라이더", 1)
    except ValueError as e:
        return err(str(e), 400)
    conn = get_db()
    ts = now_str()
    with tx(conn):
        row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not row:
            return err("콜을 찾을 수 없습니다.", 404)
        if row["status"] in ("delivered", "cancelled"):
            return err("완료 또는 취소된 콜은 배차할 수 없습니다.", 409)
        if row["status"] == "picked_up":
            return err("픽업 완료된 콜은 배차를 변경할 수 없습니다.", 409)
        rider = conn.execute("SELECT * FROM riders WHERE id=? AND active=1", (rider_id,)).fetchone()
        if not rider or rider["approval_status"] != "approved":
            return err("승인된 활성 라이더만 배차할 수 있습니다.", 400)
        old_rider = row["rider_id"]
        conn.execute(
            "UPDATE orders SET rider_id=?, status='assigned', assigned_at=?, rider_fee_rate=? WHERE id=?",
            (rider_id, ts, rider["fee_rate"], order_id))
        if old_rider and old_rider != rider_id:
            rider_release_if_idle(conn, old_rider)
        if rider["status"] != "busy":
            conn.execute("UPDATE riders SET status='busy' WHERE id=?", (rider_id,))
    publish("order_assigned")
    return jsonify(ok=True, order=serialize_order(get_order(conn, order_id)))


@app.route("/api/admin/orders/<int:order_id>/cancel", methods=["POST"])
@require_role("admin")
def api_admin_cancel(order_id):
    data = request.get_json(silent=True) or {}
    try:
        reason = clean_text(data.get("reason", ""), 200, "취소 사유") or "관리자 취소"
    except ValueError as e:
        return err(str(e), 400)
    conn = get_db()
    ts = now_str()
    with tx(conn):
        row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not row:
            return err("콜을 찾을 수 없습니다.", 404)
        if row["status"] == "cancelled":
            return err("이미 취소된 콜입니다.", 409)
        if row["status"] == "delivered":
            return err("전달 완료된 콜은 취소할 수 없습니다.", 409)
        conn.execute(
            "UPDATE orders SET status='cancelled', cancelled_at=?, cancel_reason=?, cancelled_by='admin' WHERE id=?",
            (ts, reason, order_id))
        add_transaction(conn, row["store_id"], "refund", row["delivery_fee"],
                        f"콜 #{order_id} 취소 환불", order_id)
        rider_release_if_idle(conn, row["rider_id"])
    publish("order_cancelled")
    return jsonify(ok=True, order=serialize_order(get_order(conn, order_id)))


@app.route("/api/admin/stores", methods=["GET"])
@require_role("admin")
def api_admin_stores():
    conn = get_db()
    rows = conn.execute(
        "SELECT s.*, b.name AS branch_name,"
        " (SELECT COUNT(*) FROM orders o WHERE o.store_id=s.id) AS order_count,"
        " (SELECT COUNT(*) FROM orders o WHERE o.store_id=s.id AND o.status IN ('received','assigned','picked_up')) AS active_orders"
        " FROM stores s LEFT JOIN branches b ON b.id=s.branch_id ORDER BY s.id ASC").fetchall()
    out = []
    for r in rows:
        out.append({"id": r["id"], "username": r["username"], "name": r["name"],
                    "owner_name": r["owner_name"], "phone": r["phone"], "address": r["address"],
                    "balance": r["balance"], "active": bool(r["active"]),
                    "must_change_password": bool(r["must_change_password"]),
                    "created_at": r["created_at"], "order_count": r["order_count"],
                    "branch_id": r["branch_id"], "branch_name": r["branch_name"] or "",
                    "active_orders": r["active_orders"]})
    return jsonify(ok=True, stores=out)


@app.route("/api/admin/stores", methods=["POST"])
@require_role("admin")
def api_admin_create_store():
    data = request.get_json(silent=True) or {}
    try:
        username = validate_username(data.get("username"), "상점 아이디")
        name = clean_text(data.get("name"), 60, "상점명", required=True)
        owner_name = clean_text(data.get("owner_name"), 40, "대표자명")
        phone = validate_phone(data.get("phone"), "연락처")
        address = clean_text(data.get("address"), 200, "주소")
        password = validate_password(data.get("password"), "초기 비밀번호")
        initial_balance = parse_int(data.get("initial_balance", 0) or 0, "초기 예치금", 0, 100000000)
        branch_id = parse_int(data.get("branch_id"), "소속 지사", 1) if data.get("branch_id") not in (None, "") else None
    except ValueError as e:
        return err(str(e), 400)
    conn = get_db()
    ts = now_str()
    try:
        with tx(conn):
            if conn.execute("SELECT 1 FROM stores WHERE username=?", (username,)).fetchone():
                raise ValueError("이미 사용 중인 상점 아이디입니다.")
            if branch_id is None:
                first = conn.execute("SELECT id FROM branches ORDER BY id ASC LIMIT 1").fetchone()
                branch_id = first["id"] if first else None
            if not conn.execute("SELECT 1 FROM branches WHERE id=?", (branch_id,)).fetchone():
                raise ValueError("선택한 지사를 찾을 수 없습니다.")
            cur = conn.execute(
                "INSERT INTO stores(username,password_hash,name,owner_name,phone,address,balance,active,must_change_password,created_at,branch_id)"
                " VALUES(?,?,?,?,?,?,?,1,1,?,?)",
                (username, generate_password_hash(password, method="scrypt"), name, owner_name, phone,
                 address, initial_balance, ts, branch_id))
            sid = cur.lastrowid
            if initial_balance > 0:
                conn.execute(
                    "INSERT INTO transactions(store_id,order_id,type,amount,balance_after,note,created_at)"
                    " VALUES(?,NULL,'charge',?,?,?,?)",
                    (sid, initial_balance, initial_balance, "상점 개설 초기 예치금", ts))
    except ValueError as e:
        return err(str(e), 400)
    return jsonify(ok=True, store_id=sid), 201


@app.route("/api/admin/stores/<int:store_id>", methods=["PATCH"])
@require_role("admin")
def api_admin_update_store(store_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    row = conn.execute("SELECT * FROM stores WHERE id=?", (store_id,)).fetchone()
    if not row:
        return err("상점을 찾을 수 없습니다.", 404)
    try:
        name = clean_text(data.get("name", row["name"]), 60, "상점명", required=True)
        owner_name = clean_text(data.get("owner_name", row["owner_name"]), 40, "대표자명")
        phone = validate_phone(data.get("phone", row["phone"]), "연락처")
        address = clean_text(data.get("address", row["address"]), 200, "주소")
        active = 1 if data.get("active", row["active"]) in (1, True, "1", "true", "on") else 0
        new_password = data.get("password")
        if new_password not in (None, ""):
            validate_password(new_password, "새 비밀번호")
        branch_id = row["branch_id"]
        if data.get("branch_id") not in (None, ""):
            branch_id = parse_int(data.get("branch_id"), "소속 지사", 1)
            if not conn.execute("SELECT 1 FROM branches WHERE id=?", (branch_id,)).fetchone():
                raise ValueError("선택한 지사를 찾을 수 없습니다.")
    except ValueError as e:
        return err(str(e), 400)
    if new_password not in (None, ""):
        conn.execute(
            "UPDATE stores SET name=?, owner_name=?, phone=?, address=?, active=?, branch_id=?, password_hash=?, must_change_password=1 WHERE id=?",
            (name, owner_name, phone, address, active, branch_id,
             generate_password_hash(new_password, method="scrypt"), store_id))
    else:
        conn.execute("UPDATE stores SET name=?, owner_name=?, phone=?, address=?, active=?, branch_id=? WHERE id=?",
                     (name, owner_name, phone, address, active, branch_id, store_id))
    return jsonify(ok=True)


@app.route("/api/admin/stores/<int:store_id>/charge", methods=["POST"])
@require_role("admin")
def api_admin_charge_store(store_id):
    data = request.get_json(silent=True) or {}
    try:
        amount = parse_int(data.get("amount"), "충전 금액", 1000, 50000000)
        note = clean_text(data.get("note", ""), 120, "메모") or "예치금 충전"
    except ValueError as e:
        return err(str(e), 400)
    conn = get_db()
    with tx(conn):
        row = conn.execute("SELECT * FROM stores WHERE id=?", (store_id,)).fetchone()
        if not row:
            return err("상점을 찾을 수 없습니다.", 404)
        bal = add_transaction(conn, store_id, "charge", amount, note)
    return jsonify(ok=True, balance=bal)


@app.route("/api/admin/riders", methods=["GET"])
@require_role("admin")
def api_admin_riders():
    conn = get_db()
    today = today_str()
    approval = request.args.get("approval", "").strip()
    sql = ("SELECT r.*, b.name AS branch_name FROM riders r LEFT JOIN branches b ON b.id=r.branch_id")
    args = []
    if approval in APPROVAL_LABELS:
        sql += " WHERE r.approval_status=?"
        args.append(approval)
    sql += " ORDER BY CASE r.approval_status WHEN 'pending' THEN 0 ELSE 1 END, r.id ASC"
    rows = conn.execute(sql, args).fetchall()
    out = []
    for r in rows:
        t = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(COALESCE(rider_net_payout, rider_payout, 0)),0) AS payout FROM orders"
            " WHERE rider_id=? AND status='delivered' AND substr(delivered_at,1,10)=?",
            (r["id"], today)).fetchone()
        active = conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE rider_id=? AND status IN ('assigned','picked_up')",
            (r["id"],)).fetchone()["c"]
        out.append({"id": r["id"], "username": r["username"], "name": r["name"], "phone": r["phone"],
                    "status": r["status"], "status_label": RIDER_STATUS_LABELS.get(r["status"], r["status"]),
                    "fee_rate": r["fee_rate"], "active": bool(r["active"]),
                    "must_change_password": bool(r["must_change_password"]),
                    "created_at": r["created_at"], "today_delivered": t["c"] or 0,
                    "today_payout": t["payout"] or 0, "active_orders": active,
                    "branch_id": r["branch_id"], "branch_name": r["branch_name"] or "",
                    "approval_status": r["approval_status"],
                    "approval_label": APPROVAL_LABELS.get(r["approval_status"], r["approval_status"]),
                    "rejection_reason": r["rejection_reason"],
                    "insurance_company": r["insurance_company"],
                    "insurance_policy_no": r["insurance_policy_no"],
                    "insurance_expiry": r["insurance_expiry"],
                    "has_insurance_doc": bool(r["insurance_doc_path"]),
                    "insurance_doc_name": r["insurance_doc_name"],
                    "insurance_uploaded_at": r["insurance_uploaded_at"],
                    "insurance_type": r["insurance_type"],
                    "insurance_type_label": INSURANCE_TYPE_LABELS.get(r["insurance_type"], r["insurance_type"]),
                    "hourly_insurance_active": bool(r["hourly_insurance_active"]),
                    "vehicle_plate": r["vehicle_plate"]})
    return jsonify(ok=True, riders=out)


@app.route("/api/admin/riders", methods=["POST"])
@require_role("admin")
def api_admin_create_rider():
    data = request.get_json(silent=True) or {}
    try:
        username = validate_username(data.get("username"), "라이더 아이디")
        name = clean_text(data.get("name"), 40, "이름", required=True)
        phone = validate_phone(data.get("phone"), "연락처")
        fee_rate = parse_float(data.get("fee_rate", 20), "수수료율", 0, 50)
        if fee_rate > 100:
            raise ValueError("수수료율은 0~50% 범위로 입력해 주세요.")
        password = validate_password(data.get("password"), "초기 비밀번호")
        branch_id = parse_int(data.get("branch_id"), "소속 지사", 1) if data.get("branch_id") not in (None, "") else None
    except ValueError as e:
        return err(str(e), 400)
    conn = get_db()
    try:
        with tx(conn):
            if conn.execute("SELECT 1 FROM riders WHERE username=?", (username,)).fetchone():
                raise ValueError("이미 사용 중인 라이더 아이디입니다.")
            if branch_id is None:
                first = conn.execute("SELECT id FROM branches ORDER BY id ASC LIMIT 1").fetchone()
                branch_id = first["id"] if first else None
            if not conn.execute("SELECT 1 FROM branches WHERE id=?", (branch_id,)).fetchone():
                raise ValueError("선택한 지사를 찾을 수 없습니다.")
            cur = conn.execute(
                "INSERT INTO riders(username,password_hash,name,phone,status,fee_rate,active,must_change_password,created_at,branch_id,approval_status)"
                " VALUES(?,?,?,?,'offline',?,1,1,?,?,'approved')",
                (username, generate_password_hash(password, method="scrypt"), name, phone,
                 round(fee_rate, 2), now_str(), branch_id))
            rid = cur.lastrowid
    except ValueError as e:
        return err(str(e), 400)
    return jsonify(ok=True, rider_id=rid), 201


@app.route("/api/admin/riders/<int:rider_id>", methods=["PATCH"])
@require_role("admin")
def api_admin_update_rider(rider_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    row = conn.execute("SELECT * FROM riders WHERE id=?", (rider_id,)).fetchone()
    if not row:
        return err("라이더를 찾을 수 없습니다.", 404)
    try:
        name = clean_text(data.get("name", row["name"]), 40, "이름", required=True)
        phone = validate_phone(data.get("phone", row["phone"]), "연락처")
        fee_rate = parse_float(data.get("fee_rate", row["fee_rate"]), "수수료율", 0, 50)
        active = 1 if data.get("active", row["active"]) in (1, True, "1", "true", "on") else 0
        status = str(data.get("status", row["status"]))
        if status not in RIDER_STATUS_LABELS:
            raise ValueError("상태 값이 올바르지 않습니다.")
        new_password = data.get("password")
        if new_password not in (None, ""):
            validate_password(new_password, "새 비밀번호")
        branch_id = row["branch_id"]
        if data.get("branch_id") not in (None, ""):
            branch_id = parse_int(data.get("branch_id"), "소속 지사", 1)
            if not conn.execute("SELECT 1 FROM branches WHERE id=?", (branch_id,)).fetchone():
                raise ValueError("선택한 지사를 찾을 수 없습니다.")
    except ValueError as e:
        return err(str(e), 400)

    active_orders = conn.execute(
        "SELECT COUNT(*) AS c FROM orders WHERE rider_id=? AND status IN ('assigned','picked_up')",
        (rider_id,)).fetchone()["c"]
    if active_orders > 0 and row["status"] == "busy" and (status != "busy" or not active):
        return err("배정된 콜이 남아 있어 상태를 변경할 수 없습니다. 콜을 완료·재배차·취소한 뒤 다시 시도해 주세요.", 409)
    if not active and status == "busy":
        status = "offline"
    with tx(conn):
        if new_password not in (None, ""):
            conn.execute(
                "UPDATE riders SET name=?, phone=?, fee_rate=?, active=?, status=?, branch_id=?, password_hash=?, must_change_password=1 WHERE id=?",
                (name, phone, round(fee_rate, 2), active, status, branch_id,
                 generate_password_hash(new_password, method="scrypt"), rider_id))
        else:
            conn.execute(
                "UPDATE riders SET name=?, phone=?, fee_rate=?, active=?, status=?, branch_id=? WHERE id=?",
                (name, phone, round(fee_rate, 2), active, status, branch_id, rider_id))
    publish("rider_updated")
    return jsonify(ok=True)


@app.route("/api/admin/pricing", methods=["GET"])
@require_role("admin")
def api_admin_pricing_get():
    return jsonify(ok=True, pricing=pricing_list())


@app.route("/api/admin/pricing", methods=["PUT"])
@require_role("admin")
def api_admin_pricing_put():
    data = request.get_json(silent=True) or {}
    items = data.get("pricing")
    if not isinstance(items, dict) or not items:
        return err("수정할 요금 항목이 없습니다.", 400)
    conn = get_db()
    updates = []
    for key, raw in items.items():
        if key not in PRICING_RANGES:
            return err(f"알 수 없는 요금 항목입니다: {key}", 400)
        lo, hi = PRICING_RANGES[key]
        try:
            val = parse_float(raw, key, lo, hi)
        except ValueError:
            return err(f"{key} 값은 {lo}~{hi} 범위의 숫자로 입력해 주세요.", 400)
        if key in ("base_fee", "extra_per_100m", "waiting_per_10min", "heavy_surcharge",
                   "stair_per_floor", "out_of_area_surcharge"):
            if float(val).is_integer() is False and abs(val - round(val)) > 1e-9:
                return err(f"{key} 값은 정수로 입력해 주세요.", 400)
            val = int(round(val))
        updates.append((float(val), key))
    with tx(conn):
        for val, key in updates:
            conn.execute("UPDATE pricing SET value=? WHERE key=?", (val, key))
    return jsonify(ok=True, pricing=pricing_list(conn))


@app.route("/api/admin/settings", methods=["GET"])
@require_role("admin")
def api_admin_settings_get():
    return jsonify(ok=True, settings=get_settings())


@app.route("/api/admin/settings", methods=["PUT"])
@require_role("admin")
def api_admin_settings_put():
    data = request.get_json(silent=True) or {}
    try:
        fee = parse_int(data.get("hourly_insurance_fee_per_call"), "시간제보험료(콜당)", 0, 100000)
    except ValueError as e:
        return err(str(e), 400)
    auto = 1 if data.get("hourly_auto_approve") in (True, 1, "1", "true", "on", "True") else 0
    conn = get_db()
    ts = now_str()
    with tx(conn):
        conn.execute("INSERT INTO settings(key,value,updated_at) VALUES('hourly_insurance_fee_per_call',?,?)"
                     " ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                     (str(fee), ts))
        conn.execute("INSERT INTO settings(key,value,updated_at) VALUES('hourly_auto_approve',?,?)"
                     " ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                     (str(auto), ts))
    return jsonify(ok=True, settings=get_settings(conn))


@app.route("/api/admin/summary/daily")
@require_role("admin")
def api_admin_daily():
    days = min(max(parse_int(request.args.get("days", 7), "days", 1, 31), 1), 31)
    return jsonify(ok=True, daily=daily_summary(get_db(), days))


# ---------------------------------------------------------------------------
# 관리자: 지사 관리 · 라이더 등록 승인 · 보험 가입증명서
# ---------------------------------------------------------------------------
@app.route("/api/admin/branches", methods=["GET"])
@require_role("admin")
def api_admin_branches():
    conn = get_db()
    rows = conn.execute("SELECT * FROM branches ORDER BY id ASC").fetchall()
    out = []
    for r in rows:
        sc = conn.execute("SELECT COUNT(*) AS c FROM stores WHERE branch_id=?", (r["id"],)).fetchone()["c"]
        rc = conn.execute("SELECT COUNT(*) AS c FROM riders WHERE branch_id=?", (r["id"],)).fetchone()["c"]
        ab = conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE branch_id=? AND status IN ('received','assigned','picked_up')",
            (r["id"],)).fetchone()["c"]
        out.append({"id": r["id"], "name": r["name"], "region": r["region"],
                    "manager_name": r["manager_name"], "phone": r["phone"],
                    "status": r["status"],
                    "status_label": BRANCH_STATUS_LABELS.get(r["status"], r["status"]),
                    "created_at": r["created_at"], "store_count": sc, "rider_count": rc,
                    "active_orders": ab})
    return jsonify(ok=True, branches=out)


@app.route("/api/admin/branches", methods=["POST"])
@require_role("admin")
def api_admin_create_branch():
    data = request.get_json(silent=True) or {}
    try:
        name = clean_text(data.get("name"), 60, "지사명", required=True)
        region = clean_text(data.get("region"), 120, "담당 구역", required=True)
        manager_name = clean_text(data.get("manager_name"), 40, "지사장명", required=True)
        phone = validate_phone(data.get("phone"), "연락처", required=True)
        status = str(data.get("status", "active"))
        if status not in BRANCH_STATUS_LABELS:
            raise ValueError("지사 상태 값이 올바르지 않습니다.")
    except ValueError as e:
        return err(str(e), 400)
    conn = get_db()
    try:
        with tx(conn):
            if conn.execute("SELECT 1 FROM branches WHERE name=?", (name,)).fetchone():
                raise ValueError("이미 같은 이름의 지사가 있습니다.")
            cur = conn.execute(
                "INSERT INTO branches(name,region,manager_name,phone,status,created_at) VALUES(?,?,?,?,?,?)",
                (name, region, manager_name, phone, status, now_str()))
            bid = cur.lastrowid
    except ValueError as e:
        return err(str(e), 400)
    publish("branch_created")
    return jsonify(ok=True, branch_id=bid), 201


@app.route("/api/admin/branches/<int:branch_id>", methods=["PATCH"])
@require_role("admin")
def api_admin_update_branch(branch_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    row = conn.execute("SELECT * FROM branches WHERE id=?", (branch_id,)).fetchone()
    if not row:
        return err("지사를 찾을 수 없습니다.", 404)
    try:
        name = clean_text(data.get("name", row["name"]), 60, "지사명", required=True)
        region = clean_text(data.get("region", row["region"]), 120, "담당 구역", required=True)
        manager_name = clean_text(data.get("manager_name", row["manager_name"]), 40, "지사장명", required=True)
        phone = validate_phone(data.get("phone", row["phone"]), "연락처", required=True)
        status = str(data.get("status", row["status"]))
        if status not in BRANCH_STATUS_LABELS:
            raise ValueError("지사 상태 값이 올바르지 않습니다.")
        if conn.execute("SELECT 1 FROM branches WHERE name=? AND id!=?", (name, branch_id)).fetchone():
            raise ValueError("이미 같은 이름의 지사가 있습니다.")
    except ValueError as e:
        return err(str(e), 400)
    conn.execute("UPDATE branches SET name=?, region=?, manager_name=?, phone=?, status=? WHERE id=?",
                 (name, region, manager_name, phone, status, branch_id))
    return jsonify(ok=True)


@app.route("/api/admin/riders/<int:rider_id>/approve", methods=["POST"])
@require_role("admin")
def api_admin_rider_approve(rider_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM riders WHERE id=?", (rider_id,)).fetchone()
    if not row:
        return err("라이더를 찾을 수 없습니다.", 404)
    if row["approval_status"] == "approved" and not (row["insurance_type"] == "hourly" and not row["hourly_insurance_active"]):
        return err("이미 승인된 라이더입니다.", 409)
    if row["insurance_type"] == "personal" and not row["insurance_doc_path"]:
        return err("유상운송보험 가입증명서가 제출되지 않아 승인할 수 없습니다.", 400)
    with tx(conn):
        if row["insurance_type"] == "hourly":
            conn.execute(
                "UPDATE riders SET approval_status='approved', rejection_reason='', active=1,"
                " hourly_insurance_active=1 WHERE id=?", (rider_id,))
        else:
            conn.execute("UPDATE riders SET approval_status='approved', rejection_reason='', active=1 WHERE id=?",
                         (rider_id,))
    publish("rider_approved")
    return jsonify(ok=True, status="approved")


@app.route("/api/admin/riders/<int:rider_id>/reject", methods=["POST"])
@require_role("admin")
def api_admin_rider_reject(rider_id):
    data = request.get_json(silent=True) or {}
    try:
        reason = clean_text(data.get("reason", ""), 200, "반려 사유", required=True)
    except ValueError as e:
        return err(str(e), 400)
    conn = get_db()
    row = conn.execute("SELECT * FROM riders WHERE id=?", (rider_id,)).fetchone()
    if not row:
        return err("라이더를 찾을 수 없습니다.", 404)
    if row["approval_status"] == "rejected":
        return err("이미 반려된 라이더입니다.", 409)
    active_orders = conn.execute(
        "SELECT COUNT(*) AS c FROM orders WHERE rider_id=? AND status IN ('assigned','picked_up')",
        (rider_id,)).fetchone()["c"]
    if active_orders > 0:
        return err("진행 중인 콜이 있어 반려할 수 없습니다. 콜을 완료·재배차·취소한 뒤 다시 시도해 주세요.", 409)
    with tx(conn):
        conn.execute(
            "UPDATE riders SET approval_status='rejected', rejection_reason=?, status='offline',"
            " hourly_insurance_active=0 WHERE id=?",
            (reason, rider_id))
    publish("rider_rejected")
    return jsonify(ok=True, status="rejected")


@app.route("/api/admin/riders/<int:rider_id>/insurance-doc")
@require_role("admin")
def api_admin_rider_insurance_doc(rider_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM riders WHERE id=?", (rider_id,)).fetchone()
    if not row or not row["insurance_doc_path"]:
        return err("제출된 유상운송보험 가입증명서가 없습니다.", 404)
    base = os.path.realpath(UPLOAD_DIR)
    stored = os.path.basename(row["insurance_doc_path"])
    target = os.path.realpath(os.path.join(base, stored))
    if not (target == base or target.startswith(base + os.sep)) or not os.path.isfile(target):
        return err("가입증명서 파일을 찾을 수 없습니다.", 404)
    ext = target.rsplit(".", 1)[-1].lower()
    mime = row["insurance_doc_mime"] or INSURANCE_TYPES.get(ext, "application/octet-stream")
    download = request.args.get("download") == "1"
    resp = send_file(target, mimetype=mime, as_attachment=download,
                     download_name=row["insurance_doc_name"] or "유상운송보험_가입증명서." + ext)
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/api/admin/stream")
def api_admin_stream():
    sess = read_session()
    if not sess or sess.get("role") != "admin":
        return err("관리자 로그인이 필요합니다.", 401)
    q = queue.Queue(maxsize=50)
    with _subs_lock:
        _subs.add(q)

    def gen():
        started = time.time()
        try:
            yield "retry: 5000\n\n"
            while time.time() - started < 55:
                try:
                    payload = q.get(timeout=12)
                    yield f"data: {payload}\n\n"
                except queue.Empty:
                    yield ": ping\n\n"
        finally:
            with _subs_lock:
                _subs.discard(q)

    resp = Response(gen(), mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["X-Accel-Buffering"] = "no"
    return resp


# ---------------------------------------------------------------------------
# Channel integrations (배민 · 쿠팡이츠 · 요기요 · 땡겨요)
# ---------------------------------------------------------------------------
def _secret_cipher_key():
    return hmac.new(SECRET_KEY, b"bbdl-integration-secret-v1", hashlib.sha256).digest()


def _keystream(length):
    key = _secret_cipher_key()
    out = b""
    i = 0
    while len(out) < length:
        out += hashlib.sha256(key + i.to_bytes(4, "big")).digest()
        i += 1
    return out[:length]


def encrypt_secret(secret):
    raw = secret.encode("utf-8")
    x = bytes(a ^ b for a, b in zip(raw, _keystream(len(raw))))
    return base64.urlsafe_b64encode(x).decode("ascii")


def decrypt_secret(enc):
    x = base64.urlsafe_b64decode(enc.encode("ascii"))
    raw = bytes(a ^ b for a, b in zip(x, _keystream(len(x))))
    return raw.decode("utf-8")


def secret_hash(secret):
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def ensure_integrations(conn, store_id):
    ts = now_str()
    for ch in EXTERNAL_CHANNELS:
        conn.execute(
            "INSERT OR IGNORE INTO channel_integrations(store_id,channel,created_at,updated_at) VALUES(?,?,?,?)",
            (store_id, ch, ts, ts))
    return conn.execute(
        "SELECT * FROM channel_integrations WHERE store_id=? ORDER BY id ASC", (store_id,)).fetchall()


def serialize_integration(row):
    return {
        "channel": row["channel"],
        "channel_label": CHANNEL_LABELS[row["channel"]],
        "channel_short": CHANNEL_SHORT[row["channel"]],
        "merchant_ext_id": row["merchant_ext_id"],
        "enabled": bool(row["enabled"]),
        "has_secret": bool(row["webhook_secret_hash"]),
        "secret_last4": row["webhook_secret_last4"],
        "updated_at": row["updated_at"],
    }


def integrations_payload(conn, store_id):
    with tx(conn):
        rows = ensure_integrations(conn, store_id)
    return [serialize_integration(r) for r in rows]


def update_integration(conn, store_id, channel, data):
    if channel not in EXTERNAL_CHANNELS:
        raise ValueError("지원하지 않는 연동 채널입니다.")
    if not conn.execute("SELECT 1 FROM stores WHERE id=?", (store_id,)).fetchone():
        raise LookupError("상점을 찾을 수 없습니다.")
    with tx(conn):
        ensure_integrations(conn, store_id)
        row = conn.execute("SELECT * FROM channel_integrations WHERE store_id=? AND channel=?",
                           (store_id, channel)).fetchone()
        merchant_ext_id = clean_text(data.get("merchant_ext_id", row["merchant_ext_id"]), 64, "외부 매장 ID")
        raw_enabled = data.get("enabled", row["enabled"])
        enabled = 1 if raw_enabled in (1, True, "1", "true", "on", "True") else 0
        if enabled and not row["webhook_secret_hash"]:
            raise ValueError("연동을 활성화하려면 연동 시크릿 키를 먼저 발급해 주세요.")
        conn.execute("UPDATE channel_integrations SET merchant_ext_id=?, enabled=?, updated_at=? WHERE id=?",
                     (merchant_ext_id, enabled, now_str(), row["id"]))
        row = conn.execute("SELECT * FROM channel_integrations WHERE id=?", (row["id"],)).fetchone()
    return serialize_integration(row)


def rotate_integration_secret(conn, store_id, channel):
    if channel not in EXTERNAL_CHANNELS:
        raise ValueError("지원하지 않는 연동 채널입니다.")
    if not conn.execute("SELECT 1 FROM stores WHERE id=?", (store_id,)).fetchone():
        raise LookupError("상점을 찾을 수 없습니다.")
    secret = f"bbdl_{channel}_{secrets.token_hex(24)}"
    with tx(conn):
        ensure_integrations(conn, store_id)
        row = conn.execute("SELECT * FROM channel_integrations WHERE store_id=? AND channel=?",
                           (store_id, channel)).fetchone()
        conn.execute(
            "UPDATE channel_integrations SET webhook_secret_hash=?, webhook_secret_enc=?,"
            " webhook_secret_last4=?, updated_at=? WHERE id=?",
            (secret_hash(secret), encrypt_secret(secret), secret[-4:], now_str(), row["id"]))
    return secret


def create_webhook_order(conn, integration, channel, payload):
    """Validate a webhook payload and register the order (idempotent by external_order_id)."""
    try:
        external_order_id = clean_text(payload.get("external_order_id"), 64, "외부 주문번호", required=True)
        pickup_address = clean_text(payload.get("pickup_address"), 200, "픽업지 주소", required=True)
        pickup_detail = clean_text(payload.get("pickup_detail", ""), 100, "픽업지 상세")
        dropoff_address = clean_text(payload.get("dropoff_address"), 200, "도착지 주소", required=True)
        dropoff_detail = clean_text(payload.get("dropoff_detail", ""), 100, "도착지 상세")
        customer_phone = validate_phone(payload.get("customer_phone"), "고객 연락처", required=True)
        payment_method = str(payload.get("payment_method", "prepaid")).strip()
        if payment_method not in PAYMENT_LABELS:
            raise ValueError("결제 방식이 올바르지 않습니다. (prepaid/collect/paid)")
        product_price = parse_int(payload.get("product_price", 0) or 0, "상품가", 0, 10000000)
        request_note = clean_text(payload.get("request_note", ""), 450, "요청사항")
        distance_km = None
        if payload.get("distance_km") not in (None, ""):
            distance_km = round(parse_float(payload.get("distance_km"), "거리", 0.01, 100), 2)
        is_test = 1 if payload.get("is_test") in (True, 1, "1", "true", "True") else 0
        if payload.get("delivery_fee") not in (None, ""):
            delivery_fee = parse_int(payload.get("delivery_fee"), "배달료", 1000, 500000)
            fee_mode = "manual"
        else:
            if distance_km is None:
                raise ValueError("distance_km 또는 delivery_fee 중 하나는 필요합니다.")
            delivery_fee = calc_auto_fee(distance_km, get_pricing(conn))
            fee_mode = "auto"
    except ValueError as e:
        return {"ok": False, "error": str(e)}, 400

    store_id = integration["store_id"]
    if is_test:
        request_note = ("[연동 테스트] " + request_note).strip()[:500]

    ts = now_str()
    try:
        with tx(conn):
            existing = conn.execute(
                "SELECT id FROM orders WHERE store_id=? AND channel=? AND external_order_id=?",
                (store_id, channel, external_order_id)).fetchone()
            if existing:
                return {"ok": True, "duplicate": True, "order_id": existing["id"],
                        "channel": channel, "external_order_id": external_order_id}, 200
            store = conn.execute("SELECT * FROM stores WHERE id=?", (store_id,)).fetchone()
            if not store or not store["active"]:
                return {"ok": False, "error": "상점 계정이 비활성화되었습니다."}, 403
            if not is_test and store["balance"] < delivery_fee:
                return {"ok": False, "error": "상점 예치금이 부족하여 주문을 접수할 수 없습니다."}, 409
            cur = conn.execute(
                "INSERT INTO orders(store_id,pickup_address,pickup_detail,dropoff_address,dropoff_detail,"
                "customer_phone,payment_method,product_price,distance_km,fee_mode,delivery_fee,request_note,"
                "channel,external_order_id,is_test,branch_id,status,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'received',?)",
                (store_id, pickup_address, pickup_detail, dropoff_address, dropoff_detail,
                 customer_phone, payment_method, product_price, distance_km, fee_mode, delivery_fee,
                 request_note, channel, external_order_id, is_test, store["branch_id"], ts))
            order_id = cur.lastrowid
            if not is_test:
                add_transaction(conn, store_id, "order_fee", -delivery_fee,
                                f"{CHANNEL_LABELS[channel]} 주문 #{order_id} 배달료 차감", order_id)
    except sqlite3.IntegrityError:
        existing = conn.execute(
            "SELECT id FROM orders WHERE store_id=? AND channel=? AND external_order_id=?",
            (store_id, channel, external_order_id)).fetchone()
        if existing:
            return {"ok": True, "duplicate": True, "order_id": existing["id"],
                    "channel": channel, "external_order_id": external_order_id}, 200
        return {"ok": False, "error": "주문 등록 중 충돌이 발생했습니다."}, 409
    publish("order_created")
    return {"ok": True, "duplicate": False, "order_id": order_id, "channel": channel,
            "external_order_id": external_order_id, "is_test": bool(is_test)}, 201


def process_webhook(conn, channel, raw, api_key, signature, query_store):
    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception:
        return {"ok": False, "error": "JSON 본문을 해석할 수 없습니다."}, 400
    if not isinstance(payload, dict):
        return {"ok": False, "error": "JSON 객체 본문이 필요합니다."}, 400
    integration = None
    if query_store not in (None, ""):
        try:
            sid = parse_int(query_store, "store", 1)
        except ValueError as e:
            return {"ok": False, "error": str(e)}, 400
        integration = conn.execute(
            "SELECT * FROM channel_integrations WHERE store_id=? AND channel=?", (sid, channel)).fetchone()
    if integration is None:
        mid = str(payload.get("merchant_ext_id", "") or "").strip()
        if mid:
            integration = conn.execute(
                "SELECT * FROM channel_integrations WHERE channel=? AND merchant_ext_id=? LIMIT 1",
                (channel, mid)).fetchone()
    if integration is None:
        return {"ok": False, "error": "해당 채널에 연동된 상점을 찾을 수 없습니다."}, 404
    if not integration["enabled"]:
        return {"ok": False, "error": "비활성화된 채널 연동입니다."}, 403
    if not integration["webhook_secret_hash"]:
        return {"ok": False, "error": "연동 시크릿이 발급되지 않았습니다. 연동 관리에서 시크릿 키를 발급해 주세요."}, 403
    verified = False
    if api_key and hmac.compare_digest(secret_hash(api_key), integration["webhook_secret_hash"]):
        verified = True
    if not verified and signature:
        try:
            secret = decrypt_secret(integration["webhook_secret_enc"])
        except Exception:
            secret = ""
        provided = signature.strip()
        if provided.lower().startswith("sha256="):
            provided = provided[7:]
        expected = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest() if secret else ""
        if expected and hmac.compare_digest(provided.lower(), expected.lower()):
            verified = True
    if not verified:
        return {"ok": False, "error": "웹훅 인증에 실패했습니다. X-API-Key 또는 X-Signature(sha256=HMAC-SHA256)를 확인해 주세요."}, 401
    return create_webhook_order(conn, integration, channel, payload)


def run_integration_test(conn, store_id, channel, base_url):
    """Send a real test order to the public webhook endpoint to verify the full flow."""
    if channel not in EXTERNAL_CHANNELS:
        return {"ok": False, "error": "지원하지 않는 연동 채널입니다."}, 400
    row = conn.execute("SELECT * FROM channel_integrations WHERE store_id=? AND channel=?",
                       (store_id, channel)).fetchone()
    if not row or not conn.execute("SELECT 1 FROM stores WHERE id=?", (store_id,)).fetchone():
        return {"ok": False, "error": "상점 또는 연동 정보를 찾을 수 없습니다."}, 404
    if not row["enabled"]:
        return {"ok": False, "error": "연동을 먼저 활성화해 주세요."}, 400
    if not row["webhook_secret_hash"]:
        return {"ok": False, "error": "연동 시크릿 키를 먼저 발급해 주세요."}, 400
    secret = decrypt_secret(row["webhook_secret_enc"])
    ext_id = f"TEST-{channel.upper()}-{int(time.time())}-{secrets.token_hex(2).upper()}"
    payload = {
        "event": "order.created",
        "external_order_id": ext_id,
        "merchant_ext_id": row["merchant_ext_id"],
        "pickup_address": "서울 서대문구 북아현로 87",
        "pickup_detail": "별별딜리버리 본사",
        "dropoff_address": "서울 마포구 월드컵북로 400",
        "dropoff_detail": "연동 테스트 도착지",
        "customer_phone": "010-1234-5678",
        "payment_method": "prepaid",
        "product_price": 15000,
        "distance_km": 2.4,
        "request_note": f"{CHANNEL_LABELS[channel]} 연동 테스트 주문",
        "is_test": True,
    }
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    url = f"{base_url.rstrip('/')}/api/integrations/{channel}/webhook?store={store_id}"
    headers = {"Content-Type": "application/json", "X-API-Key": secret, "X-Signature": "sha256=" + sig}
    result = None
    status = None
    via = "http"
    try:
        req = urllib.request.Request(url, data=raw, method="POST", headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            status = resp.status
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        status = e.code
        try:
            result = json.loads(e.read().decode("utf-8"))
        except Exception:
            result = {"ok": False, "error": f"웹훅 응답 오류 (HTTP {e.code})"}
    except Exception:
        # No reachable HTTP listener (e.g. local test client): run the same webhook processor directly
        via = "direct"
        result, status = process_webhook(conn, channel, raw, secret, "sha256=" + sig, str(store_id))
    return {"ok": bool(result.get("ok")), "status": status, "via": via,
            "webhook_url": url, "payload": payload, "result": result}, 200 if result.get("ok") else 502


@app.route("/api/integrations/<channel>/webhook", methods=["POST"])
def api_webhook(channel):
    if channel not in EXTERNAL_CHANNELS:
        return err("지원하지 않는 채널입니다.", 404)
    raw = request.get_data(cache=False) or b""
    if len(raw) > 64 * 1024:
        return err("요청 본문이 너무 큽니다.", 413)
    result, status = process_webhook(
        get_db(), channel, raw,
        request.headers.get("X-API-Key", ""),
        request.headers.get("X-Signature", ""),
        request.args.get("store", ""))
    return jsonify(result), status


# --- 상점용 연동 관리 -------------------------------------------------------
@app.route("/api/store/integrations")
@require_role("store")
def api_store_integrations():
    conn = get_db()
    return jsonify(ok=True, store_id=g.user["id"], store_name=g.user["name"],
                   integrations=integrations_payload(conn, g.user["id"]))


@app.route("/api/store/integrations/<channel>", methods=["PUT"])
@require_role("store")
def api_store_integration_update(channel):
    data = request.get_json(silent=True) or {}
    try:
        item = update_integration(get_db(), g.user["id"], channel, data)
    except LookupError as e:
        return err(str(e), 404)
    except ValueError as e:
        return err(str(e), 400)
    return jsonify(ok=True, integration=item)


@app.route("/api/store/integrations/<channel>/rotate-secret", methods=["POST"])
@require_role("store")
def api_store_integration_rotate(channel):
    try:
        secret = rotate_integration_secret(get_db(), g.user["id"], channel)
    except LookupError as e:
        return err(str(e), 404)
    except ValueError as e:
        return err(str(e), 400)
    return jsonify(ok=True, channel=channel, secret=secret,
                   integrations=integrations_payload(get_db(), g.user["id"]))


@app.route("/api/store/integrations/<channel>/test", methods=["POST"])
@require_role("store")
def api_store_integration_test(channel):
    result, status = run_integration_test(get_db(), g.user["id"], channel, request.host_url)
    return jsonify(result), status


# --- 관리자용 연동 관리 -----------------------------------------------------
@app.route("/api/admin/stores/<int:store_id>/integrations")
@require_role("admin")
def api_admin_integrations(store_id):
    conn = get_db()
    store = conn.execute("SELECT * FROM stores WHERE id=?", (store_id,)).fetchone()
    if not store:
        return err("상점을 찾을 수 없습니다.", 404)
    return jsonify(ok=True, store_id=store_id, store_name=store["name"],
                   integrations=integrations_payload(conn, store_id))


@app.route("/api/admin/stores/<int:store_id>/integrations/<channel>", methods=["PUT"])
@require_role("admin")
def api_admin_integration_update(store_id, channel):
    data = request.get_json(silent=True) or {}
    try:
        item = update_integration(get_db(), store_id, channel, data)
    except LookupError as e:
        return err(str(e), 404)
    except ValueError as e:
        return err(str(e), 400)
    return jsonify(ok=True, integration=item)


@app.route("/api/admin/stores/<int:store_id>/integrations/<channel>/rotate-secret", methods=["POST"])
@require_role("admin")
def api_admin_integration_rotate(store_id, channel):
    try:
        secret = rotate_integration_secret(get_db(), store_id, channel)
    except LookupError as e:
        return err(str(e), 404)
    except ValueError as e:
        return err(str(e), 400)
    return jsonify(ok=True, channel=channel, secret=secret,
                   integrations=integrations_payload(get_db(), store_id))


@app.route("/api/admin/stores/<int:store_id>/integrations/<channel>/test", methods=["POST"])
@require_role("admin")
def api_admin_integration_test(store_id, channel):
    result, status = run_integration_test(get_db(), store_id, channel, request.host_url)
    return jsonify(result), status


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------
@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify(ok=False, error="요청한 API를 찾을 수 없습니다."), 404
    return render_template("portal.html", business=BUSINESS, pricing=pricing_list(get_db()),
                           role="portal", not_found=True), 404


@app.errorhandler(405)
def method_not_allowed(e):
    return jsonify(ok=False, error="허용되지 않은 요청 방식입니다."), 405


@app.errorhandler(413)
def too_large(e):
    return jsonify(ok=False, error="업로드 파일이 너무 큽니다. 유상운송보험 가입증명서는 5MB 이하만 가능합니다."), 413


@app.errorhandler(500)
def server_error(e):
    if request.path.startswith("/api/"):
        return jsonify(ok=False, error="서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."), 500
    return "서버 오류가 발생했습니다.", 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
