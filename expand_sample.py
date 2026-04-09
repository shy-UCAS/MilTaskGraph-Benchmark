#!/usr/bin/env python3
"""
MilTaskGraph 标注转换工具 v1.0
用法: python expand_sample.py input.yaml [--output-dir ./output]

输入: 人工标注的最小输入文件 (~80行)
输出: 4个文件
  1. MTG_XXXXXX_full.yaml        — 完整benchmark sample (Part A + Part B)
  2. MTG_XXXXXX_benchmark.yaml   — 仅benchmark core (Part A，用于公开发布)
  3. MTG_XXXXXX_framework.yaml   — 仅framework views (Part B，用于训练)
  4. MTG_XXXXXX_validate.log     — 自动校验报告
"""

import yaml
import argparse
import os
import sys
import copy
from collections import defaultdict
from datetime import datetime


# ================================================================
# 第一步：加载并校验人工标注
# ================================================================

def load_input(path: str) -> dict:
    with open(path, 'r', encoding='utf-8') as f:
        data = yaml.safe_load(f)
    return data


def validate_input(data: dict) -> list:
    """校验人工标注的完整性和一致性，返回错误列表"""
    errors = []
    warnings = []

    # --- 必须字段存在性检查 ---
    required_top = ['sample_id', 'meta', 'input', 'grounding',
                    'atomic_events', 'relations', 'decomposition', 'satisfiable']
    for field in required_top:
        if field not in data:
            errors.append(f"[MISSING] 顶层缺少必须字段: {field}")

    if not data.get('input', {}).get('instruction_raw'):
        errors.append("[MISSING] input.instruction_raw 为空")
    if not data.get('input', {}).get('instruction_normalized'):
        warnings.append("[WARN] input.instruction_normalized 为空，建议补充")

    # --- 事件ID唯一性 ---
    event_ids = [e['event_id'] for e in data.get('atomic_events', [])]
    if len(event_ids) != len(set(event_ids)):
        errors.append(f"[DUPLICATE] atomic_events 中存在重复 event_id")

    # --- 关系引用合法性 ---
    for rel in data.get('relations', []):
        if rel.get('from') not in event_ids:
            errors.append(f"[REF] relation {rel.get('rel_id')}: from={rel.get('from')} 不在 atomic_events 中")
        if rel.get('to') not in event_ids:
            errors.append(f"[REF] relation {rel.get('rel_id')}: to={rel.get('to')} 不在 atomic_events 中")

    # --- segment引用合法性 ---
    seg_ids = [s['segment_id'] for s in data.get('decomposition', {}).get('segments', [])]
    for seg in data.get('decomposition', {}).get('segments', []):
        for ev in seg.get('events', []):
            if ev not in event_ids:
                errors.append(f"[REF] segment {seg['segment_id']}: event {ev} 不在 atomic_events 中")
        for dep in seg.get('entry_deps', []):
            if dep not in seg_ids:
                errors.append(f"[REF] segment {seg['segment_id']}: entry_dep {dep} 不在 segments 中")
        if seg.get('exit_event') not in event_ids:
            errors.append(f"[REF] segment {seg['segment_id']}: exit_event {seg.get('exit_event')} 不在 atomic_events 中")

    # --- topology引用合法性 ---
    for topo in data.get('decomposition', {}).get('topology', []):
        if topo.get('from') not in seg_ids:
            errors.append(f"[REF] topology: from={topo.get('from')} 不在 segments 中")
        if topo.get('to') not in seg_ids:
            errors.append(f"[REF] topology: to={topo.get('to')} 不在 segments 中")

    # --- 事件覆盖率检查 ---
    events_in_segments = set()
    for seg in data.get('decomposition', {}).get('segments', []):
        events_in_segments.update(seg.get('events', []))
    orphan_events = set(event_ids) - events_in_segments
    if orphan_events:
        warnings.append(f"[WARN] 以下事件未被任何 segment 引用: {orphan_events}")

    # --- 实体覆盖率检查 ---
    entity_ids = {e['id'] for e in data.get('grounding', {}).get('entities', [])}
    executors_in_events = set()
    targets_in_events = set()
    for ev in data.get('atomic_events', []):
        exc = ev.get('executor')
        if isinstance(exc, list):
            executors_in_events.update(exc)
        elif exc:
            executors_in_events.add(exc)
        tgt = ev.get('target')
        if tgt:
            targets_in_events.add(tgt)
    referenced = executors_in_events | targets_in_events
    ungrounded = referenced - entity_ids
    if ungrounded:
        warnings.append(f"[WARN] 以下实体在events中引用但未在grounding中定义: {ungrounded}")

    return errors, warnings


