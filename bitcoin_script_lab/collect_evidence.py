"""
collect_evidence.py - Thu thập + đối soát minh chứng vào evidence/ (UTF-8, không phụ thuộc tee).

  python collect_evidence.py                     # offline + mạng (trước khi broadcast)
  python collect_evidence.py --spend1 <TXID> --spend2 <TXID>   # sau khi broadcast / confirmed
  python collect_evidence.py --scan-only         # chỉ quét lộ khóa trước khi nén nộp

Lock TXID được suy ra từ vin của giao dịch spend (không cần nhập tay).
Kết thúc luôn bằng quét WIF; nếu thấy WIF -> exit code 1.
"""
import argparse
import json
import os
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone

import common

HERE = os.path.dirname(os.path.abspath(__file__))
EV = common.EVIDENCE_DIR
TASKS = {
    "task1": {"label": "Task 1 – P2PKH", "address": "n3f5LjQ6y1Sykaj8KaU1LDfPp9jpZpzuc3",
              "to": "n2E54yXeJu6KYWVGg19vKff7RZ97FNwnR7"},
    "task2": {"label": "Task 2 – Multisig 2-of-2", "address": "2N73L8xq9UEa2wHrztDbTTXqt95ParZFJz5",
              "to": "mnPG9MMDUiECewLRh1VhvAgcF3x5nQd1cX"},
}
# WIF testnet: Base58Check, bắt đầu bằng 'c' (nén, 52 ký tự) hoặc '9' (không nén, 51 ký tự)
WIF_RE = re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])(c[1-9A-HJ-NP-Za-km-z]{51}|9[1-9A-HJ-NP-Za-km-z]{50})"
                    r"(?![1-9A-HJ-NP-Za-km-z])")


def write(name, text):
    with open(os.path.join(EV, name), "w", encoding="utf-8") as f:
        f.write(text)
    print(f"  [+] evidence/{name}")


