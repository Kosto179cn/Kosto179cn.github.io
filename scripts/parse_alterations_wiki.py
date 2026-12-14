# -*- coding: utf-8 -*-
"""抓取 3D坦克 wiki 装备改造全量数据：页面 -> 各炮塔模板 -> {{Device}} 块 -> 结构化 JSON。"""
import json, re, sys, time, urllib.parse
import requests

API = "https://wiki.3dtank.net/api.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})


def wikitext(title, retries=3):
    for i in range(retries):
        try:
            r = S.get(API, params={"action": "parse", "page": title, "prop": "wikitext",
                                   "format": "json", "formatversion": "2"}, timeout=30)
            if r.status_code == 200:
                j = r.json()
                if "parse" in j:
                    return j["parse"]["wikitext"]
            time.sleep(1 + i)
        except Exception as e:
            print("  ! retry", title, e, file=sys.stderr)
            time.sleep(1 + i)
    return ""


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
    """扫描平衡大括号，取出所有 {{Device ... }} 的内部文本与起始位置。"""
    res, i, n = [], 0, len(text)
    token = "{{" + macro
    while True:
        k = text.find(token, i)
        if k < 0:
            break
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

    records = []
    for tpl in templates:
        turret = tpl.split("/")[-1].strip()
        turret = turret.replace("装备改造", "").strip() or "底盘"
        txt = wikitext(tpl)
        blocks = find_blocks(txt, "Device")
        print("    wikitext", len(txt), "blocks", len(blocks))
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

    # 补图片直链（File:xxx -> url），分批 50 个
    names = sorted({r["image"] for r in records if r["image"]})
    urls = {}
    for i in range(0, len(names), 50):
        chunk = names[i:i + 50]
        titles = "|".join("File:" + n for n in chunk)
        try:
            r = S.get(API, params={"action": "query", "titles": titles, "prop": "imageinfo",
                                   "iiprop": "url", "format": "json", "formatversion": "2"}, timeout=30)
            for pg in r.json().get("query", {}).get("pages", []):
                if pg.get("imageinfo"):
                    urls[pg["title"].replace("File:", "")] = pg["imageinfo"][0]["url"]
        except Exception as e:
            print("  ! imageinfo", e, file=sys.stderr)
    for r in records:
        r["image_url"] = urls.get(r["image"], "")

    data = {"source": "https://wiki.3dtank.net/装备改造", "fetched": time.strftime("%Y-%m-%d %H:%M:%S"),
            "turrets": {t: len([r for r in records if r["turret"] == t]) for t in sorted({r["turret"] for r in records})},
            "records": records}
    with open("alter-all.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("写出 alter-all.json", len(records), "条")
    for t, c in data["turrets"].items():
        print(f"   {t}: {c}")


if __name__ == "__main__":
    main()
