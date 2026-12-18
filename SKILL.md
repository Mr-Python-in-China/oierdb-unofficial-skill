---
name: oierdb-unofficial-skill
description: 查询 OIerDb 信息学奥赛数据（选手成绩与获奖记录、学校竞赛排名与获奖统计、比赛获奖名单）。当用户问某位 OI 选手（如 NOIP/CSP/NOI/IOI 选手）拿过什么奖、某个中学的竞赛实力与获奖情况、某场比赛的获奖名单或名次时使用。Query OIerDb data for Chinese Olympiad in Informatics oiers, schools, contests and awards from a local JSON cache.
---

# OIerDb 非官方数据查询

数据来自 OIerDb（<https://github.com/OIerDb-ng/OIerDb>，AGPL-3.0）。本 skill 把线上的
`static.json` / `result.txt` 下载并解析成一份可查询的 `data.json`，查询必须通过执行代码完成。

## 什么时候更新缓存

- 新对话开始时：先更新。
- 当前用户消息与上一次用户消息相隔超过 1 天：先更新。
- 1 天以内：不必更新，直接查缓存。

脚本本身不做时间判断，"要不要更新"由你根据对话上下文决定。更新很轻：只请求两个
`*.info.json`（各约 150 字节），发布版本的 sha512 没变就一个字节都不下载。

## 运行缓存脚本

在本 SKILL.md 所在目录执行：

```bash
python3 scripts/oierdb_cache.py
```

Windows 上没有 `python3` 时用 `python`。

参数：

| 参数 | 作用 |
| --- | --- |
| `--cache-dir PATH` | 换一个缓存目录（默认见下表） |
| `--json` | 输出机器可读摘要（含 `data` 路径、版本 sha512、条数） |
| `--status` | 不联网，只打印本地 manifest |
| `--force` | 无视版本，全部重新下载 |
| `--timeout 秒` | 单次请求超时，默认 60 |

默认缓存目录：

| 系统 | 路径 |
| --- | --- |
| Linux | `$XDG_CACHE_HOME/oierdb-unofficial-skill`，未设置则为 `~/.cache/oierdb-unofficial-skill` |
| macOS | `~/Library/Caches/oierdb-unofficial-skill` |
| Windows | `%LOCALAPPDATA%\oierdb-unofficial-skill` |

## 缓存文件

| 文件 | 内容 |
| --- | --- |
| `manifest.json` | `static` / `result` / `data` 三个文件的 sha512 与 size、`generated_at`、`checked_at`、`counts` |
| `static.json` | 线上 `static.<sha7>.json` 原文件 |
| `result.txt` | 线上 `result.<sha7>.txt` 原文件 |
| `data.json` | 解析、去环后的查询用数据（约 67 MB，加载约 1.5 秒） |

`data.json` 由脚本整体重写，只读不写。确认缓存是否可用看 `manifest.json` 是否存在且完整。

## data.json 结构

下面用 TypeScript 描述（`?` 表示该键可能在 JSON 里整个缺失，不是 `null`）。

