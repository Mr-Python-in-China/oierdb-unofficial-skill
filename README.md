# oierdb-unofficial-skill

一个用来查 OIerDb 数据的 agent skill。

非官方项目，和 OIerDb 官方没有关系。数据来自
[OIerDb-ng/OIerDb](https://github.com/OIerDb-ng/OIerDb)。

## 它能做什么

- 某个 OI 选手拿过哪些奖（NOIP / CSP / NOI / IOI 等）
- 某个中学的实力：OIerDb 积分、排名、按比赛类型的获奖统计、出过的选手
- 某场比赛的获奖名单与名次
- 按要求筛选选手或学校
- ……

## 目录结构

```
oierdb-unofficial-skill/
├── SKILL.md              # skill 本体：什么时候用、怎么查、数据结构的坑
├── README.md             # 就是这份
├── LICENSE               # AGPL-3.0
└── scripts/
    └── oierdb_cache.py   # 数据缓存下载 + 校验 + 解析
```

## 环境要求

- Python 3.8 以上（脚本只用标准库，不需要 pip install 任何东西）
- 能访问 `oier.api.baoshuo.dev` 与 `cos-1.cdn.baoshuo.xyz`
- 磁盘：缓存目录约 70 MB（`static.json` ~12 MB、`result.txt` ~30 MB、`data.json` ~67 MB）

Windows 上把下面命令里的 `python3` 换成 `python`。

## 安装

告诉你的 agent，安装 https://github.com/Mr-Python-in-China/oierdb-unofficial-skill

或者，如果你的机器上装了 skills CLI，可以手动从仓库装：

```bash
skills add Mr-Python-in-China/oierdb-unofficial-skill
```

## 许可

本项目以 **GNU Affero General Public License v3.0** 发布，全文见 [LICENSE](./LICENSE)。

- 下载、解析逻辑移植自 [OIerDb-ng/OIerDb](https://github.com/OIerDb-ng/OIerDb)（AGPL-3.0），因此本仓库整体沿用 AGPL-3.0 是必须的，不是可选的。
- 运行脚本下载的 OIerDb 数据同样来自该项目，版权归 OIerDb 及其贡献者，使用、转发时请保留署名与来源链接。
- AGPL 只授权代码与数据，**不授权** OIerDb 的名称、商标与徽标。
- 别把下载下来的数据换个许可重新打包分发——那样做不合法。

Copyright (C) 2026 MrPython
