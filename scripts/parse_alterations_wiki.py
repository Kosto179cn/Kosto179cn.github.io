# -*- coding: utf-8 -*-
"""抓取 3D坦克 wiki 装备改造全量数据：页面 -> 各炮塔模板 -> {{Device}} 块 -> 结构化 JSON。

修复：
- container 字段原先被 plain() 的通用模板清理误删（{{Items/Container/Rare|}} 被清成空串），现转成 rare/epic/legendary/exotic。
- 底盘模板标题 "Template:底盘装备改造" 归一化为炮塔名 "底盘"（原先 turrets 统计里出现 "Template:底盘"）。
"""
import json, re, sys, time, urllib.parse, urllib.request, os, html
from collections import Counter

API = "https://wiki.3dtank.net/api.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def api(params, retries=3):
    params = dict(params, format="json", formatversion="2")
    body = urllib.parse.urlencode(params).encode("utf-8")
    for i in range(retries):
        try:
            req = urllib.request.Request(API, data=body,
                                         headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            data = json.loads(urllib.request.urlopen(req, timeout=60).read().decode("utf-8"))
            return data
        except Exception as e:
            print("  ! retry", e, file=sys.stderr)
            time.sleep(1 + i)
    return {}


def wikitext(title):
    j = api({"action": "parse", "page": title, "prop": "wikitext"})
    return (j.get("parse") or {}).get("wikitext", "")


def resolve_crit_change(texts):
    """{{Device/CritChange|turret|±N}} 是模板调用，通用清模板会把它整行删掉。
    这里直接把 wiki 渲染后的文字（暴击率：+X% + 提示（i））替换回去，保持与 {{hint}} 输出一致。"""
    inv = sorted(set(re.findall(r"\{\{Device/CritChange\|[^}]*\}\}", "".join(texts.values()))))
    if not inv:
        return texts
    j = api({"action": "parse", "text": "<hr>".join(inv), "prop": "text"})
    html_text = (j.get("parse") or {}).get("text", "")
    html_text = re.sub(r"<!--.*?-->", "", html_text, flags=re.S)
    html_text = re.sub(r"^<div[^>]*>", "", html_text.strip())
    html_text = re.sub(r"</div>\s*$", "", html_text)
    parts = re.split(r"<hr\s*/?>", html_text)
    resolved = {}
    for k, invoc in enumerate(inv):
        if k >= len(parts):
            break
        seg = parts[k]
        m = re.search(r'<span[^>]*title="([^"]*)"[^>]*class="hint[^"]*"[^>]*>\s*</span>', seg)
        tip = html.unescape(m.group(1)) if m else ""
        seg = re.sub(r"<span[^>]*class=\"hint[^\"]*\"[^>]*>\s*</span>", "", seg)
        main_txt = html.unescape(re.sub(r"<[^>]+>", "", seg)).strip()
        if tip:
            resolved[invoc] = ("%s %s（i）" % (main_txt, tip)).strip()
        else:
            resolved[invoc] = main_txt
    for t in list(texts):
        s = texts[t]
        for invoc, rep in resolved.items():
            if invoc in s:
                s = s.replace(invoc, rep)
        texts[t] = s
    print("  CritChange 子模板已展开:", len(resolved))
    return texts


def split_params(inner):
    """把 {{Device|a=1|b=2}} 的内部按顶层 | 切成 dict。"""
    parts, depth_c, depth_l, buf = [], 0, 0, []
    i = 0
    while i < len(inner):
        two = inner[i:i + 2]
        if two == "{{":
            depth_c += 1; buf.append(two); i += 2; continue
        if two == "}}":
            depth_c -= 1; buf.append(two); i += 2; continue
        if two == "[[":
            depth_l += 1; buf.append(two); i += 2; continue
        if two == "]]":
            depth_l -= 1; buf.append(two); i += 2; continue
        ch = inner[i]
        if ch == "|" and depth_c == 0 and depth_l == 0:
            parts.append("".join(buf)); buf = []; i += 1; continue
        buf.append(ch); i += 1
    parts.append("".join(buf))
    out = {}
    for p in parts:
        m = re.match(r"\s*([A-Za-z_]+)\s*=\s*(.*)\Z", p, re.S)
        if m:
            out[m.group(1)] = m.group(2)
        elif p.strip():
            out.setdefault("_pos", []).append(p.strip())
    return out


def find_blocks(text, macro="Device"):
    """扫描平衡大括号，取出所有 {{Device ... }} 的内部文本。兼容 {{Device/CritChange|...}} 这类子模板（不会误当 Device 块）。"""
    res, i, n = [], 0, len(text)
    token = "{{" + macro
    while True:
        k = text.find(token, i)
        if k < 0:
            break
        nxt = text[k + len(token):k + len(token) + 1]
        if nxt and nxt not in (" ", "\n", "\r", "\t", "|"):
            # 例如 {{Device/CritChange|...}} —— 是子模板调用，不是改造块
            i = k + len(token)
            continue
        depth, j = 0, k
        while j < n:
            if text[j:j + 2] == "{{":
                depth += 1; j += 2; continue
            if text[j:j + 2] == "}}":
                depth -= 1; j += 2
                if depth == 0:
                    break
                continue
            j += 1
        res.append(text[k + len(token):j - 2])
        i = j
    return res


def plain(s):
    if not s:
        return ""
    s = re.sub(r"\[\[File:[^\]]*\]\]", "", s, flags=re.S)
    s = re.sub(r"\{\{Items/Container/([A-Za-z]+)[^}]*\}\}", lambda m: m.group(1).lower(), s)
    s = re.sub(r"\{\{Items/Crystals\|([^}]*)\}\}", lambda m: m.group(1).strip() + " 水晶", s)
    s = re.sub(r"\{\{Items/Rubies\|([^}]*)\}\}", lambda m: m.group(1).strip() + " 红宝石", s)
    s = re.sub(r"\{\{hint\|([^|]*)\|([^}]*)\}\}", lambda m: m.group(2).strip() + "（" + m.group(1).strip() + "）", s)
    s = re.sub(r"\{\{Color\|[^|]*\|([^}]*)\}\}", r"\1", s)
    s = re.sub(r"\{\{rank\|[^}]*\}\}", "", s)
    s = re.sub(r"\{\{(Icon|Img|Item)[^}]*\}\}", "", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[([^\]|]*)\|([^\]]*)\]\]", r"\2", s)
    s = re.sub(r"\[\[([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("'''", "").replace("''", "")
    s = s.replace("&nbsp;", " ")
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def bullets(s):
    """把 * / ** 列表转成扁平数组，二级项前加两个空格表示层级。"""
    out = []
    for line in plain(s).split("\n"):
        line = line.rstrip()
        m = re.match(r"^(\*+)\s*(.*)$", line.strip())
        if not m:
            continue
        text = m.group(2).strip()
        if not text:
            continue
        out.append(("  " * (len(m.group(1)) - 1)) + text)
    return out


def main():
    root = wikitext("装备改造")
    if not root:
        print("root page fetch failed"); sys.exit(1)
    turrets = re.findall(r"\{\{装备改造/([^}|]+)", root)
    if not turrets:
        turrets = re.findall(r"装备改造/([^}|}\s]+)", root)
    extra = re.findall(r"\{\{(底盘装备改造)", root)
    templates = ["Template:装备改造/" + t.strip() for t in turrets] + ["Template:" + e for e in extra]
    print("模板数:", len(templates), templates)

    raw = {}
    for tpl in templates:
        raw[tpl] = wikitext(tpl)
    resolve_crit_change(raw)

    records = []
    for tpl in templates:
        turret = tpl.split("/")[-1].strip()
        turret = turret.replace("Template:", "").replace("装备改造", "").strip() or "底盘"
        txt = raw.get(tpl) or wikitext(tpl)
        blocks = find_blocks(txt, "Device")
        print(f"  {turret}: Device 块 {len(blocks)}")
        for b in blocks:
            p = split_params(b)
            rec = {
                "turret": turret,
                "name": plain(p.get("name", "")),
                "rarity": (p.get("rarity") or "").strip(),
                "published": plain(p.get("published", "")),
                "image": plain(p.get("image", "")),
                "price": plain(p.get("price", "")),
                "container": plain(p.get("container", "")),
                "desc": plain(p.get("description", "")),
                "pro": bullets(p.get("advantages", "")),
                "con": bullets(p.get("disadvantages", "")),
            }
            if rec["name"]:
                records.append(rec)
    print("总条数:", len(records))
    print("container 分布:", dict(Counter(r["container"] for r in records)))

    # 补图片直链（File:xxx -> url），分批 50 个
    names = sorted({r["image"] for r in records if r["image"]})
    urls = {}
    for i in range(0, len(names), 50):
        chunk = names[i:i + 50]
        titles = "|".join("File:" + n for n in chunk)
        j = api({"action": "query", "titles": titles, "prop": "imageinfo", "iiprop": "url"})
        for pg in (j.get("query") or {}).get("pages", []):
            if pg.get("imageinfo"):
                t = pg["title"].split(":", 1)[-1]  # 去掉 "File:" / "文件:" 前缀
                urls[t.replace(" ", "_")] = pg["imageinfo"][0]["url"]
    for r in records:
        r["image_url"] = urls.get(r["image"].replace(" ", "_"), "")

    data = {"source": "https://wiki.3dtank.net/装备改造", "fetched": time.strftime("%Y-%m-%d %H:%M:%S"),
            "turrets": dict(Counter(r["turret"] for r in records)),
            "records": records}
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "alter-all.json")
    out_path = os.path.normpath(out_path)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("写出", out_path, len(records), "条")
    for t, c in data["turrets"].items():
        print(f"   {t}: {c}")


if __name__ == "__main__":
    main()