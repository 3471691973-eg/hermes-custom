#!/usr/bin/env python3
"""校验 OpenAPI 3.0 spec 里每个 example 是否符合自身 schema。

用法: python3 validate_openapi_examples.py spec.json
依赖: jsonschema (pip install jsonschema)

做四件事:
1. $ref 全部可解析（悬空 ref 直接报）
2. 每个 operation 恰好一个 tag 且该 tag 在顶层 tags 里声明
3. request / response example 用 jsonschema 校验（自实现 deref: allOf 合并、nullable->type list）
4. code 与 HTTP 状态语义一致（非 2xx 才要求 code != 0；201 + code=0 合法）
"""
import json, re, sys
from pathlib import Path
from jsonschema import Draft7Validator

SKIP = {"example", "examples"}


def load(path):
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return doc, doc["components"]["schemas"]


def deref(node, S, depth=0):
    if depth > 20:
        raise RuntimeError("$ref 循环")
    if isinstance(node, list):
        return [deref(x, S, depth + 1) for x in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return deref(S[node["$ref"].split("/")[-1]], S, depth + 1)
    if "allOf" in node:
        merged = {"type": "object", "properties": {}, "required": []}
        for sub in node["allOf"]:
            r = deref(sub, S, depth + 1)
            merged["properties"].update(r.get("properties", {}))
            merged["required"] += r.get("required", [])
        for k, v in node.items():
            if k != "allOf":
                merged[k] = v if k in SKIP else deref(v, S, depth + 1)
        merged["required"] = sorted(set(merged["required"]))
        return merged
    out = {}
    for k, v in node.items():
        out[k] = v if k in SKIP else deref(v, S, depth + 1)
    if out.get("nullable"):
        t = out.get("type")
        out.pop("nullable")
        if isinstance(t, str):
            out["type"] = [t, "null"]
        out.pop("enum", None)
    if out.get("format") in ("password", "binary"):
        out.pop("format")
    return out


def main(spec_path):
    doc, S = load(spec_path)
    raw = Path(spec_path).read_text(encoding="utf-8")
    refs = set(re.findall(r'"\$ref":\s*"#/components/schemas/([^"]+)"', raw))
    errs = [f"悬空 $ref: {r}" for r in sorted(refs - set(S))]

    tag_names = {t["name"] for t in doc.get("tags", [])}
    checked = 0
    for path, item in doc["paths"].items():
        if not re.fullmatch(r"/api/v1/[a-z0-9\-]+(/[a-z0-9\-]+)*(/\{[a-z_]+\})?", path):
            errs.append(f"path 不合规（应为 /api/v1/小写-中划线）: {path}")
        for method, op in item.items():
            tags = op.get("tags", [])
            if len(tags) != 1 or tags[0] not in tag_names:
                errs.append(f"{method.upper()} {path} tag 未声明或数量不为 1: {tags}")
            rb = op.get("requestBody")
            if rb:
                mt, c = list(rb["content"].items())[0]
                if "example" in c and mt != "multipart/form-data":
                    for e in Draft7Validator(deref(c["schema"], S)).iter_errors(c["example"]):
                        errs.append(f"REQ {method.upper()} {path} {list(e.path)}: {e.message}")
                    checked += 1
            for status, r in op.get("responses", {}).items():
                c = r["content"]["application/json"]
                for e in Draft7Validator(deref(c["schema"], S)).iter_errors(c["example"]):
                    errs.append(f"RESP {method.upper()} {path} {status} {list(e.path)}: {e.message}")
                checked += 1
                code = c["example"].get("code")
                if not (200 <= int(status) < 300) and code == 0:
                    errs.append(f"RESP {method.upper()} {path} {status}: HTTP 非 2xx 但 code=0")
                expect = {"401": (20001, 20002), "404": (30001,), "422": (10001,), "500": (50000,)}.get(status)
                if expect and code not in expect:
                    errs.append(f"RESP {method.upper()} {path} {status}: code={code} 与状态语义不符")

    print(f"已校验 example 数={checked}（multipart 二进制跳过）")
    if errs:
        print("发现问题:")
        for e in errs:
            print(" -", e)
        return 1
    print("结果: 全部 example 与 schema 一致，code 与 HTTP 状态一致，无问题")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "api-template.openapi.json"))