```ts
/** data.json：由 scripts/oierdb_cache.py 生成，每次重建整体覆盖，只读 */
interface OIerDbData {
  /** 结构版本，目前固定为 1；不兼容变更时才递增 */
  schema_version: 1;
  /** 生成时间，ISO 8601 带时区偏移，例如 "2026-12-03T02:40:00+0800" */
  generated_at: string;
  /** 数据来源与版本，引用数据时用这里的 sha512 标注出处 */
  source: {
    /** 上游仓库 */
    repository: string;
    /** 上游许可协议 */
    license: string;
    /** 移植声明：解析逻辑来自 OIerDb，本 skill 为非官方构建 */
    license_notice: string;
    /** 与 manifest.json 的 static.sha512 相同 */
    static_sha512: string;
    /** 与 manifest.json 的 result.sha512 相同 */
    result_sha512: string;
  };
  /** 展示用常量：数组下标就是数据里存的数字下标 */
  constants: {
    /** 奖项下标 -> 奖项名，例如 3 -> "一等奖" */
    awards: string[];
    /** 奖项名 -> 展示颜色 */
    award_colors: Record<string, string>;
    /** 比赛类型下标 -> 类型名，例如 8 -> "CSP提高" */
    contest_types: string[];
    /** 省份下标 -> 省份名，例如 16 -> "辽宁" */
    provinces: string[];
    /** 省级行政区代码 -> 省份名，例如 "AH" -> "安徽" */
    provinces_id_map: Record<string, string>;
    /** 性别编码 -> 名称；JSON 的键是字符串，所以是 "-1" 而不是 -1 */
    genders: Record<"-1" | "0" | "1", string>;
  };
  /** 数据里出现过的入学年份，无序，需要顺序时自己排序 */
  enroll_middle_years: number[];
  /** 比赛列表，下标即 id */
  contests: Contest[];
  /** 学校列表，已按 score 降序，id 不连续 */
  schools: School[];
  /** 选手列表，已按 oierdb_score 降序 */
  oiers: OIer[];
}

interface Contest {
  /** 等于 contests 数组下标 */
  id: number;
  /** 比赛名，例如 "CSP2025提高" */
  name: string;
  /** 年份 */
  year: number;
  /** constants.contest_types 中的名称，不是下标 */
  type: string;
  /** 是否下半年赛季；学年 = fall_semester ? year : year - 1 */
  fall_semester: boolean;
  /** 满分 */
  full_score: number;
  /** 官方公布的参赛人数上限，部分比赛没有 */
  capacity?: number;
  /** capacity，没有则为实际记录人数 */
  length: number;
  /** 奖项名 -> 人数 */
  level_counts: Record<string, number>;
  /** 参赛者 uid，按本场比赛的 rank 升序 */
  contestant_uids: number[];
}

interface School {
  /** 原 static.json 的 schools 下标；空名学校被跳过，所以不连续，不要当数组下标用 */
  id: number;
  /** 学校正式名称 */
  name: string;
  /** 省份中文名，这里已经是名称，不是下标 */
  province: string;
  /** 城市，例如 "南京市" */
  city: string;
  /** OIerDb 学校积分 */
  score: number;
  /** 从 0 开始的排名，按 score 降序，同分同名次 */
  rank: number;
  /** 比赛类型 -> 年份 -> 奖项名 -> 次数；只包含次数大于 0 的组合 */
  award_counts: Record<string, Record<string, Record<string, number>>>;
  /** 在该校出现过的选手 uid，去重，按首次出现顺序 */
  member_uids: number[];
}

interface OIer {
  /** 选手唯一 id */
  uid: number;
  /** 姓名 */
  name: string;
  /** 小写姓名，用于不区分大小写匹配；中文名与 name 相同 */
  lowered_name: string;
  /** 姓名首拼，例如 "wmh" */
  initials: string;
  /** 性别：-1 女 / 0 不详 / 1 男 */
  gender: -1 | 0 | 1;
  /** 入学（初中/高中入学）年份 */
  enroll_middle: number;
  /** OIerDb 积分，oiers 就按它降序排列 */
  oierdb_score: number;
  /** CCF 分数 */
  ccf_score: number;
  /** CCF 等级 */
  ccf_level: number;
  /** 从 0 开始的全局名次，同分同名次 */
  rank: number;
  /** 出现过的省份下标，去重，按出现顺序；展示前用 constants.provinces 映射 */
  provinces: number[];
  /** 该选手的全部获奖记录 */
  records: OIerRecord[];
}

interface OIerRecord {
  /** 对应 contests 的 id */
  contest_id: number;
  /** 对应 schools 的 id */
  school_id: number;
  /** constants.awards 的下标，例如 3 -> "一等奖" */
  award: number;
  /** 该场比赛名次，从 1 开始（注意与 OIer.rank 的 0 起不同） */
  rank: number;
  /** constants.provinces 的下标 */
  province: number;
  /** 该场得分；缺省表示这一场没有分数记录 */
  score?: number;
  /** 该场比赛时的入学年份；与 is_stay_down 一起出现或一起缺省 */
  enroll_middle?: number;
  /** 是否留级，仅当 enroll_middle 存在时出现 */
  is_stay_down?: boolean;
}
```