# ================================================================
# 第二步：自动派生 graph_gold
# ================================================================

def derive_graph_gold(data: dict) -> dict:
    """从 atomic_events + relations 派生 graph_gold"""
    events = data['atomic_events']
    relations = data['relations']
    segments = data['decomposition']['segments']

    # 建立 event → segment 映射
    event_to_seg = {}
    for seg in segments:
        for ev_id in seg.get('events', []):
            event_to_seg[ev_id] = seg['segment_id']

    # 生成节点（每个event → 一个node）
    nodes = []
    for i, ev in enumerate(events):
        node = {
            'id': f"N{i+1}",
            'ref_event': ev['event_id'],
            'executor': ev['executor'],
            'action': ev['action'],
            'target': ev.get('target'),
            'segment': event_to_seg.get(ev['event_id'], 'unknown')
        }
        # 保留额外参数（condition, trigger等）
        for key in ['condition', 'trigger']:
            if key in ev:
                node[key] = ev[key]
        nodes.append(node)

    # event_id → node_id 映射
    eid_to_nid = {ev['event_id']: f"N{i+1}" for i, ev in enumerate(events)}

    # 生成边（每个relation → 一条edge）
    edges = []
    for rel in relations:
        edge = {
            'from': eid_to_nid[rel['from']],
            'to': eid_to_nid[rel['to']],
            'type': rel['type']
        }
        if 'condition' in rel:
            edge['condition'] = rel['condition']
        edges.append(edge)

    # 计算图属性
    from_set = {e['from'] for e in edges}
    to_set = {e['to'] for e in edges}
    all_nodes_ids = {n['id'] for n in nodes}
    sources = all_nodes_ids - to_set
    sinks = all_nodes_ids - from_set

    # DAG检查（简易拓扑排序）
    is_dag = _check_dag(nodes, edges)

    return {
        'nodes': nodes,
        'edges': edges,
        'properties': {
            'is_dag': is_dag,
            'num_sources': len(sources),
            'num_sinks': len(sinks),
            'num_nodes': len(nodes),
            'num_edges': len(edges)
        }
    }


def _check_dag(nodes, edges):
    """简易DAG检测"""
    adj = defaultdict(list)
    in_degree = defaultdict(int)
    all_ids = {n['id'] for n in nodes}
    for e in edges:
        adj[e['from']].append(e['to'])
        in_degree[e['to']] += 1
    queue = [n for n in all_ids if in_degree[n] == 0]
    visited = 0
    while queue:
        cur = queue.pop(0)
        visited += 1
        for nxt in adj[cur]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)
    return visited == len(all_ids)


# ================================================================
# 第三步：自动派生 constraints_gold
# ================================================================

def derive_constraints_gold(data: dict, graph_gold: dict) -> dict:
    """从 relations + graph_gold 派生形式化约束"""
    events = data['atomic_events']
    relations = data['relations']
    eid_to_nid = {ev['event_id']: f"N{i+1}" for i, ev in enumerate(events)}

    constraints = []
    cid = 0

    for rel in relations:
        n_from = eid_to_nid[rel['from']]
        n_to = eid_to_nid[rel['to']]

        if rel['type'] in ('sequential', 'conditional', 'conditional_trigger', 'barrier'):
            cid += 1
            constraints.append({
                'id': f"TC{cid}",
                'type': 'precedence',
                'expr': f"start({n_to}) >= end({n_from})",
                'nodes': [n_from, n_to]
            })

        if rel['type'] == 'conditional' and 'condition' in rel:
            cid += 1
            constraints.append({
                'id': f"CC{cid}",
                'type': 'trigger',
                'expr': f"{rel['condition']} => enabled({n_to})",
                'nodes': [n_to]
            })

        if rel['type'] == 'conditional_trigger' and 'condition' in rel:
            cid += 1
            constraints.append({
                'id': f"CC{cid}",
                'type': 'trigger',
                'expr': f"{rel['condition']} => enabled({n_to})",
                'nodes': [n_to]
            })

    # 同步到达约束：收集所有sync_arrival关系的目标节点
    sync_targets = defaultdict(list)
    for rel in relations:
        if rel['type'] == 'sync_arrival':
            n_from = eid_to_nid[rel['from']]
            n_to = eid_to_nid[rel['to']]
            sync_targets[n_to].append(n_from)

    for target_node, source_nodes in sync_targets.items():
        all_sync = source_nodes + [target_node]
        if len(all_sync) >= 2:
            cid += 1
            expr_parts = " == ".join([f"end({n})" for n in all_sync])
            constraints.append({
                'id': f"SC{cid}",
                'type': 'sync_arrival',
                'expr': expr_parts,
                'nodes': all_sync
            })

    # 去重（同一对节点的precedence只保留一条）
    seen = set()
    deduped = []
    for c in constraints:
        key = (c['type'], c['expr'])
        if key not in seen:
            seen.add(key)
            deduped.append(c)

    return deduped


