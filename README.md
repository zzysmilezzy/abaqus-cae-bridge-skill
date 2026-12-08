# Abaqus/CAE Bridge for Codex

在 **Abaqus/CAE → Plug-ins → Codex Bridge** 中启动桥接后，可以让 Codex 检查、复制或修改当前模型，并在 CAE 窗口中查看操作结果。等待新命令时，CAE 界面仍可手动操作。仓库也包含作业状态与日志检查、视口截图，以及可独立运行的 INP 检查、ODB 提取和单位换算工具。

The skill connects Codex to an open Abaqus/CAE session through a local file bridge. Use **Plug-ins → Codex Bridge → Start / Stop / Status** in CAE. The GUI can process user input while the bridge is idle.

## 可以做什么

| 场景 | 操作 |
| --- | --- |
| 接手已有模型 | 查看模型、零件、装配、集合和表面，确认对象名后再修改。 |
| 边操作边检查 | 在 CAE 中复制模型，分步调整模型并刷新视口，查看各阶段结果。 |
| 排查作业失败 | 查询作业与求解目录，结合 `.sta`、`.log`、`.msg` 和 `.dat` 定位中止或收敛问题。 |
| 快速查看结果 | 以只读方式查看 ODB 的分析步、采样帧和可用输出变量，或导出当前视口图像。 |

## 安装到 Codex

需要 **Windows、本机 Codex、可启动的 Abaqus/CAE 和终端中的 Python 3**。菜单、连接和停止重启已在 **Abaqus/CAE 2021.HF3**（内置 Python 2.7.15）验证。自定义脚本应匹配你安装的 Abaqus 版本。

