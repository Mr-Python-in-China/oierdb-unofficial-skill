#!/usr/bin/env python3
# -*- coding: UTF-8 -*-
"""Download, verify and parse the OIerDb dataset into a local JSON cache.

The download / parse / build logic is a port of the web client of
https://github.com/OIerDb-ng/OIerDb (AGPL-3.0):

  * apps/frontend-legacy/src/libs/OIerDb.ts
  * apps/frontend-legacy/src/libs/OIerDbDataBuilder.ts
  * packages/parser/{info,static,result}.ts
  * packages/core/constants.ts

Only files whose sha512 changed are downloaded. The script never decides
whether the cache is "fresh" by time; freshness is the caller's business.

Output files inside the cache directory:

  manifest.json  version pins (sha512 / size) plus counts and timestamps
  static.json    downloaded static.<sha7>.json, as published
  result.txt     downloaded result.<sha7>.txt, as published
  data.json      acyclic JSON view of OIerDbData, see SKILL.md
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

SCHEMA_VERSION = 1

INFO_BASE = "https://oier.api.baoshuo.dev"

# Same order as the web client: CDN first, API as fallback.
DATA_MIRRORS = (
    "https://cos-1.cdn.baoshuo.xyz/oier",
    "https://oier.api.baoshuo.dev",
)

USER_AGENT = "oierdb-unofficial-skill/1.0 (+https://github.com/OIerDb-ng/OIerDb)"
CHUNK_SIZE = 1 << 20

# packages/core/constants.ts
PROVINCES_ID_MAP = {
    "AH": "安徽", "BJ": "北京", "FJ": "福建", "GS": "甘肃", "GD": "广东",
    "GX": "广西", "GZ": "贵州", "HI": "海南", "HE": "河北", "HA": "河南",
    "HL": "黑龙江", "HB": "湖北", "HN": "湖南", "JL": "吉林", "JS": "江苏",
    "JX": "江西", "LN": "辽宁", "NM": "内蒙古", "SD": "山东", "SX": "山西",
    "SN": "陕西", "SH": "上海", "SC": "四川", "TJ": "天津", "XJ": "新疆",
    "ZJ": "浙江", "CQ": "重庆", "NX": "宁夏", "YN": "云南", "MO": "澳门",
    "HK": "香港", "QH": "青海", "XC": "西藏", "TW": "台湾",
}
PROVINCES = list(PROVINCES_ID_MAP.values())

AWARD_COLORS = {
    "金牌": "#ee961b", "银牌": "#939291", "铜牌": "#9c593b",
    "一等奖": "#ee961b", "二等奖": "#939291", "三等奖": "#9c593b",
    "国际金牌": "#ee961b", "国际银牌": "#939291", "国际铜牌": "#9c593b",
    "前5%": "#ee961b", "前15%": "#939291", "前25%": "#9c593b",
}
AWARDS = list(AWARD_COLORS.keys())

CONTEST_TYPES = [
    "NOI", "NOIP提高", "CTSC", "APIO", "NOID类", "IOI", "NOIP普及", "WC",
    "CSP提高", "CSP入门", "NOIP", "NGOI", "NOIST", "WC-AI",
]

GENDERS = {-1: "女", 0: "不详", 1: "男"}

MANIFEST_FILE = "manifest.json"
STATIC_FILE = "static.json"
RESULT_FILE = "result.txt"
DATA_FILE = "data.json"


class CacheError(Exception):
    pass


def log(message):
    print(message, file=sys.stderr)


def default_cache_dir():
    """Platform cache directory, mirroring the usual conventions."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "oierdb-unofficial-skill"
        return Path.home() / "AppData" / "Local" / "oierdb-unofficial-skill"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "oierdb-unofficial-skill"
    base = os.environ.get("XDG_CACHE_HOME")
    if base:
        return Path(base) / "oierdb-unofficial-skill"
    return Path.home() / ".cache" / "oierdb-unofficial-skill"