# ================================================================
# 第四步：自动派生 meta 统计量
# ================================================================

def derive_meta_stats(data: dict, graph_gold: dict) -> dict:
    """自动计算结构复杂度指标"""
    segments = data['decomposition']['segments']
    topology = data['decomposition'].get('topology', [])
    events = data['atomic_events']

    num_fleets = len([e for e in data['grounding']['entities'] if e['type'] == 'fleet'])
    num_segments = len(segments)
    num_solo = len([s for s in segments if s['type'] == 'solo'])
    num_coalition = len([s for s in segments if s['type'] == 'coalition'])
    num_global = len([s for s in segments if s['type'] == 'global'])

    # 计算DAG宽度（最大并行segment数 = 入度为0的segment数）
    seg_in_degree = defaultdict(int)
    for t in topology:
        seg_in_degree[t['to']] += 1
    dag_width = len([s for s in segments if seg_in_degree[s['segment_id']] == 0])

    # 计算segment依赖深度（最长依赖链）
    seg_depth = {}
    seg_ids = {s['segment_id'] for s in segments}

    def get_depth(sid):
        if sid in seg_depth:
            return seg_depth[sid]
        seg = next((s for s in segments if s['segment_id'] == sid), None)
        if not seg or not seg.get('entry_deps'):
            seg_depth[sid] = 0
            return 0
        d = max(get_depth(dep) for dep in seg['entry_deps'] if dep in seg_ids) + 1
        seg_depth[sid] = d
        return d

    for s in segments:
        get_depth(s['segment_id'])
    max_segment_depth = max(seg_depth.values()) if seg_depth else 0

    # 计算DAG关键路径长度（最长节点链）
    edges = graph_gold['edges']
    adj = defaultdict(list)
    for e in edges:
        adj[e['from']].append(e['to'])

    node_ids = [n['id'] for n in graph_gold['nodes']]
    longest = {}

    def get_longest(nid):
        if nid in longest:
            return longest[nid]
        if not adj[nid]:
            longest[nid] = 1
            return 1
        l = max(get_longest(nxt) for nxt in adj[nid]) + 1
        longest[nid] = l
        return l

    for nid in node_ids:
        get_longest(nid)
    dag_depth = max(longest.values()) if longest else 0

    return {
        'num_fleets': num_fleets,
        'num_segments': num_segments,
        'num_solo_segments': num_solo,
        'num_coalition_segments': num_coalition,
        'num_global_segments': num_global,
        'num_events': len(events),
        'num_nodes': graph_gold['properties']['num_nodes'],
        'num_edges': graph_gold['properties']['num_edges'],
        'max_segment_depth': max_segment_depth,
        'dag_width': dag_width,
        'dag_depth': dag_depth
    }


# ================================================================
# 第五步：自动派生 verification_gold
# ================================================================

def derive_verification_gold(data: dict, graph_gold: dict) -> dict:
    """派生验证层gold"""
    # 实体覆盖检查
    entity_ids = {e['id'] for e in data['grounding']['entities']}
    executors = set()
    targets = set()
    for ev in data['atomic_events']:
        exc = ev.get('executor')
        if isinstance(exc, list):
            executors.update(exc)
        elif exc:
            executors.add(exc)
        tgt = ev.get('target')
        if tgt:
            targets.add(tgt)

    fleet_entities = {e['id'] for e in data['grounding']['entities'] if e['type'] == 'fleet'}
    target_entities = {e['id'] for e in data['grounding']['entities'] if e['type'] == 'target'}

    # 关键路径（简易：取最长路径上的节点）
    edges = graph_gold['edges']
    adj = defaultdict(list)
    for e in edges:
        adj[e['from']].append(e['to'])

    node_ids = [n['id'] for n in graph_gold['nodes']]
    to_set = {e['to'] for e in edges}
    sources = [n for n in node_ids if n not in to_set]

    # 找最长路径
    def find_longest_path(start):
        if not adj[start]:
            return [start]
        best = []
        for nxt in adj[start]:
            path = find_longest_path(nxt)
            if len(path) > len(best):
                best = path
        return [start] + best

    critical_path = []
    for src in sources:
        path = find_longest_path(src)
        if len(path) > len(critical_path):
            critical_path = path

    return {
        'satisfiable': data.get('satisfiable', True),
        'failure_type': data.get('failure_type'),
        'critical_path': critical_path,
        'semantic_faithfulness': {
            'entity_complete': executors.issubset(entity_ids) and targets.issubset(entity_ids),
            'topology_complete': True,  # 需人工确认
            'no_forbidden_drift': True   # 需人工确认
        }
    }


