# ZZZ 引擎文件

`zzz_engine/` 下的 5 个引擎文件来自 **ZZZAuctionAdvisor 1.4.2**，由发布流程随插件包提供。
文件内容是该项目的编译产物（Python 3.12 marshal 字节码），扩展名改为 `.dat`
以符合插件市场的打包规范；`zzz_worker.py` 会依次查找 `.dat`、`.pyc`、`.bin`。

| 文件 | 大小 | SHA256 |
| --- | --- | --- |
| `auction_capture_bootstrap.dat` | 599,619 B | `151b15fe23a0affbe17836c5b6d7559af46f570be2704f5122b986e20ca2db2a` |
| `strategy.dat` | 179,316 B | `d72d8faa98fa567e0adbef5850471d87c6ffb57b36e64270bf6e85ad4855d78c` |
| `tier_rules.dat` | 8,329 B | `8106a4394e1e6760fae235eec4e8cb44073d2fdeaac397f28673d0d17ff62485` |
| `packed_assets.dat` | 1,708,721 B | `75d003c47b96652f16e7d16ce63f9d339d3c24f4c24f47c09034ed18051decd5` |
| `build_config.dat` | 174 B | `a8f1cdfe799797178b9c2ea89e3b7fa8d4e1d8839ddb79268318fe8bbfc780e0` |

目录结构：

```
zzz_engine/
  auction_capture_bootstrap.dat
  strategy.dat
  tier_rules.dat
  packed_assets.dat
  build_config.dat
  python312.zip        ← 随包附带的 Python 3.12 运行时压缩包
  README.md
```

`python312.zip` 在首次调用引擎时由 `zzz_engine_client.py` 解压到 `zzz_engine/python312/`；
如果本机已有可用的 Python 3.12，则会跳过解压直接使用本机解释器。

缺少引擎文件时插件不会崩溃：会记录一次告警并回退到原拍卖大亨算法。