def http_get(url, timeout):
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout)


def fetch_json(url, timeout, attempts=3):
    last_error = None
    for attempt in range(attempts):
        try:
            with http_get(url, timeout) as response:
                if response.status != 200:
                    raise CacheError("HTTP %s" % response.status)
                return json.loads(response.read().decode("utf-8"))
        except Exception as error:  # noqa: BLE001 - retried below
            last_error = error
            if attempt + 1 < attempts:
                time.sleep(1 + attempt)
    raise CacheError("%s: %s" % (url, last_error))


def fetch_info(name, timeout):
    # The web client appends a timestamp to bypass intermediate caches.
    url = "%s/%s.info.json?_=%d" % (INFO_BASE, name, int(time.time() * 1000))
    info = fetch_json(url, timeout)
    sha512 = info.get("sha512")
    size = info.get("size")
    if not isinstance(sha512, str) or len(sha512) != 128 or not isinstance(size, int):
        raise CacheError("malformed %s.info.json: %r" % (name, info))
    return {"sha512": sha512, "size": size}


def sha512_of(path):
    digest = hashlib.sha512()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def file_matches(path, expected):
    """Check size first, then hash, so a missing/short file is cheap to detect."""
    if not path.is_file():
        return False
    if path.stat().st_size != expected["size"]:
        return False
    return sha512_of(path) == expected["sha512"]


def download(url, destination, expected, timeout):
    tmp_path = destination.with_name(destination.name + ".part")
    digest = hashlib.sha512()
    received = 0
    try:
        with http_get(url, timeout) as response:
            if response.status != 200:
                raise CacheError("HTTP %s" % response.status)
            with open(tmp_path, "wb") as handle:
                while True:
                    chunk = response.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    received += len(chunk)
                    digest.update(chunk)
                    handle.write(chunk)
        if received != expected["size"]:
            raise CacheError(
                "size mismatch: got %d, expected %d" % (received, expected["size"])
            )
        actual = digest.hexdigest()
        if actual != expected["sha512"]:
            raise CacheError("sha512 mismatch: got %s" % actual[:16])
        os.replace(tmp_path, destination)
        return received
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def download_from_mirrors(file_name, destination, expected, timeout):
    errors = []
    for mirror in DATA_MIRRORS:
        url = "%s/%s" % (mirror.rstrip("/"), file_name)
        try:
            size = download(url, destination, expected, timeout)
            log("downloaded %s from %s (%d bytes)" % (file_name, mirror, size))
            return size
        except Exception as error:  # noqa: BLE001 - try the next mirror
            errors.append("%s: %s" % (url, error))
            log("mirror failed: %s: %s" % (url, error))
    raise CacheError("all mirrors failed for %s\n  " % file_name + "\n  ".join(errors))


def parse_static(raw):
    """packages/parser/static.ts"""
    document = json.loads(raw.decode("utf-8"))
    contests = []
    for contest_id, contest in enumerate(document.get("contests") or []):
        parsed = {
            "id": contest_id,
            "name": contest.get("name"),
            "year": contest.get("year"),
            "type": contest.get("type"),
            "fall_semester": contest.get("fall_semester"),
            "full_score": contest.get("full_score"),
        }
        if "capacity" in contest:
            parsed["capacity"] = contest["capacity"]
        contests.append(parsed)

    # Original indexes are the school ids used inside result.txt, so gaps are
    # kept on purpose (packages/parser/static.ts uses flatMap over the index).
    schools = []
    for school_id, school in enumerate(document.get("schools") or []):
        if not school or school[0] == "":
            continue
        schools.append({
            "id": school_id,
            "name": school[0],
            "province_index": school[1],
            "city": school[2],
            "score": school[3],
        })

    extras = {
        key: value
        for key, value in document.items()
        if key not in ("contests", "schools")
    }
    return {"contests": contests, "schools": schools, "extras": extras}


