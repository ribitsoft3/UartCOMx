# UartCOMx - 多路串口日志监控台

基于 PySide6 的多路串口监控工具，支持同时监控多个串口，日志窗口支持 Win11 风格贴靠布局。

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![PySide6](https://img.shields.io/badge/PySide6-6.5+-green)
![License](https://img.shields.io/badge/License-MIT-yellow)

## 功能特性

- **多路串口同时监控** — 自动识别串口，支持同时打开多个串口并分别显示日志
- **自定义波特率** — 内置常用波特率，支持自定义输入任意波特率
- **Win11 贴靠布局** — 日志窗口支持拖拽贴靠：最大化 / 左右半屏 / 四分屏
- **日志录制** — 支持将日志导出为 JSONL 格式文件
- **多窗口管理** — 支持拖拽创建日志窗、浮动窗口、窗口吸附
- **深色主题** — GitHub 风格深色 UI，长时间使用不疲劳
- **配置管理** — 支持保存 / 导出 / 加载串口配置，启动时自动恢复上次设置
- **串口别名** — 为每个串口设置自定义别名，方便识别

## 安装

```bash
pip install -r requirements.txt
```

依赖：
- `PySide6 >= 6.5.0`
- `pyserial >= 3.5`

## 运行

```bash
python main.py
```

## 使用说明

### 基本操作

1. 启动后左侧面板会自动识别可用串口
2. 在左侧配置区设置波特率、数据位、校验位、停止位
3. 从工具箱拖拽「新建日志窗」到右侧工作区
4. 将左侧串口拖拽到日志窗上即可开始监控

### 窗口贴靠布局

拖动日志窗口到工作区边缘触发贴靠：

| 拖动位置 | 贴靠效果 |
|---------|---------|
| 顶部中央 | 最大化 |
| 左侧边缘 | 左半屏 |
| 右侧边缘 | 右半屏 |
| 左上角 | 左上四分之一 |
| 右上角 | 右上四分之一 |
| 左下角 | 左下四分之一 |
| 右下角 | 右下四分之一 |

拖离贴靠区域即可恢复自由浮动。

### 配置管理

- **保存设置** — 将当前配置保存到程序目录下的 `uart_config.json`
- **导出设置** — 将配置导出到指定路径
- **加载设置** — 从文件导入配置

## 项目结构

```
UartCOMx/
├── main.py              # 程序入口，深色主题初始化
├── main_window.py       # 主窗口：侧边栏、工作区、配置管理
├── log_window.py        # 日志窗口：日志显示、录制、贴靠布局
├── serial_worker.py     # 串口读写线程
├── requirements.txt     # 依赖列表
└── uart_config.json     # 自动生成的配置文件
```

## 打包为 EXE

```bash
pip install pyinstaller
pyinstaller UartCOMx.spec
```

打包产物在 `dist/` 目录下。

## License

MIT
