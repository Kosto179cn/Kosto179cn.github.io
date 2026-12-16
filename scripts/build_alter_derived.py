# -*- coding: utf-8 -*-
"""由 data/alter-all.json 派生出 data/alter-data.json（脚本内置表格式）与 data/alter-all.csv。"""
import json, csv, os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.normpath(os.path.join(HERE, "..", "data"))


def main():
    with open(os.path.join(DATA, "alter-all.json"), encoding="utf-8") as f:
        src = json.load(f)
    records = src["records"]

    # alter-data.json：{炮塔: {改造名: {r:品质, p:优势, c:劣势, pr:价格}}}
    data = {}
    for r in records:
        data.setdefault(r["turret"], {})[r["name"]] = {
            "r": r.get("rarity", ""),
            "p": r.get("pro", []),
            "c": r.get("con", []),
            "pr": r.get("price", ""),
        }
    with open(os.path.join(DATA, "alter-data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    # alter-all.csv
    header = ["炮塔", "改造名", "品质", "价格", "发布时间", "图标文件", "优势", "劣势", "描述", "礼盒"]
    with open(os.path.join(DATA, "alter-all.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in records:
            w.writerow([
                r.get("turret", ""), r.get("name", ""), r.get("rarity", ""), r.get("price", ""),
                r.get("published", ""), r.get("image", ""),
                " / ".join(r.get("pro", [])), " / ".join(r.get("con", [])),
                r.get("desc", ""), r.get("container", ""),
            ])
    print("写出 alter-data.json", len(data), "组；alter-all.csv", len(records) + 1, "行")


if __name__ == "__main__":
    main()