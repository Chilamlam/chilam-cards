"""chilam-cards — 轻量卡管理小应用 (Flask + Supabase)。

只做一件事：记下自己的卡和每张卡的优惠到期日，到期前提醒。
数据存在 Supabase（PostgREST，纯标准库 urllib 调用，不引额外依赖）。
每日提醒由 .github/workflows/daily-remind.yml 跑 remind.py 发微信（WxPusher）。

环境变量（都在 Layero 项目 → Environment variables 里设，不要进仓库）：
  SUPABASE_URL   Supabase 项目地址，如 https://xxxx.supabase.co
  SUPABASE_KEY   Supabase service_role key（服务端用，绕过 RLS，绝不暴露给浏览器）
  APP_PASSWORD   打开这个应用要输的密码（你自己定一个）
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from functools import wraps

from flask import Flask, redirect, render_template_string, request, session, url_for

app = Flask(__name__)

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
# 会话签名：从 APP_PASSWORD 稳定派生，重启后登录态不丢；不额外要一个 SECRET_KEY。
app.secret_key = hashlib.sha256(
    ("chilam-cards:" + (APP_PASSWORD or "unconfigured")).encode()
).hexdigest()


# ---------------------------------------------------------------- Supabase ----
def _sb(method, table, params=None, data=None):
    """最小 PostgREST 客户端。未配置时返回 (None, '未配置')。"""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return None, "未配置 SUPABASE_URL / SUPABASE_KEY"
    url = SUPABASE_URL + "/rest/v1/" + table
    if params:
        url += "?" + urllib.parse.urlencode(params)
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("apikey", SUPABASE_KEY)
    req.add_header("Authorization", "Bearer " + SUPABASE_KEY)
    req.add_header("Content-Type", "application/json")
    if method == "POST":
        req.add_header("Prefer", "return=representation")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode()
            return (json.loads(raw) if raw else []), None
    except urllib.error.HTTPError as e:
        return None, "Supabase %s：%s" % (e.code, e.read().decode()[:200])
    except Exception as e:  # noqa: BLE001 - 展示给管理员看
        return None, "连接 Supabase 失败：%s" % e


def get_cards():
    rows, err = _sb("GET", "cards", {"select": "*", "order": "created_at.asc"})
    return rows or [], err


def get_perks():
    rows, err = _sb("GET", "card_perks", {"select": "*", "order": "expires_at.asc"})
    return rows or [], err


def days_left(d):
    """到期日（YYYY-MM-DD）距今天的天数；空或非法返回 None。"""
    if not d:
        return None
    try:
        return (date.fromisoformat(str(d)[:10]) - date.today()).days
    except ValueError:
        return None


# ------------------------------------------------------------------ 登录 ----
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("authed"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)

    return wrapper


@app.route("/health")
def health():
    return {"ok": True}


@app.route("/login", methods=["GET", "POST"])
def login():
    if not APP_PASSWORD:
        return render_template_string(SETUP_PAGE, missing="APP_PASSWORD"), 200
    error = ""
    if request.method == "POST":
        if request.form.get("password", "") == APP_PASSWORD:
            session["authed"] = True
            return redirect(url_for("index"))
        error = "密码不对"
    return render_template_string(LOGIN_PAGE, error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ------------------------------------------------------------------ 主页 ----
@app.route("/")
@login_required
def index():
    cards, err_cards = get_cards()
    perks, err_perks = get_perks()
    err = err_cards or err_perks
    by_card = {}
    for p in perks:
        by_card.setdefault(p.get("card_id"), []).append(p)
    return render_template_string(
        INDEX_PAGE, cards=cards, by_card=by_card, err=err, days_left=days_left
    )


@app.route("/cards/add", methods=["POST"])
@login_required
def add_card():
    data = {
        "name": request.form.get("name", "").strip(),
        "issuer": request.form.get("issuer", "").strip(),
        "kind": request.form.get("kind", "信用卡"),
        "region": request.form.get("region", "").strip(),
        "currency": request.form.get("currency", "").strip().upper() or None,
        "annual_fee_date": request.form.get("annual_fee_date") or None,
        "notes": request.form.get("notes", "").strip() or None,
    }
    if not data["name"]:
        return redirect(url_for("index"))
    _sb("POST", "cards", data=data)
    return redirect(url_for("index"))


@app.route("/cards/<cid>/delete", methods=["POST"])
@login_required
def delete_card(cid):
    _sb("DELETE", "cards", {"id": "eq." + cid})
    return redirect(url_for("index"))


@app.route("/perks/add", methods=["POST"])
@login_required
def add_perk():
    data = {
        "card_id": request.form.get("card_id"),
        "title": request.form.get("title", "").strip(),
        "detail": request.form.get("detail", "").strip() or None,
        "expires_at": request.form.get("expires_at") or None,
    }
    if not data["card_id"] or not data["title"]:
        return redirect(url_for("index"))
    _sb("POST", "card_perks", data=data)
    return redirect(url_for("index"))


@app.route("/perks/<pid>/delete", methods=["POST"])
@login_required
def delete_perk(pid):
    _sb("DELETE", "card_perks", {"id": "eq." + pid})
    return redirect(url_for("index"))


# ------------------------------------------------------------------ 模板 ----
BASE_CSS = """
body{font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;
  max-width:720px;margin:0 auto;padding:20px 16px 60px;color:#222}
h1{font-size:22px} h2{font-size:17px;margin:28px 0 8px}
.card{border:1px solid #ddd;border-radius:10px;padding:14px;margin:12px 0}
.perk{display:flex;justify-content:space-between;gap:8px;padding:6px 0;
  border-top:1px dashed #e5e5e5;font-size:14px}
.badge{display:inline-block;padding:1px 8px;border-radius:20px;font-size:12px;
  background:#eef6ee;color:#2a7a2a}
.badge.soon{background:#fdf1e7;color:#b25e09}
.badge.over{background:#fdeaea;color:#b3261e}
form.inline{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}
input,select{padding:7px 9px;border:1px solid #ccc;border-radius:6px;font-size:14px}
button{padding:7px 14px;border:0;border-radius:6px;background:#222;color:#fff;
  font-size:14px;cursor:pointer}
button.danger{background:#fff;color:#b3261e;border:1px solid #e0b4b4;padding:2px 8px}
.err{background:#fdeaea;border:1px solid #f2c1c1;border-radius:8px;padding:10px;
  margin:12px 0;font-size:14px}
.muted{color:#888;font-size:13px}
a{color:#555}
"""

SETUP_PAGE = (
    "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
    "<title>chilam-cards</title><style>" + BASE_CSS + "</style></head><body>"
    "<h1>chilam-cards 还没配好</h1>"
    "<p>缺环境变量 <b>{{ missing }}</b>。在 Layero 项目 → Environment variables 里设置：</p>"
    "<p>SUPABASE_URL、SUPABASE_KEY、APP_PASSWORD（打开应用要输的密码，你自己定）。</p>"
    "<p class='muted'>数据库表先在 Supabase SQL Editor 里跑一遍仓库里的 supabase.sql。</p>"
    "</body></html>"
)

LOGIN_PAGE = (
    "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
    "<title>登录 · chilam-cards</title><style>" + BASE_CSS + "</style></head><body>"
    "<h1>我的卡</h1>"
    "{% if error %}<div class='err'>{{ error }}</div>{% endif %}"
    "<form method='post'><input type='password' name='password' placeholder='密码' autofocus>"
    " <button>进入</button></form>"
    "</body></html>"
)

INDEX_PAGE = (
    "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
    "<title>我的卡 · chilam-cards</title><style>" + BASE_CSS + "</style></head><body>"
    "<h1>我的卡 <span style='float:right;font-size:13px'><a href='/logout'>退出</a></span></h1>"
    "{% if err %}<div class='err'>{{ err }}</div>{% endif %}"
    "{% for c in cards %}"
    "<div class='card'><b>{{ c.name }}</b> "
    "<span class='muted'>{{ c.issuer }} · {{ c.kind }} · {{ c.region }}"
    "{% if c.currency %} · {{ c.currency }}{% endif %}</span>"
    "{% if c.annual_fee_date %}<br><span class='muted'>年费日 {{ c.annual_fee_date }}"
    "{% set d = days_left(c.annual_fee_date) %}"
    "{% if d is not none %}（{% if d < 0 %}已过 {{ -d }} 天{% elif d == 0 %}就是今天{% else %}还有 {{ d }} 天{% endif %}）{% endif %}"
    "</span>{% endif %}"
    "{% if c.notes %}<br><span class='muted'>{{ c.notes }}</span>{% endif %}"
    "{% for p in by_card.get(c.id, []) %}"
    "<div class='perk'><span>{{ p.title }}"
    "{% if p.detail %}<span class='muted'> — {{ p.detail }}</span>{% endif %}</span>"
    "<span>{% set d = days_left(p.expires_at) %}"
    "{% if p.expires_at %}"
    "<span class='badge {% if d is not none and d < 0 %}over{% elif d is not none and d <= 7 %}soon{% endif %}'>"
    "{% if d is not none %}{% if d < 0 %}已过期 {{ -d }} 天{% elif d == 0 %}今天到期{% else %}{{ d }} 天后到期{% endif %}"
    "{% else %}{{ p.expires_at }}{% endif %}</span>{% endif %}"
    " <form method='post' action='/perks/{{ p.id }}/delete' style='display:inline'>"
    "<button class='danger'>删</button></form></span></div>"
    "{% endfor %}"
    "<form class='inline' method='post' action='/perks/add'>"
    "<input type='hidden' name='card_id' value='{{ c.id }}'>"
    "<input name='title' placeholder='优惠名称，如：开卡礼' required>"
    "<input name='detail' placeholder='说明（可选）'>"
    "<input type='date' name='expires_at' title='到期日'>"
    "<button>加优惠</button></form>"
    "<form method='post' action='/cards/{{ c.id }}/delete' style='margin-top:8px'>"
    "<button class='danger'>删除这张卡</button></form></div>"
    "{% else %}<p class='muted'>还没有卡，先在下面加一张。</p>{% endfor %}"
    "<h2>加一张卡</h2>"
    "<form class='inline' method='post' action='/cards/add'>"
    "<input name='name' placeholder='卡名，如：ZA Bank' required>"
    "<input name='issuer' placeholder='发卡方，如：众安银行'>"
    "<select name='kind'><option>信用卡</option><option>借记卡</option>"
    "<option>礼品卡</option><option>虚拟卡</option><option>其他</option></select>"
    "<input name='region' placeholder='地区，如：香港'>"
    "<input name='currency' placeholder='币种，如：HKD' maxlength='3'>"
    "<input type='date' name='annual_fee_date' title='年费日'>"
    "<input name='notes' placeholder='备注（可选）'>"
    "<button>保存</button></form>"
    "</body></html>"
)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
