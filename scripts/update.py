#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
影视仓 / TVBox 配置自动更新脚本
=================================
功能：
  1. 读取 config/sources.json 中的配置源列表
  2. 对每个源依次尝试"主线 + 备用"多个地址，自动做中文域名 punycode 转换
  3. 校验返回内容是否为合法的 TVBox/影视仓 单仓配置（包含 sites/spiders/lives 等字段）
     或 多仓订阅（顶层含 urls 数组）
  4. 将每个源的最新配置保存到 output/<id>.json
  5. 生成多仓订阅文件 output/multi.json（可直接填进影视仓的"订阅"或"多仓"）
  6. 生成聚合单仓 output/single.json（所有源 sites/lives/parses 合并去重）
  7. 生成 shields 徽章 output/shield.json，并把各源状态写回 README
兼容：本脚本同时兼容 GitHub Actions 自动运行 与 本地手动运行。
在 GitHub Actions 中，环境变量 GITHUB_REPOSITORY 会被自动注入（格式 owner/repo），
用于拼出多仓订阅里指向本仓库 raw 文件的完整 URL。
用法：
  python scripts/update.py
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.parse

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(ROOT, "config", "sources.json")
OUTPUT_DIR = os.path.join(ROOT, "output")

DEFAULT_REPO = "YOUR_USERNAME/tvbox-ysc-config"  # 本地运行时的占位仓库名，GitHub Actions 会自动覆盖

# 注意：部分接口的反爬会针对"完整 Chrome UA"下发挑战页，反而用简洁 UA 能正常返回 JSON
USER_AGENT = "Mozilla/5.0"

TIMEOUT = 15  # 单个地址超时（秒）
MAX_RETRIES = 2  # 单个地址最大尝试次数（仅对超时/连接类瞬态错误重试）
RETRY_BACKOFF = 2  # 重试基础等待秒数
URL_INTERVAL = 1.0  # 每个地址之间的小间隔秒数（降低被限流概率）
SOURCE_INTERVAL = 2  # 每个源之间的间隔秒数（降低被限流概率）

# 判定"像 TVBox 单仓配置"的顶层字段
TVBOX_KEYS = ("sites", "spiders", "lives", "store", "exts", "parses", "flags")
# 多仓订阅格式：顶层为 urls 数组
MULTI_KEYS = ("urls", "订阅")


def _strip_js_comments(text: str) -> str:
    """剔除 JSON 中内嵌的 // 行注释（部分接口会在字段后追加免责注释）。"""
    lines = text.split("\n")
    cleaned = [ln for ln in lines if not ln.lstrip().startswith("//")]
    return "\n".join(cleaned)


def parse_json_lenient(text: str):
    """宽容解析：去 BOM/空白、剔 // 注释后优先整体 json.loads；
    若接口返回了拼接的多段 JSON，取第一段有效对象。"""
    text = text.lstrip("\ufeff").strip()
    text = _strip_js_comments(text)
    try:
        # strict=False 允许字符串中出现未转义的控制字符（部分接口的 JSON 不规范）
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        # 兼容"返回了多个 JSON 拼接在一起"的接口
        decoder = json.JSONDecoder(strict=False)
        try:
            obj, _ = decoder.raw_decode(text)
            return obj
        except Exception:
            raise


def idn_encode(url: str) -> str:
    """将 URL 中的中文（国际化）域名转成 punycode，避免 DNS 解析失败。
    例如：http://www.饭太硬.com/tv -> http://www.xn--sss604efuw.com/tv
    """
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    try:
        encoded_host = host.encode("idna").decode("ascii")
    except Exception:
        encoded_host = host  # 已是 ascii 或转换失败，原样使用
    netloc = encoded_host
    if parsed.port:
        netloc = f"{encoded_host}:{parsed.port}"
    return urllib.parse.urlunsplit(
        (parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)
    )


def is_valid_tvbox_config(data) -> bool:
    """粗略校验：返回内容是否像 TVBox/影视仓 配置（单仓或多仓订阅）。"""
    if not isinstance(data, dict):
        return False
    if any(key in data for key in TVBOX_KEYS):
        return True
    # 多仓订阅格式：{"urls": [{"name":..., "url":...}, ...]}
    if "urls" in data and isinstance(data.get("urls"), list) and data["urls"]:
        return True
    return False


