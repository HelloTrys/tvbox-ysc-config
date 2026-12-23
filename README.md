# 影视仓配置聚合仓库（TVBox Config Aggregator）

![配置状态](https://img.shields.io/endpoint?url=https%3A%2F%2Ftv.471223.xyz%2Foutput%2Fshield.json)
![更新频率](https://img.shields.io/badge/%E6%9B%B4%E6%96%B0-%E6%AF%8F%E5%A4%A9%202%20%E6%AC%A1-blue)

聚合 **肥猫、饭太硬、王二小、老刘备、小马、讴歌（欧歌）、4K小盒子、小盒子单仓、拾光多仓、挺好分享多仓** 等多个影视仓 / TVBox 配置，通过 **GitHub Actions 每天自动更新两次**，产物部署在 Cloudflare Pages、自有域名 `tv.471223.xyz` 下，供影视仓、TVBox、OK影视等软件直接拉取。

> 所有配置均来自互联网公开分享，版权归原作者所有；本仓库仅做聚合与镜像，仅供学习交流，请勿商用。

---

## 一、直接使用（推荐）

把下面任一地址填入 App 的「设置 → 配置地址」即可，直播源地址、节目单（EPG）地址、代理等选填项**留空**，不要填，以免覆盖配置内自带内容。

| 类型 | 地址 | 说明 |
| --- | --- | --- |
| **精简单仓（推荐，打开快）** | `https://tv.471223.xyz/lite.json` | 只留 150 个常用可搜索站点 + 豆瓣推荐、推送，解析 20 个 |
| **完整单仓** | `https://tv.471223.xyz/single.json` | 所有成功源合并，约 400 个站点 |
| **多仓订阅** | `https://tv.471223.xyz/multi.json` | App 内可在各源之间切换 |

> 上面是短地址，实际文件在 `output/` 目录下（如 `https://tv.471223.xyz/output/single.json`），两种写法等价。站点数量会随上游源增减略有浮动，以实际拉取为准。

### 单独使用某一个源

| 源 | 地址 |
| --- | --- |
| 肥猫 | `https://tv.471223.xyz/output/feimao.json` |
| 王二小 | `https://tv.471223.xyz/output/wangerxiao.json` |
| 老刘备 | `https://tv.471223.xyz/output/laoliubei.json` |
| 小马 | `https://tv.471223.xyz/output/xiaoma.json` |
| 讴歌 | `https://tv.471223.xyz/output/ouge.json` |
| 4K小盒子 | `https://tv.471223.xyz/output/4k.json` |
| 小盒子单仓 | `https://tv.471223.xyz/output/xiaohezi.json` |
| 拾光多仓 | `https://tv.471223.xyz/output/shiguang.json` |
| 挺好分享多仓 | `https://tv.471223.xyz/output/tinghao.json` |

> 饭太硬源当前抓取失败、无缓存，未进入聚合结果，暂无独立文件；其余源的状态见下一节，状态表每次自动更新时刷新。

## 二、源可用性状态

<!-- STATUS_START -->
> 🔄 最近更新：2026-12-23 04:15:36（北京时间） · 成功 **9/10** 个源

| 配置源 | 状态 | 使用地址 |
| --- | --- | --- |
| 肥猫 | ✅ 成功 | `http://肥猫.net/tv` |
| 饭太硬 | ❌ 失败 | HTTPConnectionPool(host='www.xn--sss604efuw.xyz', port=80... |
| 王二小 | ✅ 成功 | `https://d.kstore.dev/download/9280/wex.json` |
| 老刘备 | ✅ 成功 | `https://raw.liucn.cc/box/m.json` |
| 小马 | ✅ 成功 | `https://szyyds.cn/tv/x.json` |
| 讴歌 | 📦 缓存 | 上次成功配置（本次更新未抓到，沿用缓存） |
| 4K小盒子 | ✅ 成功 | `http://xhztv.top/4k.json` |
| 小盒子单仓 | ✅ 成功 | `http://xhztv.top/xhz` |
| 拾光多仓 | ✅ 成功 | `http://xmbjm.fh4u.org/dc.txt` |
| 挺好分享多仓 | ✅ 成功 | `http://ztha.top/TVBox/GYCK.json` |
<!-- STATUS_END -->

## 三、聚合规则（和上游原配置的区别）

合并成单仓时，生成脚本会做以下处理，每次自动更新都会重新执行，不会被上游覆盖回去：

- **文件名全英文**：`single.json` / `lite.json` / `multi.json` 及各源独立文件，避免部分软件对中文文件名兼容不好。
- **显示名只留纯文字**：站点、解析等名称去掉 emoji 和装饰符号，只保留中英文、数字和空格；引流广告名改回功能本名（如豆瓣推荐、推送、解析），功能本身保留。
- **站点去重**：同一站点被多个源重复收录时只留一个（按 api + ext + jar 判定）。
- **站点 jar 归属**：每个 csp 站点写入所属源的 spider jar（站点 `jar` 字段，相对路径按源配置地址解析成绝对地址），聚合后各站仍能找到自己的爬虫包，不再共用顶层那一份。
- **砍掉失效站点**：爬虫包（jar）是相对路径的站点合并后地址失效、加载只会等超时，自动剔除；直播里的相对路径同理。
- **精简版**：`lite.json` 只保留豆瓣推荐、推送和前 150 个可搜索站点，解析只留前 20 个，文件约为完整版的三分之一，打开更快。
- **固定壁纸**：壁纸为自有域名下的固定动漫图 `https://tv.471223.xyz/output/wallpaper.jpg`（16:9 原图），客户端下载一次即可缓存，不再每次打开拉随机图。
- **直播暂时关闭**：直播组代码在生成脚本中注释保留、输出为空，需要恢复时取消注释即可，不用重新找源。
- **紧凑输出**：聚合文件以压缩 JSON 写出，减小体积、加快拉取。

## 四、仓库结构

```
tvbox-ysc-config/
├── .github/workflows/update.yml   # GitHub Actions 自动更新工作流
├── config/sources.json            # 配置源列表（主地址 + 备用地址），可自行增删改
├── scripts/update.py              # 核心更新脚本（下载→校验→合并→落盘→更新状态）
├── _redirects                     # Cloudflare Pages 短地址（/single.json、/lite.json、/multi.json）
├── output/                        # 更新产物（由脚本自动生成并提交）
│   ├── lite.json                  # 精简单仓（150 站，推荐）
│   ├── single.json                # 完整单仓（约 400 站）
│   ├── multi.json                 # 多仓聚合订阅
│   ├── wallpaper.jpg              # 固定壁纸原图（16:9）
│   ├── shield.json                # shields.io 状态徽章数据
│   ├── status.json                # 各源更新状态（机器可读）
│   └── feimao.json / wangerxiao.json / ...  # 各源独立配置
├── requirements.txt
└── README.md
```

## 五、自动更新机制

- 默认每天 **北京时间 10:00 和 22:00** 自动更新一次（UTC 02:00 / 14:00）。
- 推送 `config/`、`scripts/`、`requirements.txt` 的变更也会触发更新；也可在 **Actions → Auto Update TVBox Configs → Run workflow** 手动触发。
- 更新结果自动提交回 `main` 分支，Cloudflare Pages 随即重新部署，README 状态表与徽章同步刷新。
- 工作流使用内置 `GITHUB_TOKEN`，无需配置任何密钥；自动提交只改 `output/` 与 README 状态区，不会循环触发。

## 六、自定义配置源

编辑 `config/sources.json` 即可增删配置源或更换地址：

```json
{
  "id": "mysource",
  "name": "我的源",
  "urls": [
    "https://example.com/tv",
    "https://backup.example.com/tv"
  ]
}
```

- `id`：输出文件名（建议英文小写）。
- `name`：在多仓订阅与状态表中展示的名字。
- `urls`：依次尝试的地址列表，第一个成功的会被使用；可按"主地址在前、备用在后"排列。
- 修改后推送到 `main` 分支即会自动触发一次更新。

## 七、本地手动更新（可选）

```bash
pip install -r requirements.txt
REPO=HelloTrys/tvbox-ysc-config python scripts/update.py
```

## 八、脚本特性

- **中文域名自动转 punycode**：避免 DNS 解析失败。
- **多地址回退**：每个源按顺序尝试主/备用地址，单个地址失败不影响其他源；抓取失败时沿用上次成功缓存（状态表标注为「缓存」）。
- **智能重试**：仅对超时、连接错误、空响应等瞬态问题退避重试；4xx/5xx 等确定性失败直接跳过。
- **兼容多仓订阅**：既支持单仓（含 sites 字段），也支持多仓订阅（顶层 urls 数组）格式。
- **反爬兼容**：使用简洁 UA（部分接口对完整浏览器 UA 下发挑战页），自动剔除 JSON 内嵌的 `//` 注释，兼容未转义控制字符。
- **状态可视化**：每次更新自动刷新 README 状态表与 shields.io 徽章。
- **部分成功可用**：只要有一个源成功就产出可用订阅，失败源记录在 `status.json` 与 README 状态表。

## 九、常见问题

- **打开加载慢，清缓存就快？** 站点多、海报和旧配置缓存堆积时，电视端读取缓存本身就慢。优先换用精简版 `lite.json`；换链接或大更新后清一次缓存，**从第二次打开**开始判断速度，第一次要重新下载建缓存。配置文件没有权限让软件每次打开自动清缓存，那只能在软件设置里找。
- **壁纸不显示？** 先清一次缓存重新打开；壁纸是固定图，正常显示后会被缓存。随机图接口在部分客户端会因跳转或体积被拒，所以这里用固定图。
- **没有直播？** 直播功能当前在生成脚本中注释关闭（代码保留），输出的 `lives` 为空，属预期行为。
- **某个源一直失败？** 大部分源做了地区/频率限制，GitHub Actions 与本地网络环境不同，可能某个环境能访问、另一个不能。脚本会按 `urls` 顺序自动尝试所有备用地址，只把成功的写入。
- **自动提交会不会死循环？** 不会，见第五节。

## 十、免责声明

本项目仅用于学习、测试与个人使用；聚合的接口资源来自互联网公开分享，版权归原作者所有。若涉及侵权，请联系删除相应内容。
