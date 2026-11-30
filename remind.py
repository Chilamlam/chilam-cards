"""每日提醒：查 Supabase 里 7 天内到期的优惠、30 天内的年费日，用 WxPusher 推微信。

只用标准库。由 .github/workflows/daily-remind.yml 每天定时跑。
需要的仓库 Secrets（Settings → Secrets and variables → Actions）：
  SUPABASE_URL、SUPABASE_KEY、WXPUSHER_APP_TOKEN、WXPUSHER_UID（多个 UID 用英文逗号隔开）
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import date

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
WXPUSHER_TOKEN = os.environ.get("WXPUSHER_APP_TOKEN", "")
WXPUSHER_UIDS = [u.strip() for u in os.environ.get("WXPUSHER_UID", "").split(",") if u.strip()]


def sb_get(table):
    url = SUPABASE_URL + "/rest/v1/" + table + "?select=*"
    req = urllib.request.Request(url, method="GET")
    req.add_header("apikey", SUPABASE_KEY)
    req.add_header("Authorization", "Bearer " + SUPABASE_KEY)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())


def days_left(d):
    if not d:
        return None
    try:
        return (date.fromisoformat(str(d)[:10]) - date.today()).days
    except ValueError:
        return None


def main():
    if not all([SUPABASE_URL, SUPABASE_KEY, WXPUSHER_TOKEN, WXPUSHER_UIDS]):
        print("缺少必要的环境变量，跳过")
        return
    cards = {c["id"]: c for c in sb_get("cards")}
    perks = sb_get("card_perks")
    lines = []
    for p in perks:
        d = days_left(p.get("expires_at"))
        if d is not None and 0 <= d <= 7:
            card = cards.get(p.get("card_id"), {})
            when = "今天到期" if d == 0 else "%d 天后到期" % d
            lines.append("· %s（%s）：%s，%s" % (card.get("name", "未知卡"), card.get("issuer", ""), p["title"], when))
    for c in cards.values():
        d = days_left(c.get("annual_fee_date"))
        if d is not None and 0 <= d <= 30:
            when = "就是今天" if d == 0 else "%d 天后" % d
            lines.append("· %s 年费日%s（%s）" % (c.get("name", "未知卡"), when, c.get("annual_fee_date")))
    if not lines:
        print("没有即将到期的事项，今天不推送")
        return
    content = "我的卡 · 到期提醒\n" + "\n".join(lines)
    summary = lines[0][:90]
    payload = json.dumps(
        {
            "appToken": WXPUSHER_TOKEN,
            "content": content,
            "summary": summary,
            "contentType": 1,
            "uids": WXPUSHER_UIDS,
        }
    ).encode()
    req = urllib.request.Request(
        "https://wxpusher.zjiecode.com/api/send/message",
        data=payload,
        method="POST",
    )
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        print("WxPusher HTTP 错误：%s %s" % (e.code, e.read().decode()[:200]))
        return
    # 整体成功 ≠ 单个成功：逐条看 data[].code（见 chilam-club-web wxpusher.py 的注释）。
    ok = [d["uid"] for d in result.get("data", []) if d.get("code") == 1000]
    bad = [(d.get("uid"), d.get("status")) for d in result.get("data", []) if d.get("code") != 1000]
    print("推送成功 %d 个 UID：%s" % (len(ok), ok))
    if bad:
        print("推送失败：%s" % bad)


if __name__ == "__main__":
    main()
