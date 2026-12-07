#!/usr/bin/env python3
"""Kaggle kernels push/status/output（v1 API，T_r03_c04 验收跑专用）。

用法：
  python3 kaggle_kernel_api.py push <kernel_dir> [--meta <kernel-metadata.json>]
  python3 kaggle_kernel_api.py status <user> <slug>
  python3 kaggle_kernel_api.py output <user> <slug> <out_zip>

鉴权与连接器 helper 同款：hsurr 替代凭据走 Bearer，不进文件/参数/日志。
push 字段按 Kaggle v1 API（kernels/push 多段表单：kernelMetadata JSON
字串 + kernelData zip）；若服务端报字段不对，按返回报文改，不循环重试。
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import (
    add_surrogate_to_request,
    read_json_response,
    read_response_body,
)

BASE = "https://www.kaggle.com/api/v1"
ALLOWED_HOSTS = ["www.kaggle.com"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def _open(request, timeout=300):
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout)


def _read_body(resp) -> bytes:
    return resp.read()


def _print_result(raw: bytes) -> None:
    try:
        print(json.dumps(json.loads(raw.decode("utf-8")), ensure_ascii=False, indent=2))
    except Exception:
        print(raw.decode("utf-8", errors="replace")[:4000])


def _zip_dir(kernel_dir: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(kernel_dir.rglob("*")):
            if p.is_dir():
                continue
            rel = p.relative_to(kernel_dir)
            if "__pycache__" in rel.parts or p.suffix == ".pyc":
                continue
            zf.write(p, rel.as_posix())
    return buf.getvalue()


def _multipart(fields: dict, file_field: str, filename: str, file_bytes: bytes,
               file_type: str) -> tuple[bytes, str]:
    boundary = "----kaggle-" + uuid.uuid4().hex
    out = io.BytesIO()
    for name, value in fields.items():
        out.write(("--%s\r\n" % boundary).encode())
        out.write(('Content-Disposition: form-data; name="%s"\r\n\r\n' % name).encode())
        out.write(value.encode())
        out.write(b"\r\n")
    out.write(("--%s\r\n" % boundary).encode())
    out.write(('Content-Disposition: form-data; name="%s"; filename="%s"\r\n' % (
        file_field, filename)).encode())
    out.write(("Content-Type: %s\r\n\r\n" % file_type).encode())
    out.write(file_bytes)
    out.write(("\r\n--%s--\r\n" % boundary).encode())
    return out.getvalue(), "multipart/form-data; boundary=%s" % boundary


def cmd_push(args) -> int:
    """push：POST /kernels/push，JSON 体（ApiSaveKernelRequest 形状）。

    2026-12-07 实测：multipart（kernelMetadata + kernelData）被服务端
    400 拒收（Request body couldn't be parsed as JSON），故改 JSON 体。
    字段名按 protobuf JSON（camelCase），text 为 notebook 全文（照官方
    客户端做法：清 code cell outputs、source 列表拼成单串）。"""
    kernel_dir = Path(args.kernel_dir)
    meta_path = Path(args.meta) if args.meta else kernel_dir / "kernel-metadata.json"
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    code_file = metadata.get("code_file", "")
    nb_path = kernel_dir / code_file
    assert nb_path.is_file(), "缺 notebook: %s" % code_file
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    for cell in nb.get("cells", []):
        if cell.get("cell_type") == "code" and "outputs" in cell:
            cell["outputs"] = []
        if "source" in cell and isinstance(cell["source"], list):
            cell["source"] = "".join(cell["source"])
    body_obj = {
        "slug": metadata.get("id"),
        "newTitle": metadata.get("title"),
        "text": json.dumps(nb, ensure_ascii=False),
        "language": metadata.get("language", "python"),
        "kernelType": metadata.get("kernel_type", "notebook"),
        "isPrivate": bool(metadata.get("is_private", True)),
        "enableGpu": bool(metadata.get("enable_gpu", False)),
        "enableTpu": bool(metadata.get("enable_tpu", False)),
        "enableInternet": bool(metadata.get("enable_internet", True)),
        "datasetDataSources": metadata.get("dataset_sources", []),
        "competitionDataSources": metadata.get("competition_sources", []),
        "kernelDataSources": metadata.get("kernel_sources", []),
        "modelDataSources": metadata.get("model_sources", []),
        "categoryIds": metadata.get("keywords", []),
    }
    body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    print("push body bytes: %d (notebook text %d)" % (
        len(body), len(body_obj["text"])), flush=True)
    request = urllib.request.Request(BASE + "/kernels/push", data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    add_surrogate_to_request(request, "custom.kaggle", allowed_hosts=ALLOWED_HOSTS)
    try:
        with _open(request, timeout=300) as resp:
            _print_result(_read_body(resp))
        return 0
    except urllib.error.HTTPError as exc:
        print("HTTP %s on POST /kernels/push: %s" % (
            exc.code, read_response_body(exc).decode("utf-8", errors="replace")[:2000]))
        return 1


SDK_BASE = "https://www.kaggle.com/api/v1"


def _sdk_post(service_method: str, payload: dict, timeout=120) -> dict:
    """kagglesdk 传输：POST {SDK_BASE}/{service}/{method}，JSON 体。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        "%s/%s" % (SDK_BASE, service_method), data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    add_surrogate_to_request(request, "custom.kaggle", allowed_hosts=ALLOWED_HOSTS)
    try:
        with _open(request, timeout=timeout) as resp:
            raw = _read_body(resp)
    except urllib.error.HTTPError as exc:
        print("HTTP %s on POST %s: %s" % (
            exc.code, service_method,
            read_response_body(exc).decode("utf-8", errors="replace")[:2000]))
        raise SystemExit(1)
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        print(raw.decode("utf-8", errors="replace")[:2000])
        raise SystemExit(1)


