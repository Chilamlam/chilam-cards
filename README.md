# chilam-cards — 我的卡

轻量卡管理小应用：记下自己的卡和每张卡的优惠到期日，到期前微信提醒。
跑在 [Layero](https://layero.ru) 免费版上，数据存在 Supabase。

## 它是什么

- 一个网页：加卡（卡名、发卡方、类型、地区、币种、年费日、备注），每张卡下面加优惠（名称、说明、到期日），到期天数自动算好，过期标红。
- 每天早上 07:30（北京时间）：GitHub Actions 跑 `remind.py`，7 天内到期的优惠、30 天内的年费日，用 WxPusher 推到微信。
- 只有一个密码 gate（`APP_PASSWORD`），没有多用户系统。

## 部署步骤（只做一次）

1. **建表**：Supabase Dashboard → SQL Editor，粘贴 `supabase.sql` 运行。
2. **Layero 上建项目**：Import from repository 选这个仓库，`main` 分支即生产环境。
   首次部署不用 `layero.json`，让它自动识别 Flask；如果启动失败再按日志加。
3. **Layero 环境变量**（项目 → Environment variables）：
   - `SUPABASE_URL`：Supabase 项目地址，如 `https://xxxx.supabase.co`
   - `SUPABASE_KEY`：Supabase 的 **service_role** key（服务端用，绕过 RLS，不要填 anon key）
   - `APP_PASSWORD`：打开这个应用要输的密码，自己定一个
4. **GitHub 仓库 Secrets**（Settings → Secrets and variables → Actions），给每日提醒用：
   - `SUPABASE_URL`、`SUPABASE_KEY`：同上
   - `WXPUSHER_APP_TOKEN`：WxPusher 应用的 appToken
   - `WXPUSHER_UID`：你的 WxPusher UID（多个用英文逗号隔开）

## 本地跑

```bash
pip install -r requirements.txt
SUPABASE_URL=... SUPABASE_KEY=... APP_PASSWORD=... python app.py
```

打开 http://127.0.0.1:8000 ，输密码进入。

## 限制（Layero 免费版）

- 256MB 内存、0.25 vCPU：这个应用很轻（Flask + 标准库），够用。
- 15 分钟没人访问就休眠，下次打开等 ~20 秒唤醒；每月约 200 小时在线时长。
- 单次响应最多 60 秒：这里没有重计算，不会碰到。
- 定时任务不能跑在 Layero 里（它只在有人访问时才运行），所以每日提醒放在 GitHub Actions。