# ================================================================
# 第六步：自动派生 framework_views
# ================================================================

def derive_framework_views(data: dict, graph_gold: dict) -> dict:
    """派生方法特定的训练标签"""
    segments = data['decomposition']['segments']
    topology = data['decomposition'].get('topology', [])
    events = data['atomic_events']

    eid_to_nid = {ev['event_id']: f"N{i+1}" for i, ev in enumerate(events)}

    # --- Commander Output ---
    fleets = [e['id'] for e in data['grounding']['entities'] if e['type'] == 'fleet']
    commander_segments = {}
    for seg in segments:
        commander_segments[seg['segment_id']] = {
            'type': seg['type'],
            'executor': seg['executor'],
            'instruction': seg['instruction'],
            'entry_deps': seg.get('entry_deps', []),
            'exit_declaration': seg.get('exit_condition', '')
        }

    commander_topology = {}
    for t in topology:
        key = f"{t['from']} -> {t['to']}"
        commander_topology[key] = t['type']

    # --- Planner Outputs ---
    # 节点ID命名规则：solo用 T{fleet编号}_{序号}, coalition用 TC_{序号}, global用 TG_{序号}
    planner_outputs = {}
    fleet_counter = {}

    for seg in segments:
        seg_id = seg['segment_id']
        seg_events = [e for e in events if e['event_id'] in seg.get('events', [])]

        # 生成节点ID
        if seg['type'] == 'solo':
            # 提取fleet编号
            executor = seg['executor']
            if executor not in fleet_counter:
                fleet_counter[executor] = 0
            prefix = executor.replace('fleet_', '')
            node_ids = []
            for j, ev in enumerate(seg_events):
                fleet_counter[executor] += 1
                node_ids.append(f"T{prefix}_{fleet_counter[executor]}")
        elif seg['type'] == 'coalition':
            node_ids = [f"TC_{j+1}" for j in range(len(seg_events))]
        else:
            node_ids = [f"TG_{j+1}" for j in range(len(seg_events))]

        # META
        meta = {
            'segment_id': seg_id,
            'type': seg['type'],
            'executor': seg['executor'],
            'nodes': node_ids,
            'entry_node': node_ids[0] if node_ids else None,
            'entry_deps': seg.get('entry_deps', []),
            'exit_node': node_ids[-1] if node_ids else None,
            'exit_condition': seg.get('exit_condition', '')
        }

        # 生成代码
        code_lines = [f'# === Segment: {seg_id} ===']
        local_eid_to_tid = {}
        for j, ev in enumerate(seg_events):
            tid = node_ids[j]
            local_eid_to_tid[ev['event_id']] = tid
            executor_repr = f'"{ev["executor"]}"' if isinstance(ev['executor'], str) else str(ev['executor'])
            attrs = f'agent={executor_repr}, action="{ev["action"]}", target="{ev.get("target", "")}"'
            if 'condition' in ev:
                attrs += f', condition_hold="{ev["condition"]}"'
            code_lines.append(f'G.add_node("{tid}", {attrs})')

        # 段内边
        internal_rels = [r for r in data['relations']
                         if r['from'] in seg.get('events', []) and r['to'] in seg.get('events', [])]
        for rel in internal_rels:
            f_tid = local_eid_to_tid.get(rel['from'])
            t_tid = local_eid_to_tid.get(rel['to'])
            if f_tid and t_tid:
                edge_attrs = f'rel="{rel["type"]}"'
                if 'condition' in rel:
                    edge_attrs += f', condition="{rel["condition"]}"'
                code_lines.append(f'G.add_edge("{f_tid}", "{t_tid}", {edge_attrs})')

        # Z3约束
        code_lines.append(f'for t in {node_ids}:')
        code_lines.append(f'    solver.add(start[t] >= 0)')
        code_lines.append(f'    solver.add(dur[t] > 0)')
        code_lines.append(f'    solver.add(end[t] == start[t] + dur[t])')
        for rel in internal_rels:
            f_tid = local_eid_to_tid.get(rel['from'])
            t_tid = local_eid_to_tid.get(rel['to'])
            if f_tid and t_tid:
                code_lines.append(f'solver.add(start["{t_tid}"] >= end["{f_tid}"])')

        planner_outputs[seg_id] = {
            'meta': meta,
            'code': '\n'.join(code_lines)
        }

    # --- Integration Output ---
    integration_links = []
    for t in topology:
        from_seg = next((s for s in segments if s['segment_id'] == t['from']), None)
        to_seg = next((s for s in segments if s['segment_id'] == t['to']), None)
        if from_seg and to_seg:
            from_planner = planner_outputs.get(t['from'], {}).get('meta', {})
            to_planner = planner_outputs.get(t['to'], {}).get('meta', {})
            integration_links.append({
                'from_segment': t['from'],
                'from_exit_node': from_planner.get('exit_node'),
                'to_segment': t['to'],
                'to_entry_node': to_planner.get('entry_node'),
                'type': t['type']
            })

    # 生成整合代码
    integration_code_lines = ['# === 段间连接边（整合模块自动生成）===']
    for link in integration_links:
        fn = link['from_exit_node']
        tn = link['to_entry_node']
        integration_code_lines.append(
            f'G.add_edge("{fn}", "{tn}", rel="{link["type"]}")')
        integration_code_lines.append(
            f'solver.add(start["{tn}"] >= end["{fn}"])')

    return {
        'commander_output': {
            'fleets': fleets,
            'segments': commander_segments,
            'topology': commander_topology
        },
        'planner_outputs': planner_outputs,
        'integration_output': {
            'connection_edges': integration_links,
            'connection_code': '\n'.join(integration_code_lines)
        }
    }