def _should_retry(err: Exception, resp_text_len: int = -1) -> bool:
    """判断失败是否值得重试：
    - 超时/连接类瞬态错误：重试
    - 空响应 / JSON 解析失败（疑似服务端反爬冷却）：重试（加长等待）
    - 4xx/5xx、返回了内容但结构不对（确定性失败）：不重试
    """
    if isinstance(err, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)):
        return True
    if isinstance(err, requests.exceptions.HTTPError):
        return False  # 4xx/5xx 为确定性失败
    if isinstance(err, json.JSONDecodeError):
        return True  # 空响应或非 JSON，可能是反爬/冷却，给一次机会
    if resp_text_len <= 0:
        return True  # 没有拿到任何内容
    return False


def fetch_config(url: str) -> dict:
    """抓取单个地址并解析为 JSON dict；失败时抛出异常。"""
    target = idn_encode(url)
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(
                target,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json,text/plain,*/*",
                },
                timeout=TIMEOUT,
                allow_redirects=True,
            )
            resp.raise_for_status()
            data = parse_json_lenient(resp.text)
            if not is_valid_tvbox_config(data):
                raise ValueError("返回内容不是 TVBox 配置（缺少 sites/spiders/lives 或 urls 字段）")
            return data
        except Exception as e:  # noqa: BLE001
            last_err = e
            text_len = len(getattr(resp, "text", "") or "") if "resp" in locals() else -1
            if _should_retry(e, text_len) and attempt < MAX_RETRIES:
                wait = RETRY_BACKOFF * attempt * 2
                print(f"      (第 {attempt} 次失败：{e}，{wait}s 后重试)")
                time.sleep(wait)
            else:
                break
    raise last_err


def resolve_jar_spec(spec, base_url):
    """把 jar 地址解析成绝对地址：相对路径按源配置 URL 解析，
    保留 ;md5; 后缀。已是 http(s) 的原样返回。"""
    if not spec or not isinstance(spec, str):
        return spec
    url, sep, md5 = spec.partition(";md5;")
    url = url.strip()
    if url and not url.startswith(("http://", "https://")) and base_url:
        url = urllib.parse.urljoin(idn_encode(base_url), url)
    return url + (sep + md5 if sep else "")


def _merge_list(fetched, field):
    """合并各源中的列表字段（lives/parses/doh 等），按 name/url 去重。"""
    seen = set()
    out = []
    for _sid, _name, data, _url in fetched:
        for item in data.get(field, []) or []:
            if isinstance(item, dict):
                ident = item.get("url") or item.get("name") or json.dumps(
                    item, ensure_ascii=False, sort_keys=True
                )
            else:
                ident = str(item)
            if ident in seen:
                continue
            seen.add(ident)
            out.append(item)
    return out



def clean_display_name(name, fallback=""):
    """显示名只留纯文字：去掉 emoji、装饰符号和标点，只保留中英文、数字和空格。"""
    text = re.sub(r"[^0-9A-Za-z\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]+", " ", str(name or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if text:
        return text
    fb = re.sub(r"[^0-9A-Za-z\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]+", " ", str(fallback or ""))
    return re.sub(r"\s+", " ", fb).strip()

def merge_configs(fetched):
    """把多个单仓配置合并成一个聚合单仓：
    - 以第一个成功源为基底（保留 spider/logo/wallpaper 等）
    - sites 按 key 去重，重复 key 加源 id 前缀
    - lives/parses/doh/rules/flags/exts 等列表合并去重
    fetched: [(sid, name, data_dict, source_url), ...]
    """
    if not fetched:
        return None
    _base_sid, base_name, base, _base_url = fetched[0]
    merged = {}
    skip = {"sites", "lives", "parses", "doh", "rules", "flags", "exts", "ads", "wallpaper", "logo"}
    for k, v in base.items():
        if k not in skip:
            merged[k] = v
    # 壁纸：用户提供的固定动漫图（原图未压缩，放在自己域名下，客户端可缓存）
    merged["wallpaper"] = (
        "https://tv.471223.xyz/output/wallpaper.jpg"
    )
    merged["warningText"] = (
        f"本配置由 {len(fetched)} 个公开源自动聚合（含{base_name}等），仅供学习交流，请勿商用"
    )

    seen_keys = set()
    sites = []
    for sid, _name, data, source_url in fetched:
        # 每个源有自己的 spider jar：聚合后顶层只剩基底源的一份，
        # 必须给 csp 站点写上所属源的 jar，否则绝大多数站找不到类。
        own_spider = resolve_jar_spec(data.get("spider"), source_url)
        for s in data.get("sites", []) or []:
            if not isinstance(s, dict):
                continue
            s = dict(s)
            if str(s.get("api") or "").startswith("csp_"):
                jar = s.get("jar")
                # 标记站点自带 jar：去重时仍按原语义区分（聚合补的 jar 不参与）
                s["_own_jar"] = jar
                if jar and not str(jar).startswith("./"):
                    # 站点自带 jar（相对路径按源配置解析；./ 开头的
                    # 保持原样，后面统一砍掉以维持精简）
                    s["jar"] = resolve_jar_spec(jar, source_url)
                elif not jar and own_spider:
                    s["jar"] = own_spider
            key = s.get("key")
            if key is None:
                key = json.dumps(s, ensure_ascii=False, sort_keys=True)
            new_key = key
            if key in seen_keys:
                new_key = f"{sid}_{key}"
            if new_key in seen_keys:
                continue
            seen_keys.add(new_key)
            if new_key != key:
                s = dict(s)
                s["key"] = new_key
            sites.append(s)

    # 清理源自带的引流广告名（只改显示名，不动 key/api，功能保留）：
    # 肥猫源把豆瓣站和推送站改名成「QQ频道：肥猫宝贝」，解析里也有「公众号：肥猫宝贝」
    cleaned_sites = []
    for s in sites:
        name = str(s.get("name") or "")
        if "QQ频道" in name or "肥猫宝贝" in name:
            s = dict(s)
            if s.get("key") == "豆瓣":
                s["name"] = "豆瓣推荐"
            elif s.get("key") == "push_agent":
                s["name"] = "推送"
            else:
                s["name"] = name.replace("QQ频道：肥猫宝贝", "").strip("┃ ") or s.get("key") or "站点"
        cleaned_sites.append(s)
    sites = cleaned_sites
    # 站点名只留纯文字，去掉 emoji 和装饰符号
    plain_sites = []
    for s in sites:
        s = dict(s)
        s["name"] = clean_display_name(s.get("name"), s.get("key") or "站点")
        plain_sites.append(s)
    sites = plain_sites
    # 同一站点被多个源重复收录时只留一个，减轻打开时的加载量
    seen_sites = set()
    unique_sites = []
    for s in sites:
        ext = s.get("ext")
        ext_key = ext if isinstance(ext, str) else json.dumps(ext, ensure_ascii=False, sort_keys=True)
        ident = (s.get("api"), ext_key, s.get("_own_jar"))
        if ident in seen_sites:
            continue
        seen_sites.add(ident)
        unique_sites.append(s)
    sites = unique_sites
    for s in sites:
        s.pop("_own_jar", None)
    # 砍掉爬虫包是相对路径的站点：合并后地址失效，加载/搜索时只会等超时
    sites = [s for s in sites if not str(s.get("jar") or "").startswith("./")]
    merged["sites"] = sites

    for field in ("lives", "parses", "doh", "rules", "flags", "exts"):
        merged[field] = _merge_list(fetched, field)

    # 解析接口里的引流名同样只改显示名
    cleaned_parses = []
    for item in merged.get("parses", []):
        if isinstance(item, dict) and "肥猫宝贝" in str(item.get("name") or ""):
            item = dict(item)
            item["name"] = "解析"
        cleaned_parses.append(item)
    merged["parses"] = cleaned_parses

    # 去掉相对路径的直播源（合并后指向不存在的本地文件，只会拖慢加载）
    merged["lives"] = [
        item for item in merged.get("lives", [])
        if not (isinstance(item, dict) and str(item.get("url") or "").startswith("./"))
    ]

    # 直播组、解析接口的名字同样只留纯文字
    for field in ("lives", "parses"):
        cleaned = []
        for item in merged.get(field, []):
            if isinstance(item, dict) and item.get("name"):
                item = dict(item)
                item["name"] = clean_display_name(item.get("name"), "直播" if field == "lives" else "解析")
            if isinstance(item, dict) and isinstance(item.get("channels"), list):
                item = dict(item)
                channels = []
                for ch in item["channels"]:
                    if isinstance(ch, dict) and ch.get("name"):
                        ch = dict(ch)
                        ch["name"] = clean_display_name(ch.get("name"), "直播")
                    channels.append(ch)
                item["channels"] = channels
            cleaned.append(item)
        merged[field] = cleaned

    # 直播功能先注释掉不显示（代码保留、不删除；想恢复就取消下面任一段的注释）
    # merged["lives"] = _merge_list(fetched, "lives")  # 全部直播组（综合直播/肥猫/咪咕/一起看等）
    # merged["lives"] = [
    #     {
    #         "name": "CCTV",
    #         "type": 0,
    #         "url": "https://cdn.jsdelivr.net/gh/best-fan/iptv-sources@master/cn_cctv.m3u8",
    #         "epg": "https://epg.112114.xyz/?ch={name}&date={date}",
    #         "logo": "https://epg.112114.xyz/logo/{name}.png",
    #     }
    # ]
    merged["lives"] = []

    return merged



def make_lite(merged, limit=150):
    """精简版：只留可搜索站点前 limit 个 + 豆瓣/推送等功能站，解析只留前 20 个，打开更快。"""
    lite = dict(merged)
    head = [s for s in merged.get("sites", []) if s.get("key") in ("豆瓣", "push_agent")]
    rest = [s for s in merged.get("sites", []) if s.get("searchable") == 1 and s not in head]
    lite["sites"] = (head + rest)[:limit]
    lite["parses"] = (merged.get("parses") or [])[:20]
    lite["warningText"] = "精简版配置（只留常用站点，打开更快），仅供学习交流，请勿商用"
    return lite

README_PATH = os.path.join(ROOT, "README.md")
STATUS_START = "<!-- STATUS_START -->"
STATUS_END = "<!-- STATUS_END -->"


def update_readme(status, ok_count, total):
    """把各源更新状态以表格形式写回 README（在 STATUS_START/END 标记之间）。"""
    if not os.path.exists(README_PATH):
        return
    with open(README_PATH, "r", encoding="utf-8") as f:
        readme = f.read()
    if STATUS_START not in readme or STATUS_END not in readme:
        return  # 未放置标记则不改动

    lines = []
    lines.append(f"> 🔄 最近更新：{status['updated_at']}（北京时间） · 成功 **{ok_count}/{total}** 个源")
    lines.append("")
    lines.append("| 配置源 | 状态 | 使用地址 |")
    lines.append("| --- | --- | --- |")
    for s in status["sources"]:
        if s.get("cached"):
            lines.append(f"| {s['name']} | 📦 缓存 | 上次成功配置（本次更新未抓到，沿用缓存） |")
        elif s["ok"]:
            lines.append(f"| {s['name']} | ✅ 成功 | `{s['used_url']}` |")
        else:
            err = (s.get("error") or "").replace("|", "/")
            if len(err) > 60:
                err = err[:57] + "..."
            lines.append(f"| {s['name']} | ❌ 失败 | {err} |")
    block = "\n".join(lines)

    prefix = readme.split(STATUS_START, 1)[0]
    suffix = readme.split(STATUS_END, 1)[1]
    new_readme = f"{prefix}{STATUS_START}\n{block}\n{STATUS_END}{suffix}"
    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(new_readme)


def write_badge(ok_count, total):
    """生成 shields.io endpoint 徽章 JSON。"""
    if total == 0 or ok_count == 0:
        color = "red"
    elif ok_count < total:
        color = "orange"
    else:
        color = "green"
    badge = {
        "schemaVersion": 1,
        "label": "TVBox 配置",
        "message": f"{ok_count}/{total} 可用",
        "color": color,
    }
    with open(os.path.join(OUTPUT_DIR, "shield.json"), "w", encoding="utf-8") as f:
        json.dump(badge, f, ensure_ascii=False, indent=2)


def main() -> int:
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 东八区时间，便于阅读
    tz = datetime.timezone(datetime.timedelta(hours=8))
    now_str = datetime.datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")

    # GitHub Actions 中自动注入 GITHUB_REPOSITORY=owner/repo
    repo = (
        os.environ.get("GITHUB_REPOSITORY")
        or os.environ.get("REPO")
        or DEFAULT_REPO
    )
    raw_base = os.environ.get("TVBOX_BASE_URL") or "https://tv.471223.xyz/output"

    status = {"updated_at": now_str, "repo": repo, "sources": []}
    subscriptions = []
    fetched = []  # [(sid, name, data_dict), ...] 用于聚合单仓

    ok_count = 0
    for src in cfg.get("sources", []):
        name = src.get("name", "未知")
        sid = src.get("id", name)
        urls = src.get("urls", [])

        entry = {"id": sid, "name": name, "ok": False, "used_url": None, "error": None}
        saved = False

        for url in urls:
            try:
                data = fetch_config(url)
                out_path = os.path.join(OUTPUT_DIR, f"{sid}.json")
                with open(out_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                entry["ok"] = True
                entry["used_url"] = url
                entry["error"] = None
                subscriptions.append(
                    {"name": name, "url": f"{raw_base}/{sid}.json"}
                )
                fetched.append((sid, name, data, url))
                ok_count += 1
                saved = True
                print(f"[OK]   {name} <- {url}")
                break
            except Exception as e:  # noqa: BLE001
                print(f"[FAIL] {name}  {url}  ->  {e}")
                entry["error"] = str(e)

            # 地址之间稍作间隔，避免被限流
            time.sleep(URL_INTERVAL)

        if not saved:
            # 所有地址都失败：尝试使用上一次成功抓取的缓存文件
            cache_path = os.path.join(OUTPUT_DIR, f"{sid}.json")
            if os.path.exists(cache_path):
                try:
                    with open(cache_path, "r", encoding="utf-8") as f:
                        cached = json.load(f)
                    if is_valid_tvbox_config(cached):
                        subscriptions.append(
                            {"name": name, "url": f"{raw_base}/{sid}.json"}
                        )
                        fetched.append((sid, name, cached, urls[0] if urls else None))
                        entry["ok"] = True
                        entry["cached"] = True
                        entry["used_url"] = "(缓存)"
                        ok_count += 1
                        saved = True
                        print(f"[CACHE] {name}  使用上次缓存配置")
                except Exception:
                    pass
            if not saved:
                entry["error"] = entry["error"] or "所有地址均失败"
                print(f"[FAIL] {name}  全部地址失败")
        status["sources"].append(entry)

        # 源之间稍作间隔，避免集中请求被限流
        time.sleep(SOURCE_INTERVAL)

    # 生成多仓订阅文件（影视仓"订阅/多仓"格式）
    sub_path = os.path.join(OUTPUT_DIR, "multi.json")
    with open(sub_path, "w", encoding="utf-8") as f:
        json.dump({"urls": subscriptions}, f, ensure_ascii=False, separators=(",", ":"))

    # 生成聚合单仓文件（把所有成功源的 sites/lives/parses 合并成一个单仓）
    merged = merge_configs(fetched)
    merged_path = os.path.join(OUTPUT_DIR, "single.json")
    if merged is not None:
        with open(merged_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, separators=(",", ":"))
        print(f"聚合单仓：{merged_path}（共 {len(merged.get('sites', []))} 个站点）")
        lite = make_lite(merged)
        lite_path = os.path.join(OUTPUT_DIR, "lite.json")
        with open(lite_path, "w", encoding="utf-8") as f:
            json.dump(lite, f, ensure_ascii=False, separators=(",", ":"))
        print(f"精简单仓：{lite_path}（共 {len(lite.get('sites', []))} 个站点）")

    # 清理旧的中文文件名（已改用英文名 multi.json / single.json，提高各软件兼容性）
    for legacy in ("多仓订阅.json", "单仓聚合.json"):
        legacy_path = os.path.join(OUTPUT_DIR, legacy)
        if os.path.exists(legacy_path):
            os.remove(legacy_path)

    # 生成更新状态文件（时间取全部抓取完成之后）
    status["updated_at"] = datetime.datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(OUTPUT_DIR, "status.json"), "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)

    # 生成 shields 徽章并更新 README 状态表
    total = len(cfg.get("sources", []))
    write_badge(ok_count, total)
    update_readme(status, ok_count, total)

    print("\n" + "=" * 50)
    print(f"本次更新：{ok_count}/{total} 个源成功")
    print(f"多仓订阅：{sub_path}")
    if ok_count == 0:
        print("没有任何源更新成功，返回非 0 退出码。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