def write_json(name, data):
    write(name, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def run_py(script):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run([sys.executable, script], cwd=HERE, env=env,
                       capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def get_json(path):
    r = common._api("GET", path)
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------- offline
def collect_offline(summary):
    print("[*] Offline")
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE,
                                capture_output=True, text=True).stdout.strip() or "?"
    except OSError:
        commit = "?"
    import bitcoin
    env = (f"Thời điểm (UTC): {datetime.now(timezone.utc).isoformat(timespec='seconds')}\n"
           f"Hệ điều hành   : {platform.platform()}\n"
           f"Python         : {platform.python_version()}"
           f"{' (venv)' if sys.prefix != sys.base_prefix else ''}\n"
           f"python-bitcoinlib: {getattr(bitcoin, '__version__', '?')}\n"
           f"requests       : {common.requests.__version__}\n"
           f"Git commit     : {commit}\n"
           f"API_BASE       : {common.API_BASE}\n"
           f"explorer_url   : {common.explorer_url('TXID')}\n")
    write("env.txt", env)
    summary["env"] = f"{platform.system()} {platform.release()} / Python {platform.python_version()}"
    summary["commit"] = commit

    rc, out = run_py("selftest.py")
    write("selftest_output.txt", out)
    m = re.search(r"Kết quả: (\d+)/(\d+)", out)
    summary["selftest"] = f"{m.group(1)}/{m.group(2)}" if m else "LỖI"
    summary["selftest_ok"] = rc == 0

    rc, out = run_py("stack_trace_demo.py")
    write("stack_trace_output.txt", out)
    summary["stack_ok"] = (rc == 0 and "=> kết quả: True" in out
                           and "khớp scriptHash: True" in out)


# ---------------------------------------------------------------- mạng
def tx_facts(tx, status):
    return {
        "txid": tx["txid"], "fee": tx.get("fee"), "size": tx.get("size"), "weight": tx.get("weight"),
        "vin": [{"txid": i["txid"], "vout": i["vout"], "value": i["prevout"]["value"],
                 "address": i["prevout"].get("scriptpubkey_address")} for i in tx["vin"]],
        "vout": [{"n": n, "value": o["value"], "address": o.get("scriptpubkey_address")}
                 for n, o in enumerate(tx["vout"])],
        "confirmed": status.get("confirmed", False),
        "block_height": status.get("block_height"),
        "block_time": status.get("block_time"),
    }


def collect_utxos(summary):
    print("[*] UTXO hiện tại + giao dịch lock")
    for task, t in TASKS.items():
        utxos = get_json(f"/address/{t['address']}/utxo")
        write_json(f"{task}_utxo_now.json", utxos)
        s = summary.setdefault(task, {})
        s["utxo_now"] = [f"{u['txid']}:{u['vout']} ({u['value']} sat, "
                         f"{'confirmed' if u['status']['confirmed'] else 'unconfirmed'})" for u in utxos]
        if not s.get("lock_txids"):            # chưa có spend -> lock = tx tạo UTXO hiện tại
            s["lock_txids"] = sorted({u["txid"] for u in utxos})


def collect_tx(task, kind, txid, suffix=""):
    tx = get_json(f"/tx/{txid}")
    status = get_json(f"/tx/{txid}/status")
    write_json(f"{task}_{kind}_tx{suffix}.json", tx)
    return tx_facts(tx, status)


def collect_spend(summary, task, txid):
    print(f"[*] {task}: spend {txid}")
    s = summary.setdefault(task, {})
    f = collect_tx(task, "spend", txid)
    s["spend"] = f
    s["lock_txids"] = sorted({i["txid"] for i in f["vin"]})
    in_sum, out_sum = sum(i["value"] for i in f["vin"]), sum(o["value"] for o in f["vout"])
    checks = {
        "Tổng input = tổng output + phí": in_sum == out_sum + (f["fee"] or 0),
        "Mọi input đến từ địa chỉ của task": all(i["address"] == TASKS[task]["address"] for i in f["vin"]),
        "Có output tới địa chỉ nhận": any(o["address"] == TASKS[task]["to"] for o in f["vout"]),
        "Đã confirmed": f["confirmed"],
    }
    local = os.path.join(EV, f"{task}_broadcast.json")
    if os.path.exists(local):
        with open(local, encoding="utf-8") as fh:
            rec = json.load(fh)
        checks["txid trùng bản ghi broadcast của code"] = rec.get("txid_broadcast") == txid
        checks["Phí trùng phí code tính"] = rec.get("fee_sat") == f["fee"]
    s["checks"] = checks


def collect_locks(summary):
    for task in TASKS:
        s = summary.get(task, {})
        ids = s.get("lock_txids", [])
        # 1 lock -> task1_lock_tx.json (như runbook); nhiều lock -> thêm 8 ký tự đầu txid
        s["lock"] = [collect_tx(task, "lock", t, "" if len(ids) == 1 else f"_{t[:8]}") for t in ids]


# ---------------------------------------------------------------- quét lộ khóa
def scan_secrets():
    print("[*] Quét lộ khóa trong evidence/")
    known = set()
    for w in ("task1_wallet.json", "task2_wallet.json"):
        p = os.path.join(HERE, w)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
            known.update([d["wif"]] if "wif" in d else d.get("wifs", []))
    hits = []
    for name in sorted(os.listdir(EV)):
        p = os.path.join(EV, name)
        if not os.path.isfile(p) or name.endswith((".png", ".jpg", ".jpeg")):
            continue
        with open(p, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        why = []
        if any(k in text for k in known):
            why.append("chứa WIF thật của ví")
        if WIF_RE.search(text):
            why.append("chuỗi có dạng WIF testnet")
        if "Private Key" in text:
            why.append("có nhãn 'Private Key'")
        if why:
            hits.append(f"{name}: {', '.join(why)}")
    for name in ("task1_wallet.json", "task2_wallet.json"):
        if os.path.exists(os.path.join(EV, name)):
            hits.append(f"{name}: file ví nằm trong evidence/")
    print("  [+] Sạch: không thấy WIF / private key." if not hits else
          "  [!] PHÁT HIỆN:\n" + "\n".join(f"      - {h}" for h in hits))
    return hits


# ---------------------------------------------------------------- tổng hợp
def fmt_time(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC") if ts else "—"


def write_summary(summary, hits):
    def cell(task, fn):
        try:
            return fn(summary[task])
        except (KeyError, IndexError, TypeError):
            return "—"

    rows = [
        ("OS / Python", lambda s: summary["env"]),
        ("Commit code", lambda s: f"`{summary['commit']}`"),
        ("selftest", lambda s: summary["selftest"] + (" ✔" if summary["selftest_ok"] else " ✘")),
        ("stack_trace_demo", lambda s: "✔" if summary["stack_ok"] else "✘"),
        ("Lock TXID : vout (UTXO đầu vào)",
         lambda s: "<br>".join(f"`{i['txid']}:{i['vout']}`" for i in s["spend"]["vin"])),
        ("Giá trị UTXO đầu vào (sat)", lambda s: " + ".join(str(i["value"]) for i in s["spend"]["vin"])),
        ("Địa chỉ gửi", lambda s: f"`{s['spend']['vin'][0]['address']}`"),
        ("Spend TXID", lambda s: f"`{s['spend']['txid']}`"),
        ("Output người nhận", lambda s: "; ".join(f"{o['value']} sat → `{o['address']}`"
                                                  for o in s["spend"]["vout"] if o["address"] == s["_to"])),
        ("Output tiền thừa", lambda s: "; ".join(f"{o['value']} sat → `{o['address']}`"
                                                 for o in s["spend"]["vout"] if o["address"] != s["_to"])
         or "không có"),
        ("Fee (sat)", lambda s: str(s["spend"]["fee"])),
        ("Size (byte) / weight", lambda s: f"{s['spend']['size']} / {s['spend']['weight']}"),
        ("Block height / time", lambda s: f"{s['spend']['block_height']} / {fmt_time(s['spend']['block_time'])}"
         if s["spend"]["confirmed"] else "chưa confirmed"),
        ("Đối soát tự động", lambda s: "<br>".join(f"{'✔' if v else '✘'} {k}" for k, v in s["checks"].items())),
        ("Ảnh console / explorer", lambda s: " / ".join(
            "có" if os.path.exists(os.path.join(EV, f"{s['_task']}_{k}.png")) else "**thiếu**"
            for k in ("console", "explorer"))),
    ]
    for task in TASKS:
        summary.setdefault(task, {}).update(_to=TASKS[task]["to"], _task=task)

    lines = [f"# Tóm tắt minh chứng – sinh tự động bởi `collect_evidence.py`",
             f"", f"Thời điểm: {datetime.now(timezone.utc).isoformat(timespec='seconds')} · "
             f"API: `{common.API_BASE}`", "",
             f"| Mục | {TASKS['task1']['label']} | {TASKS['task2']['label']} |", "|---|---|---|"]
    for label, fn in rows:
        lines.append(f"| {label} | {cell('task1', fn)} | {cell('task2', fn)} |")

    lines += ["", "## UTXO đang có tại địa chỉ nguồn"]
    for task in TASKS:
        u = summary.get(task, {}).get("utxo_now", [])
        lines.append(f"- {task}: " + ("; ".join(f"`{x}`" for x in u) if u else "không còn UTXO"))
    lines += ["", "## Giao dịch lock (tạo ra UTXO được chi)"]
    for task in TASKS:
        for lk in summary.get(task, {}).get("lock", []):
            mine = [o for o in lk["vout"] if o["address"] == TASKS[task]["address"]]
            lines.append(f"- {task}: `{lk['txid']}` · block {lk['block_height']} · "
                         + ", ".join(f"vout {o['n']} = {o['value']} sat" for o in mine)
                         + f" · {common.explorer_url(lk['txid'])}")
    lines += ["", "## Quét lộ khóa", "Sạch – không thấy WIF / private key." if not hits
              else "\n".join(f"- ⚠ {h}" for h in hits)]

    missing = [n for n in ("task1_dryrun.txt", "task2_dryrun.txt", "task1_broadcast.txt",
                           "task2_broadcast.txt", "task1_spend_tx.json", "task2_spend_tx.json",
                           "task1_console.png", "task2_console.png",
                           "task1_explorer.png", "task2_explorer.png")
               if not os.path.exists(os.path.join(EV, n))]
    lines += ["", "## Còn thiếu", "\n".join(f"- `{n}`" for n in missing) if missing else "Đủ."]
    write("SUMMARY.md", "\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spend1", help="TXID spend của Task 1")
    ap.add_argument("--spend2", help="TXID spend của Task 2")
    ap.add_argument("--offline", action="store_true", help="bỏ qua phần gọi mạng")
    ap.add_argument("--scan-only", action="store_true")
    args = ap.parse_args()
    os.makedirs(EV, exist_ok=True)

    if args.scan_only:
        raise SystemExit(1 if scan_secrets() else 0)

    summary = {}
    collect_offline(summary)
    if not args.offline:
        try:
            for task, txid in (("task1", args.spend1), ("task2", args.spend2)):
                if txid:
                    collect_spend(summary, task, txid.strip().lower())
            collect_utxos(summary)
            collect_locks(summary)
        except common.requests.RequestException as e:
            print(f"[!] Lỗi mạng: {e} – phần offline vẫn đã được lưu.")
    hits = scan_secrets()
    write_summary(summary, hits)
    raise SystemExit(1 if hits else 0)


if __name__ == "__main__":
    main()