def parse_result(path):
    """packages/parser/result.ts, streaming line by line."""
    oiers = []
    last_score = None
    last_rank = 0
    with open(path, "r", encoding="utf-8", newline="\n") as handle:
        for index, raw_line in enumerate(handle):
            line = raw_line.rstrip("\n")
            if line.endswith("\r"):
                line = line[:-1]
            if not line:
                continue
            fields = line.split(",")
            if len(fields) != 9:
                raise CacheError("result.txt line %d has %d fields" % (index + 1, len(fields)))
            uid, initials, name, gender, enroll_middle, db_score, ccf_score, ccf_level, records = fields
            db_score = float(db_score)
            # Ties share the rank of the first oier with the same score.
            rank = last_rank if db_score == last_score else index
            last_score = db_score
            last_rank = rank

            parsed_records = []
            provinces = []
            for record in records.split("/"):
                parts = record.replace(";", ":").split(":")
                if len(parts) not in (6, 7):
                    raise CacheError("line %d: bad record %r" % (index + 1, record))
                parsed = {
                    "contest_id": int(parts[0]),
                    "school_id": int(parts[1]),
                    "award": int(parts[5]),
                    "rank": int(parts[3]),
                    "province": int(parts[4]),
                }
                if parts[2] != "":
                    parsed["score"] = float(parts[2])
                if len(parts) == 7:
                    parsed["enroll_middle"] = int(parts[6])
                    parsed["is_stay_down"] = ";" in record
                if parsed["province"] not in provinces:
                    provinces.append(parsed["province"])
                parsed_records.append(parsed)

            oiers.append({
                "uid": int(uid),
                "name": name,
                "lowered_name": name.lower(),
                "initials": initials,
                "gender": int(gender),
                "enroll_middle": int(enroll_middle),
                "oierdb_score": db_score,
                "ccf_score": float(ccf_score),
                "ccf_level": int(ccf_level),
                "rank": rank,
                "provinces": provinces,
                "records": parsed_records,
            })
    return oiers


