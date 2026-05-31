# 无人机飞控数据分析系统

基于Go和Python的无人机飞行日志分析系统，用于评估不同风速下的侧翻风险。

## 系统架构

```
无人机日志 → Go网关(HTTP接口) → 存储 → Python分析核心 → 数据库 → 结果查询
```

### 组件说明

1. **Go网关** (`go-gateway/`)
   - HTTP接口接收飞行日志上传
   - 元数据存储到SQLite数据库
   - 通过NATS消息队列通知Python进行分析

2. **Python分析核心** (`python-core/`)
   - 日志解析和数据清洗
   - 风阻系数拟合（基于空气动力学模型）
   - 倾斜趋势分析和侧翻风险计算
   - 结果写回数据库

## 目录结构

```
bc4/
├── go-gateway/           # Go语言上传网关
│   ├── cmd/             # 主程序入口
│   ├── internal/        # 内部包
│   │   ├── api/         # HTTP API处理
│   │   ├── storage/     # 数据库存储
│   │   └── queue/       # 消息队列
│   └── go.mod
├── python-core/         # Python分析核心
│   ├── aerodynamics/    # 空气动力学分析
│   ├── utils/           # 工具函数（日志解析）
│   ├── worker.py        # 分析工作进程
│   ├── test_analysis.py # 测试脚本
│   └── requirements.txt
├── data/                # 数据目录
│   ├── raw/            # 原始日志
│   └── processed/      # 处理结果
└── database/           # SQLite数据库文件
```

## 快速开始

### 1. 安装Python依赖

```bash
cd python-core
pip install -r requirements.txt
```

### 2. 运行测试

```bash
cd python-core
python test_analysis.py
```

### 3. 启动Python分析Worker

```bash
cd python-core
python worker.py
```

### 4. 编译并启动Go网关

```bash
cd go-gateway
go mod tidy
go run cmd/main.go
```

## API接口

### 上传飞行日志

```http
POST /api/upload
Content-Type: multipart/form-data

Form Data:
- logfile: 日志文件(.log, .csv, .txt)
- drone_id: 无人机ID(可选)
```

响应：
```json
{
  "flight_id": "uuid",
  "status": "success",
  "message": "File uploaded successfully, analysis in progress"
}
```

### 查询分析状态

```http
GET /api/status/:flight_id
```

### 获取分析结果

```http
GET /api/result/:flight_id
```

响应包含：
- `drag_coefficient`: 风阻系数
- `critical_wind_speed`: 临界侧翻风速(m/s)
- `wind_level`: 蒲福风级
- `tilt_trend_data`: 倾斜趋势曲线(JSON)
- `drag_curve_data`: 风阻曲线(JSON)
- `confidence`: 分析置信度

## 分析算法说明

### 风阻系数计算

基于二次风阻模型：
```
F_drag = 0.5 * ρ * v² * Cd * A
```
其中：
- ρ = 1.225 kg/m³（空气密度）
- v = 飞行速度
- Cd = 风阻系数（待拟合）
- A = 迎风面积

### 临界侧翻风速计算

基于力矩平衡模型：
1. 计算恢复力矩 = 重力 × 机臂长度
2. 计算风力矩 = 风压力 × 力臂
3. 当风力矩超过恢复力矩时，无人机侧翻

### 蒲福风级对应关系

| 风级 | 风速范围(m/s) | 描述 |
|------|---------------|------|
| 0 | < 0.3 | 无风 |
| 3 | 3.4-5.4 | 微风 |
| 5 | 8.0-10.7 | 清风 |
| 7 | 13.9-17.1 | 劲风 |
| 10 | 24.5-28.4 | 狂风 |

## 支持的日志格式

系统支持常见的开源飞控日志格式：
- Betaflight/Blackbox日志
- Ardupilot/Pixhawk日志
- CSV格式日志（需包含以下字段）

必需字段：
- Roll, Pitch, Yaw: 姿态角
- AccX, AccY, AccZ: 三轴加速度
- Motor1-Motor4: 电机输出

## 配置参数

在 `FlightAnalyzer` 中可配置：
- `drone_mass`: 无人机质量(kg)，默认1.5
- `wing_area`: 迎风面积(m²)，默认0.04
- `arm_length`: 机臂长度(m)，默认0.25
- `max_tilt_angle`: 最大安全倾斜角(度)，默认45
