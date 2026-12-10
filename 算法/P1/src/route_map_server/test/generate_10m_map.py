#!/usr/bin/env python3
"""生成约 10MB 的地图文件，基于 MTBFtest/shapefile/map.json 格式。

用法:
  python3 generate_10m_map.py
  python3 generate_10m_map.py --target-size-mb 10
"""

import argparse
import json
import os
import sys
import copy

MAP_ROOT = "/opt/leador/maps"
SOURCE_MAP = os.path.join(MAP_ROOT, "MTBFtest", "shapefile", "map.json")
DEFAULT_OUTPUT = os.path.join(MAP_ROOT, "MTBFtest_10m", "shapefile", "map.json")


def offset_feature(feature, dx, dy, id_prefix):
    new_feature = copy.deepcopy(feature)
    geom = new_feature["geometry"]
    geom_type = geom["type"]
    props = new_feature["properties"]
    coords = geom.get("coordinates", [])

    if geom_type == "Point":
        if len(coords) >= 2:
            coords[0] += dx
            coords[1] += dy
    elif geom_type in ("LineString", "MultiPoint"):
        for c in coords:
            if len(c) >= 2:
                c[0] += dx
                c[1] += dy
    elif geom_type == "Polygon":
        for ring in coords:
            for c in ring:
                if len(c) >= 2:
                    c[0] += dx
                    c[1] += dy

    if "id" in props:
        props["id"] = f"{id_prefix}_{props['id']}"
    if "startid" in props:
        props["startid"] = f"{id_prefix}_{props['startid']}"
    if "endid" in props:
        props["endid"] = f"{id_prefix}_{props['endid']}"
    return new_feature


def main():
    parser = argparse.ArgumentParser(description="生成约10MB地图文件")
    parser.add_argument("--source", default=SOURCE_MAP)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--target-size-mb", type=float, default=10)
    args = parser.parse_args()

    if not os.path.exists(args.source):
        print(f"ERROR: 源地图不存在: {args.source}")
        sys.exit(1)

    with open(args.source, "r", encoding="utf-8") as f:
        source_data = json.load(f)

    src_size = os.path.getsize(args.source)
    print(f"源地图: {src_size/(1024*1024):.2f}MB, {len(source_data['features'])} 要素")

    target_size = args.target_size_mb * 1024 * 1024
    num_copies = int(target_size / src_size) + 1
    grid_side = int(num_copies ** 0.5) + 1

    # 计算坐标范围
    all_x, all_y = [], []
    for feat in source_data["features"]:
        gt = feat["geometry"]["type"]
        cs = feat["geometry"].get("coordinates", [])
        if gt == "Point":
            if len(cs) >= 2:
                all_x.append(cs[0]); all_y.append(cs[1])
        elif gt in ("LineString", "MultiPoint"):
            for c in cs:
                if len(c) >= 2:
                    all_x.append(c[0]); all_y.append(c[1])
        elif gt == "Polygon":
            for ring in cs:
                for c in ring:
                    if len(c) >= 2:
                        all_x.append(c[0]); all_y.append(c[1])

    x_range = max(all_x) - min(all_x) if all_x else 100
    y_range = max(all_y) - min(all_y) if all_y else 100
    sx, sy = x_range + 5, y_range + 5

    new_data = copy.deepcopy(source_data)
    features = new_data["features"]

    copy_idx = 0
    for row in range(grid_side):
        for col in range(grid_side):
            if row == 0 and col == 0:
                continue
            if copy_idx >= num_copies:
                break
            dx, dy = col * sx, row * sy
            prefix = f"g{copy_idx}"
            for feat in source_data["features"]:
                features.append(offset_feature(feat, dx, dy, prefix))
            copy_idx += 1
            if len(json.dumps(new_data).encode("utf-8")) >= target_size:
                break
        if len(json.dumps(new_data).encode("utf-8")) >= target_size:
            break

    output_dir = os.path.dirname(args.output)
    os.makedirs(output_dir, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(new_data, f, ensure_ascii=False, separators=(",", ":"))

    actual = os.path.getsize(args.output)
    print(f"输出: {args.output}")
    print(f"大小: {actual/(1024*1024):.2f}MB, {len(new_data['features'])} 要素")
    print("✅ 完成")


if __name__ == "__main__":
    main()