def cmd_status(args) -> int:
    # 旧 REST GET /kernels/status/{user}/{slug} 已 404（不是 API 路由）；
    # 现行 SDK：POST kernels.KernelsApiService/GetKernelSessionStatus。
    resp = _sdk_post("kernels.KernelsApiService/GetKernelSessionStatus",
                     {"userName": args.user, "kernelSlug": args.slug})
    _print_result(json.dumps(resp).encode("utf-8"))
    return 0


def cmd_output(args) -> int:
    """拉回产物：POST ListKernelSessionOutput 取文件清单+日志，
    再逐个 GET 签名 URL（直连存储，不挂凭据）保存到 out_dir。"""
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    page_token = None
    saved = []
    while True:
        payload = {"userName": args.user, "kernelSlug": args.slug, "pageSize": 50}
        if page_token:
            payload["pageToken"] = page_token
        resp = _sdk_post("kernels.KernelsApiService/ListKernelSessionOutput",
                         payload, timeout=120)
        for item in resp.get("files") or []:
            name = item.get("fileName", "")
            url = item.get("url", "")
            if not name or not url:
                continue
            target = out_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with urllib.request.urlopen(url, timeout=600) as r:
                    data = r.read()
            except urllib.error.HTTPError as exc:
                print("HTTP %s downloading %s" % (exc.code, name))
                return 1
            target.write_bytes(data)
            saved.append((name, len(data)))
            print("saved %s (%d bytes)" % (name, len(data)))
        log = resp.get("log")
        if log and page_token is None:
            (out_dir / (args.slug + ".log")).write_text(log, encoding="utf-8")
            print("saved %s.log (%d chars)" % (args.slug, len(log)))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    print("total files: %d" % len(saved))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Kaggle kernels push/status/output")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("push")
    p.add_argument("kernel_dir")
    p.add_argument("--meta", default=None)
    s = sub.add_parser("status")
    s.add_argument("user")
    s.add_argument("slug")
    o = sub.add_parser("output")
    o.add_argument("user")
    o.add_argument("slug")
    o.add_argument("out_dir")
    args = parser.parse_args(argv)
    if args.command == "push":
        return cmd_push(args)
    if args.command == "status":
        return cmd_status(args)
    return cmd_output(args)


if __name__ == "__main__":
    sys.exit(main())
