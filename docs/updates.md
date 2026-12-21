# 单文件包离线增量更新

适用于完整的 `agent-ensemble.pyz`。Mac 应用和 Codex 插件请分别使用对应安装包。更新工具不联网，不运行待安装包里的代码，也不改动任务库。

## 从旧版更新

1. 核对当前包的版本，选择与它匹配的差异文件。请从可信发布渠道另行核对**目标完整包**的 SHA-256。只有差异文件时不要自行采信其中的摘要。
2. 在旧包所在目录运行下面的命令。示例将差异文件命名为 `change.aep`。将第一行替换为可信的 64 位十六进制摘要。1.6 等旧版没有内置更新命令，可从新版源码的 `agent_ensemble/` 目录取得独立的 `updates.py`。

```sh
EXPECTED="目标完整包的 SHA-256"
python3 updates.py check agent-ensemble.pyz change.aep --sha256 "$EXPECTED"
python3 updates.py apply agent-ensemble.pyz change.aep next.pyz --sha256 "$EXPECTED"
```

已有内置命令时，将 `python3 updates.py` 换成 `python3 agent-ensemble.pyz update`。检查仅在内存中进行，应用时会重新校验。新路径必须尚不存在，所在目录需支持硬链接。如果原包不匹配或更新失败，可继续使用原包，或下载可信的完整包。

3. 等待在途任务完成。核对项目和任务库路径，用原包停止后台，再用新包启动。重开控制台时使用新链接。命令会打印私有访问链接，请勿转发。

```sh
PROJECT="/项目绝对路径"
python3 agent-ensemble.pyz --project "$PROJECT" stop
python3 next.pyz --project "$PROJECT" start
```

如需回退，先用 `next.pyz` 停止服务，再用原包启动。切换程序版本不会回滚数据，跨版本切换前应核对数据兼容性并保留备份。

## 生成差异文件

在源码根目录执行。发布时标清基线和目标版本，附完整包的独立校验值。

```sh
python3 -B agent_ensemble/updates.py build old.pyz new.pyz change.aep
shasum -a 256 old.pyz new.pyz
```

工具直接复用旧包中未改变的 ZIP 记录，差异中只保存来源偏移、长度和改变的字节，重建结果与目标包逐字节一致。输入文件上限为 8 MiB，单包最多 256 个文件，展开体积上限为 32 MiB。若差异比完整包大，直接分发完整包更合适。
