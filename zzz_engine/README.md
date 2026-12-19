# 引擎文件由使用者自行提供，不随本仓库分发

`zzz_engine/` 下的这 5 个文件来自 **ZZZAuctionAdvisor 1.4.2**，是其编译产物，
本项目不代为分发。请自行获取后放入本目录：

| 文件 | 大小 | SHA256 |
| --- | --- | --- |
| `auction_capture_bootstrap.bin` | 599,619 B | `151b15fe23a0affbe17836c5b6d7559af46f570be2704f5122b986e20ca2db2a` |
| `strategy.pyc` | 179,316 B | `d72d8faa98fa567e0adbef5850471d87c6ffb57b36e64270bf6e85ad4855d78c` |
| `tier_rules.pyc` | 8,329 B | `8106a4394e1e6760fae235eec4e8cb44073d2fdeaac397f28673d0d17ff62485` |
| `packed_assets.pyc` | 1,708,721 B | `75d003c47b96652f16e7d16ce63f9d339d3c24f4c24f47c09034ed18051decd5` |
| `build_config.pyc` | 174 B | `a8f1cdfe799797178b9c2ea89e3b7fa8d4e1d8839ddb79268318fe8bbfc780e0` |

放置后的结构：

```
zzz_engine/
  auction_capture_bootstrap.bin
  strategy.pyc
  tier_rules.pyc
  packed_assets.pyc
  build_config.pyc
  python312/          ← 可选，Python 3.12 运行时
    python.exe
```

缺少这些文件时插件不会崩溃：会记录一次告警并回退到原拍卖大亨算法。
