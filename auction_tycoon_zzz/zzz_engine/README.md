# ZZZ 引擎文件

`zzz_engine/` 下的 5 个引擎文件来自 **ZZZAuctionAdvisor 1.4.2**，由发布流程随插件包提供。
文件内容是该项目的编译产物（Python 3.12 字节码，带标准 `.pyc` 文件头），扩展名用 `.dat`
以避免把编译缓存打进插件包。`zzz_worker.py` 会依次查找 `.dat`、`.pyc`、`.bin`，
并用 Python 自带的无源码加载器（`importlib.machinery.SourcelessFileLoader`）导入。

| 文件 | 大小 | SHA256 |
| --- | --- | --- |
| `auction_capture_bootstrap.dat` | 599,635 B | `aad7545ab114c14b8387a2de3342fc5b42f8569a43a16a536396773af82947ff` |
| `strategy.dat` | 179,332 B | `4bf53ca2cfba3b74335587874ada218c670d573ab0e7e40f0cf0ed336a678120` |
| `tier_rules.dat` | 8,345 B | `fb835656d8e08934c6781586e5c741d49cb81cf4b3e47ad0697fb28780d6da8e` |
| `packed_assets.dat` | 1,708,737 B | `b64565488340962e8013248afc75a1fdf0cb140d7b696c3f2d2dd7b715a0f612` |
| `build_config.dat` | 174 B | `a8f1cdfe799797178b9c2ea89e3b7fa8d4e1d8839ddb79268318fe8bbfc780e0` |

`auction_capture_bootstrap.dat` 被导入时会自行把内嵌的 8 个子模块注册进 `sys.modules`；
`build_config` 由 worker 以 `MID_MIYABI_ONLY = False` 的桩模块提供，不读取该文件。

目录结构：

```
zzz_engine/
  auction_capture_bootstrap.dat
  strategy.dat
  tier_rules.dat
  packed_assets.dat
  build_config.dat
  python312_part1.zip   ← 随包附带的 Python 3.12 运行时（解释器与 DLLs）
  python312_part2.zip   ← 随包附带的 Python 3.12 运行时（标准库 Lib）
  README.md
```

两个运行时压缩包在首次调用引擎时由 `zzz_engine_client.py` 解压到 `zzz_engine/python312/`，
解压完成后写入 `.runtime_ready` 标记；拆成两个包是为了让插件包内每个条目都小于插件市场的
8 MB 单条目扫描上限。如果本机已有可用的 Python 3.12，则会跳过解压直接使用本机解释器。

缺少引擎文件时插件不会崩溃：会记录一次告警并回退到原拍卖大亨算法。