# ================================================================
# 第七步：组装完整sample
# ================================================================

def assemble_full_sample(data: dict) -> dict:
    """从人工标注组装完整sample"""

    # 派生各层
    graph_gold = derive_graph_gold(data)
    constraints_gold = derive_constraints_gold(data, graph_gold)
    meta_stats = derive_meta_stats(data, graph_gold)
    verification_gold = derive_verification_gold(data, graph_gold)
    framework_views = derive_framework_views(data, graph_gold)

    # 组装
    full = {
        'sample_id': data['sample_id'],

        # --- PART A: Benchmark Core ---
        'meta': {
            'dataset': 'MilTaskGraph',
            'version': 'v1.0',
            'split': 'seed_manual',
            'domain': data['meta'].get('domain', 'multi_uav'),
            'language': data['meta'].get('language', 'zh'),
            'source': {
                'type': data['meta'].get('source_type', 'manual_designed'),
                'author': data['meta'].get('author', '')
            },
            'difficulty': {
                'level': data['meta'].get('difficulty', 'easy'),
                **meta_stats
            },
            'phenomena': data['meta'].get('phenomena', []),
            'tags': {
                'scenario_type': data['meta'].get('scenario_type', 'mixed'),
                'benchmark_role': 'both'
            }
        },
        'input': data['input'],
        'grounding': data['grounding'],
        'atomic_events': data['atomic_events'],
        'relations': data['relations'],
        'decomposition_gold': data['decomposition'],
        'graph_gold': graph_gold,
        'constraints_gold': constraints_gold,
        'verification_gold': verification_gold,

        # --- PART B: Framework Views ---
        'framework_views': framework_views
    }

    return full


# ================================================================
# 第八步：拆分输出
# ================================================================

def split_benchmark_core(full: dict) -> dict:
    """提取仅 benchmark core 部分（用于公开发布）"""
    core = copy.deepcopy(full)
    core.pop('framework_views', None)
    return core


def split_framework_views(full: dict) -> dict:
    """提取仅 framework views 部分（用于训练）"""
    return {
        'sample_id': full['sample_id'],
        'framework_views': full.get('framework_views', {})
    }


# ================================================================
# 主流程
# ================================================================