在 PowerShell 中运行以下命令。也可以从 GitHub 下载 ZIP，将解压后的整个目录放到 `%USERPROFILE%\.agents\skills\abaqus-cae-bridge`。确保 `SKILL.md` 和 `scripts\` 在同一层。

```powershell
$skillDir = Join-Path $env:USERPROFILE '.agents\skills\abaqus-cae-bridge'
New-Item -ItemType Directory -Path (Split-Path -Parent $skillDir) -Force | Out-Null
git clone https://github.com/zzysmilezzy/abaqus-cae-bridge-skill.git $skillDir
```

已经用 Git 安装的用户可运行 `git -C $skillDir pull --ff-only`。用 ZIP 安装的用户可以下载新版，将新版 Skill 文件更新至同一目录。如果当前会话未显示该 Skill，可以新开一个 Codex 会话。

安装或更新 Skill 后，把同一版本的菜单插件复制到 Abaqus 的用户插件目录。

```powershell
$skillDir = Join-Path $env:USERPROFILE '.agents\skills\abaqus-cae-bridge'
$pluginDir = Join-Path $env:USERPROFILE 'abaqus_plugins'
New-Item -ItemType Directory -Path $pluginDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $skillDir 'scripts\codex_abaqus_bridge_plugin.py') -Destination $pluginDir
```

Abaqus 在启动时加载插件。若已打开 CAE，请保存工程后重新打开。插件默认从上述 Skill 目录加载桥接脚本。若 Skill 安装在其他位置，请在启动 CAE 前设置 `CODEX_ABAQUS_BRIDGE_SCRIPTS`，指向实际使用的 `scripts` 目录。

## 首次连接

1. 打开 Abaqus/CAE，进入要检查的模型。
2. 选择 **Plug-ins → Codex Bridge → Start**。用 **Status** 查看是否正在监听以及当前的通信目录。
3. 在 PowerShell 中测试 Codex 与 CAE 的连接。

   ```powershell
   $skillDir = Join-Path $env:USERPROFILE '.agents\skills\abaqus-cae-bridge'
   $sender = Join-Path $skillDir 'scripts\abaqus_bridge_send.py'
   python $sender --ping
   ```

4. 返回 `ABAQUS_BRIDGE_OK`、模型名和视口名后，就可以在 Codex 对话中发出指令。

结束时用 **Plug-ins → Codex Bridge → Stop**，也可以用发送端的 `--stop`。菜单不可用时，可用 **File → Run Script…** 运行 [`scripts/abaqus_cae_bridge.py`](scripts/abaqus_cae_bridge.py) 作为阻塞式备用入口。每个通信目录同时只接受一个 CAE 会话。

桥接脚本默认使用 `E:\Abaqus-Codex job\.abaqus_cae_bridge`。如果没有 E 盘或该目录不可写，可指定一个本机可写目录。下面以能够调用 `abaqus` 命令的 PowerShell 为例。先设置环境变量，再从同一个终端启动 CAE。

```powershell
$env:CODEX_ABAQUS_BRIDGE_DIR = Join-Path $env:LOCALAPPDATA 'AbaqusCodexBridge'
abaqus cae
```

在发送端的终端也设置同一个 `CODEX_ABAQUS_BRIDGE_DIR`，或在发送命令中添加 `--bridge-dir "实际目录"`。可在 CAE 的 **Status** 中确认当前窗口使用的目录。

## 给 Codex 的指令示例

- “连接我打开的 Abaqus/CAE，列出模型、零件和作业。”
- “复制当前模型，在副本上调整网格。每完成一步，刷新视口给我看。”
- “检查 `Job-1` 为什么中止，告诉我关键日志在哪个文件。”
- “读取这个 ODB 的分析步和可用输出变量，并保存当前视口截图。”

如果需要从终端直接操作，可在定义了 `$sender` 的 PowerShell 里使用以下命令。示例中的作业名与文件路径请替换为实际值。

```powershell
python $sender --get-model-info
python $sender --list-jobs
python $sender --monitor-job-status Job-1
python $sender --inspect-odb '.\Job-1.odb'
python $sender --capture-viewport '.\viewport.png'
python $sender --stop
```

要提交 CAE 中已存在的作业，可以运行 `python $sender --submit-job Job-1`。当前版本开启 Abaqus 一致性检查，提交后即返回。请用 `--monitor-job-status Job-1` 和求解日志跟踪进度。提交返回或发送端超时都不能证明求解已完成，发送端超时也不会自动取消作业。

## 离线分析

以下工具可直接检查文件，无需启动 Abaqus/CAE 的图形桥接。运行前把示例路径替换成实际路径。

| 工具 | 能做什么 | 运行环境 |
| --- | --- | --- |
| [`abaqus_diagnostics.py`](scripts/abaqus_diagnostics.py) | 对 INP 进行静态检查，或根据作业文件汇总状态和日志线索 | 系统 Python 3 |
| [`abaqus_odb_extract.py`](scripts/abaqus_odb_extract.py) | 只读提取 ODB 字段、历史输出和能量记录 | 对应版本的 Abaqus Python |
| [`abaqus_units.py`](scripts/abaqus_units.py) | 在 SI 与 N–mm–s–tonne 体系之间转换指定量 | 系统 Python 3 |

```powershell
python (Join-Path $skillDir 'scripts\abaqus_diagnostics.py') inp-check '.\Job-1.inp'
python (Join-Path $skillDir 'scripts\abaqus_diagnostics.py') monitor (Join-Path $PWD 'Job-1')
abaqus python (Join-Path $skillDir 'scripts\abaqus_odb_extract.py') '.\Job-1.odb' --field U
```

INP 检查用于发现常见问题。完整模型检查仍需使用 Abaqus。单位转换只适用于明确采用上述单位体系的任务。ODB 工具的 `ok: true` 表示提取成功，求解状态需另行核实。详见[离线分析与验证说明](references/analysis-workflow.md)。

[参考资料目录](references/upstream-catalog.md)按主题列出脚本和子程序资料。上游来源、版本和兼容性说明见[来源审查](references/source-review.md)，附带参考资料适用[上游 MIT 许可](references/upstream/LICENSE)。

## 工作方式与排查

桥接通过本地目录交换指令。菜单版使用 GUI 定时回调检查请求，由 CAE 内核执行模型和视口操作。单次大网格或长脚本可能暂时占用界面。把长任务拆成几次简短操作，可以在各步之间刷新和检查结果。

- **连接超时** · 用 **Status** 核对通信目录和请求状态。超时的请求可能仍在排队或执行，先检查现场结果再决定是否重发。
- **调试已有模型** · 先查询对象名。在模型副本上试改，便于和原模型对照。
- **结束会话** · 点击 **Stop** 或使用 `--stop`。作业的停止和结果保存由 Abaqus 管理。

桥接会在当前 CAE 会话中执行接收到的 Abaqus Python。请使用自己的本地目录，并仅发送你信任的脚本。

Skill 的详细操作说明见 [`SKILL.md`](SKILL.md)。也可查看[菜单插件](scripts/codex_abaqus_bridge_plugin.py)、[桥接端](scripts/abaqus_cae_bridge.py)和[发送端](scripts/abaqus_bridge_send.py)。
