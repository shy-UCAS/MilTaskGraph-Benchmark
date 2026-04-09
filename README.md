# MilTaskGraph 标注工作流说明

## 完整流程总览

```
┌─────────────────────────────────────────────────────────────┐
│ 标注者手写 (~109行)                                          │
│                                                             │
│  MTG_000001_input.yaml                                      │
│  ├── meta (难度/现象标签)            ~10行                    │
│  ├── input (原始+规范化指令)          ~15行                    │
│  ├── grounding (实体/别名/指代/条件)  ~25行                    │
│  ├── atomic_events (原子事件清单)     ~15行                    │
│  ├── relations (事件间关系)           ~15行                    │
│  ├── decomposition (段+拓扑)          ~25行                    │
│  └── satisfiable (可满足性判断)        ~2行                    │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
              python expand_sample.py
              MTG_000001_input.yaml
              --output-dir ./output
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│ 自动生成 4个文件                                             │
│                                                             │
│ ① MTG_000001_full.yaml       (526行，Part A + Part B)       │
│ ② MTG_000001_benchmark.yaml  (414行，仅Part A，公开发布)     │
│ ③ MTG_000001_framework.yaml  (115行，仅Part B，训练专用)     │
│ ④ MTG_000001_validate.log    (46行，校验报告)                │
└─────────────────────────────────────────────────────────────┘
```

## 每个输出文件的用途

| 文件 | 内容 | 用途 |
|------|------|------|
| `_full.yaml` | 完整sample | 你自己存档，包含所有层 |
| `_benchmark.yaml` | benchmark core | 对外发布，任何方法都能评测 |
| `_framework.yaml` | framework views | 你的多Agent Code-as-Plan训练用 |
| `_validate.log` | 校验报告 | 检查标注质量 |

## 自动派生逻辑

脚本内部按以下6步派生：

### Step 1: 校验人工标注
- 检查必须字段是否存在
- 检查event_id唯一性
- 检查relations中from/to引用的event_id是否存在
- 检查segments中引用的event_id是否存在
- 检查entry_deps引用的segment_id是否存在
- 检查topology引用的segment_id是否存在
- 检查事件覆盖率（是否有孤立事件）
- 检查实体覆盖率（events中引用的executor/target是否在grounding中定义）

### Step 2: 派生 graph_gold
- 每个 atomic_event → 一个 graph node (N1, N2, ...)
- 每个 relation → 一条 graph edge
- 自动计算 is_dag、num_sources、num_sinks

### Step 3: 派生 constraints_gold
- sequential/conditional/conditional_trigger边 → precedence约束 `start(Nj) >= end(Ni)`
- conditional边的condition → trigger约束 `condition => enabled(Nj)`
- sync_arrival关系 → 同步约束 `end(Ni) == end(Nj) == end(Nk)`
- 自动去重

### Step 4: 派生 meta 统计量
- 自动数 num_fleets, num_segments, num_nodes, num_edges
- 计算 max_segment_depth（段间依赖链最大深度）
- 计算 dag_width（最大并行宽度）
- 计算 dag_depth（关键路径长度）

### Step 5: 派生 verification_gold
- 实体覆盖完整性检查
- 关键路径计算
- satisfiable直接取人工标注值

### Step 6: 派生 framework_views
- commander_output: 从 decomposition 换格式
- planner_outputs: 从 events + relations 按segment分组，
  生成META声明 + NetworkX+Z3代码
  节点命名规则：solo段 T{fleet编号}_{序号}，coalition段 TC_{序号}，global段 TG_{序号}
- integration_output: 从 topology 生成段间连接边代码

## 标注者操作步骤

### 1. 复制模板
```bash
cp templates/minimal_input_template.yaml my_samples/MTG_000002_input.yaml
```

### 2. 填写标注
用任何文本编辑器打开，按模板注释填写6个核心层。

### 3. 运行转换
```bash
python expand_sample.py my_samples/MTG_000002_input.yaml --output-dir my_samples/output
```

### 4. 检查校验报告
```bash
cat my_samples/output/MTG_000002_validate.log
```
如果有ERROR，修正input文件后重新运行。

### 5. 人工复查派生结果
打开 `_full.yaml`，重点检查：
- graph_gold的edges是否完整（脚本只能从relations派生，不会猜测隐含边）
- constraints_gold是否遗漏了人工能想到但relations中未显式表达的约束
- framework_views中的code是否符合你的代码规范

### 6. 如需修正派生结果
直接编辑 `_full.yaml`，而不是修改input重新生成。
派生结果是起点，不是终点。

## 批量处理

```bash
# 批量转换所有标注
for f in my_samples/MTG_*_input.yaml; do
    python expand_sample.py "$f" --output-dir my_samples/output
done

# 批量检查是否有校验错误
grep -l "ERROR" my_samples/output/*_validate.log
```

## 目录结构建议

```
mtg_toolkit/
├── templates/
│   └── minimal_input_template.yaml    # 空白标注模板
├── examples/
│   ├── MTG_000001_input.yaml          # 标注示例（人工写的）
│   └── output/
│       ├── MTG_000001_full.yaml       # 完整sample
│       ├── MTG_000001_benchmark.yaml  # benchmark core
│       ├── MTG_000001_framework.yaml  # framework views
│       └── MTG_000001_validate.log    # 校验报告
├── my_samples/                        # 你的正式标注
│   ├── MTG_000002_input.yaml
│   ├── MTG_000003_input.yaml
│   └── output/
├── expand_sample.py                   # 转换脚本
└── README.md                          # 本文件