def build_data(static_data, oiers, generated_at, version):
    """apps/frontend-legacy/src/libs/OIerDbDataBuilder.ts"""
    contests = []
    for contest in static_data["contests"]:
        type_index = contest["type"]
        contests.append({
            "id": contest["id"],
            "name": contest["name"],
            "year": contest["year"],
            "type": CONTEST_TYPES[type_index] if isinstance(type_index, int) and 0 <= type_index < len(CONTEST_TYPES) else "",
            "fall_semester": contest["fall_semester"],
            "full_score": contest["full_score"],
            "capacity": contest.get("capacity"),
            "level_counts": {},
            "contestant_uids": [],
        })
    # capacity is optional upstream; drop the key when it was absent.
    for target, contest in zip(contests, static_data["contests"]):
        if "capacity" not in contest:
            target.pop("capacity", None)

    schools = []
    for school in static_data["schools"]:
        province_index = school["province_index"]
        schools.append({
            "id": school["id"],
            "name": school["name"],
            "province": PROVINCES[province_index] if isinstance(province_index, int) and 0 <= province_index < len(PROVINCES) else "",
            "city": school["city"],
            "score": school["score"],
            "rank": 0,
            "award_counts": {},
            "member_uids": [],
        })

    ranked = sorted(schools, key=lambda item: (-item["score"], item["id"]))
    for position, school in enumerate(ranked):
        school["rank"] = ranked[position - 1]["rank"] if position and school["score"] == ranked[position - 1]["score"] else position

    contests_by_id = {contest["id"]: contest for contest in contests}
    schools_by_id = {school["id"]: school for school in schools}
    member_seen = {}
    enroll_middle_years = []
    seen_years = set()

    for oier in oiers:
        if oier["enroll_middle"] not in seen_years:
            seen_years.add(oier["enroll_middle"])
            enroll_middle_years.append(oier["enroll_middle"])
        for record in oier["records"]:
            contest = contests_by_id.get(record["contest_id"])
            school = schools_by_id.get(record["school_id"])
            if contest is None or school is None:
                continue
            level = AWARDS[record["award"]] if 0 <= record["award"] < len(AWARDS) else ""
            contest["level_counts"][level] = contest["level_counts"].get(level, 0) + 1
            contest["contestant_uids"].append((record["rank"], oier["uid"]))
            if school["id"] not in member_seen:
                member_seen[school["id"]] = set()
            if oier["uid"] not in member_seen[school["id"]]:
                member_seen[school["id"]].add(oier["uid"])
                school["member_uids"].append(oier["uid"])
            by_type = school["award_counts"].setdefault(contest["type"], {})
            by_year = by_type.setdefault(contest["year"], {})
            by_year[level] = by_year.get(level, 0) + 1

    for contest in contests:
        # finish(): contestants are sorted by their contest rank.
        contest["contestant_uids"].sort(key=lambda item: item[0])
        contest["contestant_uids"] = [uid for _, uid in contest["contestant_uids"]]
        contest["length"] = contest.get("capacity") or len(contest["contestant_uids"])

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "source": {
            "repository": "https://github.com/OIerDb-ng/OIerDb",
            "license": "AGPL-3.0",
            "license_notice": "Parsing logic ported from OIerDb (c) Baoshuo, AGPL-3.0. Unofficial build.",
            "static_sha512": version["static"]["sha512"],
            "result_sha512": version["result"]["sha512"],
        },
        "constants": {
            "awards": AWARDS,
            "award_colors": AWARD_COLORS,
            "contest_types": CONTEST_TYPES,
            "provinces": PROVINCES,
            "provinces_id_map": PROVINCES_ID_MAP,
            "genders": GENDERS,
        },
        "enroll_middle_years": enroll_middle_years,
        "contests": contests,
        "schools": ranked,
        "oiers": oiers,
    }


def write_json_atomic(path, payload):
    tmp_path = path.with_name(path.name + ".part")
    try:
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def read_manifest(cache_dir):
    path = cache_dir / MANIFEST_FILE
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
        return None
    for key in ("static", "result"):
        entry = manifest.get(key)
        if not isinstance(entry, dict):
            return None
        if not isinstance(entry.get("sha512"), str) or not isinstance(entry.get("size"), int):
            return None
    return manifest


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def summarize(cache_dir, manifest, status):
    counts = (manifest or {}).get("counts") or {}
    payload = {
        "status": status,
        "cache_dir": str(cache_dir),
        "manifest": str(cache_dir / MANIFEST_FILE),
        "data": str(cache_dir / DATA_FILE),
        "static_sha512": (manifest or {}).get("static", {}).get("sha512"),
        "result_sha512": (manifest or {}).get("result", {}).get("sha512"),
        "generated_at": (manifest or {}).get("generated_at"),
        "checked_at": (manifest or {}).get("checked_at"),
        "counts": counts,
    }
    return payload