def main():
    parser = argparse.ArgumentParser(description='MilTaskGraph 标注转换工具')
    parser.add_argument('input', help='人工标注的最小输入YAML文件路径')
    parser.add_argument('--output-dir', default='.', help='输出目录')
    args = parser.parse_args()

    # 加载
    print(f"[1/6] 加载人工标注: {args.input}")
    data = load_input(args.input)
    sid = data.get('sample_id', 'UNKNOWN')

    # 校验
    print(f"[2/6] 校验标注完整性...")
    errors, warnings = validate_input(data)
    for w in warnings:
        print(f"  ⚠ {w}")
    if errors:
        print(f"\n❌ 发现 {len(errors)} 个错误，无法继续:")
        for e in errors:
            print(f"  ✗ {e}")
        sys.exit(1)
    else:
        print(f"  ✓ 校验通过 ({len(warnings)} 个警告)")

    # 组装
    print(f"[3/6] 派生 graph_gold + constraints_gold + meta统计 + verification_gold...")
    full = assemble_full_sample(data)

    print(f"[4/6] 派生 framework_views (commander + planner + integration)...")
    # 已在 assemble_full_sample 中完成

    # 输出
    os.makedirs(args.output_dir, exist_ok=True)

    full_path = os.path.join(args.output_dir, f"{sid}_full.yaml")
    benchmark_path = os.path.join(args.output_dir, f"{sid}_benchmark.yaml")
    framework_path = os.path.join(args.output_dir, f"{sid}_framework.yaml")
    log_path = os.path.join(args.output_dir, f"{sid}_validate.log")

    print(f"[5/6] 写入输出文件...")

    with open(full_path, 'w', encoding='utf-8') as f:
        yaml.dump(full, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    print(f"  → {full_path}")

    benchmark_core = split_benchmark_core(full)
    with open(benchmark_path, 'w', encoding='utf-8') as f:
        yaml.dump(benchmark_core, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    print(f"  → {benchmark_path}")

    framework = split_framework_views(full)
    with open(framework_path, 'w', encoding='utf-8') as f:
        yaml.dump(framework, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    print(f"  → {framework_path}")

    # 校验日志
    print(f"[6/6] 生成校验报告...")
    with open(log_path, 'w', encoding='utf-8') as f:
        f.write(f"MilTaskGraph Validation Report\n")
        f.write(f"Sample: {sid}\n")
        f.write(f"Date: {datetime.now().isoformat()}\n")
        f.write(f"{'='*60}\n\n")

        f.write(f"[Input Stats]\n")
        f.write(f"  Events: {len(data.get('atomic_events', []))}\n")
        f.write(f"  Relations: {len(data.get('relations', []))}\n")
        f.write(f"  Segments: {len(data.get('decomposition', {}).get('segments', []))}\n")
        f.write(f"  Entities: {len(data.get('grounding', {}).get('entities', []))}\n\n")

        f.write(f"[Derived Stats]\n")
        stats = full['meta']['difficulty']
        for k, v in stats.items():
            if k != 'level':
                f.write(f"  {k}: {v}\n")
        f.write(f"\n")

        f.write(f"[Graph Gold]\n")
        gp = full['graph_gold']['properties']
        f.write(f"  Nodes: {gp['num_nodes']}\n")
        f.write(f"  Edges: {gp['num_edges']}\n")
        f.write(f"  Is DAG: {gp['is_dag']}\n")
        f.write(f"  Sources: {gp['num_sources']}\n")
        f.write(f"  Sinks: {gp['num_sinks']}\n\n")

        f.write(f"[Constraints]\n")
        f.write(f"  Total: {len(full['constraints_gold'])}\n")
        type_counts = defaultdict(int)
        for c in full['constraints_gold']:
            type_counts[c['type']] += 1
        for t, cnt in type_counts.items():
            f.write(f"  {t}: {cnt}\n")
        f.write(f"\n")

        f.write(f"[Verification]\n")
        f.write(f"  Satisfiable: {full['verification_gold']['satisfiable']}\n")
        f.write(f"  Critical Path: {full['verification_gold']['critical_path']}\n\n")

        f.write(f"[Warnings]\n")
        for w in warnings:
            f.write(f"  {w}\n")
        if not warnings:
            f.write(f"  None\n")

        f.write(f"\n[Errors]\n")
        for e in errors:
            f.write(f"  {e}\n")
        if not errors:
            f.write(f"  None\n")

    print(f"  → {log_path}")
    print(f"\n✅ 完成! 从 {len(data.get('atomic_events',[]))} 个事件派生出完整sample")
    print(f"   人工输入: ~{_count_lines(args.input)} 行")
    print(f"   完整输出: ~{_count_lines(full_path)} 行")


def _count_lines(path):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return sum(1 for _ in f)
    except:
        return '?'


if __name__ == '__main__':
    main()
