#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
collect_spin_raw.py

用途：
- 呼叫指定 spin API N 次
- 每次回傳結果存成一個獨立 JSON 檔
- 預設輸出到 ./data 資料夾
- 收集完成後自動把整個資料夾壓成 zip

安裝：
    pip install requests

範例：
    python collect_spin_raw.py \
      --url " https://8f58-202-39-33-47.ngrok-free.app/v1/spin?game=storm_of_seth1&gid=1801&bet=20&bet_mode=0&bet_mult=1&uid=true" \
      --count 1000 \
      --out-dir data

可選參數：
    --sleep 0.0          每次請求間隔秒數
    --timeout 30         單次請求 timeout
    --retries 3          單次失敗重試次數
    --zip-name data      壓縮檔名（不含 .zip）
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import requests


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fetch_json(session: requests.Session, url: str, timeout: float, retries: int) -> Dict[str, Any]:
    last_err = None

    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, timeout=timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(min(1.0 * attempt, 3.0))

    raise RuntimeError(f"request failed after {retries} attempts: {last_err}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True, help="spin API URL")
    parser.add_argument("--count", type=int, default=1000, help="要打幾次，預設 1000")
    parser.add_argument("--out-dir", default="data", help="輸出資料夾，預設 data")
    parser.add_argument("--sleep", type=float, default=0.0, help="每次請求後等待秒數")
    parser.add_argument("--timeout", type=float, default=30.0, help="單次請求 timeout 秒數")
    parser.add_argument("--retries", type=int, default=3, help="單次請求失敗重試次數")
    parser.add_argument("--zip-name", default=None, help="壓縮檔名，不含 .zip；預設跟 out-dir 同名")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update(
        {
            "Accept": "application/json",
            "User-Agent": "spin-raw-collector/1.0",
        }
    )

    success = 0
    failed = 0

    for i in range(1, args.count + 1):
        try:
            data = fetch_json(
                session=session,
                url=args.url,
                timeout=args.timeout,
                retries=args.retries,
            )

            payload = {
                "_meta": {
                    "index": i,
                    "fetched_at": now_iso(),
                    "source_url": args.url,
                },
                "data": data,
            }

            file_path = out_dir / f"spin_{i:04d}.json"
            file_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            success += 1
            print(f"[{i:04d}/{args.count}] saved -> {file_path}")
        except Exception as e:
            failed += 1
            print(f"[{i:04d}/{args.count}] FAILED -> {e}")

        if args.sleep > 0 and i < args.count:
            time.sleep(args.sleep)

    zip_base_name = args.zip_name or out_dir.name
    zip_target_base = out_dir.parent / zip_base_name
    zip_path = shutil.make_archive(
        base_name=str(zip_target_base),
        format="zip",
        root_dir=str(out_dir.parent),
        base_dir=str(out_dir.name),
    )

    summary = {
        "finished_at": now_iso(),
        "requested_count": args.count,
        "success_count": success,
        "failed_count": failed,
        "output_dir": str(out_dir.resolve()),
        "zip_path": str(Path(zip_path).resolve()),
        "source_url": args.url,
    }

    summary_path = out_dir / "_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\nDone.")
    print(f"success={success}, failed={failed}")
    print(f"summary -> {summary_path}")
    print(f"zip -> {zip_path}")


if __name__ == "__main__":
    main()