def emit(payload, as_json):
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print("status:  " + str(payload.get("status")))
    print("cache:   " + str(payload.get("cache_dir")))
    print("data:    " + str(payload.get("data")))
    if payload.get("generated_at"):
        print("built:   " + str(payload.get("generated_at")))
    static_sha = payload.get("static_sha512") or ""
    result_sha = payload.get("result_sha512") or ""
    if static_sha and result_sha:
        print("version: static %s result %s" % (static_sha[:7], result_sha[:7]))
    counts = payload.get("counts") or {}
    if counts:
        print("counts:  %d oiers, %d records, %d schools, %d contests" % (
            counts.get("oiers", 0), counts.get("records", 0),
            counts.get("schools", 0), counts.get("contests", 0),
        ))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Download and cache the OIerDb dataset as JSON.",
    )
    parser.add_argument("--cache-dir", help="cache directory (default: platform cache dir)")
    parser.add_argument("--force", action="store_true", help="re-download every file")
    parser.add_argument("--status", action="store_true", help="print the local manifest without touching the network")
    parser.add_argument("--json", action="store_true", help="print a machine readable summary")
    parser.add_argument("--timeout", type=float, default=60.0, help="per-request timeout in seconds")
    args = parser.parse_args(argv)

    cache_dir = Path(args.cache_dir).expanduser() if args.cache_dir else default_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    static_path = cache_dir / STATIC_FILE
    result_path = cache_dir / RESULT_FILE
    data_path = cache_dir / DATA_FILE
    manifest = read_manifest(cache_dir)

    if args.status:
        payload = summarize(cache_dir, manifest, "status" if manifest else "empty")
        emit(payload, args.json)
        return 0

    try:
        static_info = fetch_info("static", args.timeout)
        result_info = fetch_info("result", args.timeout)
    except CacheError as error:
        if manifest and file_matches(static_path, manifest["static"]) and file_matches(result_path, manifest["result"]) and data_path.is_file():
            log("warning: cannot reach the OIerDb API (%s); using the existing cache" % error)
            payload = summarize(cache_dir, manifest, "offline")
            emit(payload, args.json)
            return 0
        log("error: %s" % error)
        return 2

    static_ok = (not args.force) and file_matches(static_path, static_info)
    result_ok = (not args.force) and file_matches(result_path, result_info)
    data_ok = (
        data_path.is_file()
        and manifest is not None
        and manifest["static"]["sha512"] == static_info["sha512"]
        and manifest["result"]["sha512"] == result_info["sha512"]
        and isinstance(manifest.get("data"), dict)
        and file_matches(data_path, manifest["data"])
    )
    if static_ok and result_ok and data_ok:
        checked = dict(manifest)
        checked["checked_at"] = now_iso()
        write_json_atomic(cache_dir / MANIFEST_FILE, checked)
        payload = summarize(cache_dir, checked, "up-to-date")
        emit(payload, args.json)
        return 0

    try:
        if not static_ok:
            download_from_mirrors(
                "static.%s.json" % static_info["sha512"][:7], static_path, static_info, args.timeout
            )
        if not result_ok:
            download_from_mirrors(
                "result.%s.txt" % result_info["sha512"][:7], result_path, result_info, args.timeout
            )
        if not file_matches(static_path, static_info) or not file_matches(result_path, result_info):
            raise CacheError("downloaded files do not match the published checksums")

        started = time.time()
        static_data = parse_static(static_path.read_bytes())
        oiers = parse_result(result_path)
        generated_at = now_iso()
        version = {"static": static_info, "result": result_info}
        data = build_data(static_data, oiers, generated_at, version)
        write_json_atomic(data_path, data)

        manifest = {
            "schema_version": SCHEMA_VERSION,
            "static": {"sha512": static_info["sha512"], "size": static_info["size"], "file": STATIC_FILE},
            "result": {"sha512": result_info["sha512"], "size": result_info["size"], "file": RESULT_FILE},
            "data": {
                "sha512": sha512_of(data_path),
                "size": data_path.stat().st_size,
                "file": DATA_FILE,
            },
            "data_file": DATA_FILE,
            "generated_at": generated_at,
            "checked_at": generated_at,
            "counts": {
                "oiers": len(data["oiers"]),
                "records": sum(len(oier["records"]) for oier in data["oiers"]),
                "schools": len(data["schools"]),
                "contests": len(data["contests"]),
            },
        }
        write_json_atomic(cache_dir / MANIFEST_FILE, manifest)
        log("rebuilt %s in %.2fs" % (DATA_FILE, time.time() - started))
    except CacheError as error:
        log("error: %s" % error)
        return 2

    payload = summarize(cache_dir, manifest, "updated")
    emit(payload, args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())