## 查询方式

必须写代码读 `data.json` 再筛选，不要把整个对象打印出来，也不要把 `oiers` 全量输出。

```python
import json
from pathlib import Path

DATA = Path("/home/<user>/.cache/oierdb-unofficial-skill/data.json")  # 换成实际路径
db = json.loads(DATA.read_text(encoding="utf-8"))
C = db["constants"]
contests = {c["id"]: c for c in db["contests"]}
schools = {s["id"]: s for s in db["schools"]}
```

按姓名查选手：

```python
key = "王茂骅"
for o in db["oiers"]:
    if key in o["name"] or key.lower() in o["lowered_name"]:
        print(o["uid"], o["name"], o["oierdb_score"], o["rank"],
              [C["provinces"][p] for p in o["provinces"]])
        for r in o["records"]:
            print("  ", contests[r["contest_id"]]["name"], C["awards"][r["award"]],
                  "rank", r["rank"], C["provinces"][r["province"]])
```

按学校查（排名、获奖统计、成员）：

```python
name = "南京外国语学校"
for s in db["schools"]:
    if s["name"] == name:
        print(s["rank"], s["province"], s["score"])
        print(s["award_counts"].get("CSP提高", {}).get("2025"))
        print(len(s["member_uids"]))
        break
```

按比赛查获奖名单：

```python
target = next(c for c in db["contests"] if c["name"] == "CSP2025提高")
by_uid = {o["uid"]: o for o in db["oiers"]}
rows = []
for uid in target["contestant_uids"]:
    o = by_uid[uid]
    rec = next(r for r in o["records"] if r["contest_id"] == target["id"])
    rows.append((rec["rank"], o["name"], C["awards"][rec["award"]], schools[rec["school_id"]]["name"]))
print(rows[:20])
```

## 语义与坑

- `contests` / `schools` 用 id 做字典，别用列表下标，学校 id 有空洞。
- `provinces`、`awards`、`contest_types` 里的都是下标，展示前必须映射成名称；`School.province` 已经是名称。
- `oiers` 已按 `oierdb_score` 降序排列，`rank` 是 0 起的全局名次；比赛内 `rank` 是 1 起。
- 一个选手的 `records` 可能没有任何 `score`；不要假设存在。
- 姓名检索同时匹配 `name` 和 `lowered_name`，中文同形字以 `name` 为准。
- `enroll_middle_years` 是无序集合，需要顺序时自己 `sorted()`。
- `data.json` 约 67 MB，一次 `json.load` 约 1.5 秒；一次查询只加载一次，不要循环里重复读文件。
- **一个选手的信息可能被拆成多个人**。由于官方记录没有给出身份编号，数据库处理时只能根据姓名和学校等信息判断是否为同一个人。如果遇到转学等情况，一个人的记录可能被拆成多条。可能需要按照姓名查询有没有疑似被错误拆分的选手，自行判断是否应该合并，并提醒用户反常情况。

## 出错处理

- 退出码 `2`：网络不可达或校验失败。若脚本提示 `using the existing cache`，可以继续用旧数据，但要告诉用户数据可能不是最新。
- 没有缓存且下载失败：直接告诉用户当前拿不到数据，不要凭记忆编造选手成绩。
- 下载会先试 `cos-1.cdn.baoshuo.xyz/oier`，失败自动回退到 `oier.api.baoshuo.dev`；某些网络下 CDN 返回 403 属正常。
- 校验严格：下载后比对 `size` 与 `sha512`，不一致会换源重试。

