#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
企业级自动化碳排放核算与减排追踪系统
主入口文件
"""
import os
import sys
import json
import argparse
from datetime import datetime, date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from utils import get_logger, setup_logger
from core import CarbonTrackingSystem, SchedulerManager

logger = get_logger('main')


def init_system():
    print("=" * 60)
    print("企业级自动化碳排放核算与减排追踪系统")
    print("=" * 60)

    system = CarbonTrackingSystem(use_mock_data=True)
    system.initialize()

    print("\n✓ 系统初始化完成")
    return system


def run_demo():
    system = init_system()

    print("\n" + "=" * 60)
    print("【演示1】从CSV/Excel文件批量导入历史数据（近180天，6个月）")
    print("=" * 60)

    end_date = date.today() - timedelta(days=1)
    start_date = end_date - timedelta(days=179)

    print(f"\n导入时间范围: {start_date} 至 {end_date}")
    print(f"共 {(end_date - start_date).days + 1} 天数据\n")

    file_sources = [
        ('prod_energy_001', '生产部用电量 (CSV)'),
        ('prod_steam_001', '生产部蒸汽消耗 (Excel)'),
        ('logistics_road_001', '物流部运输里程 (CSV)'),
        ('logistics_fuel_001', '物流部燃料消耗 (Excel)'),
        ('energy_plant_001', '能源部发电数据 (CSV)'),
        ('office_energy_001', '行政部办公用电 (CSV)'),
        ('env_waste_001', '环保部废弃物处理 (Excel)'),
    ]

    total_imported = 0
    for source_id, source_name in file_sources:
        try:
            result = system.data_collector.batch_import_from_file(source_id, start_date, end_date)
            imported = result.get('imported', 0)
            total_imported += imported
            print(f"  ✓ {source_name}: {imported} 条记录")
        except Exception as e:
            print(f"  ✗ {source_name}: 导入失败 - {e}")

    print(f"\n✓ 从文件批量导入完成: {total_imported} 条原始数据")

    print("\n" + "=" * 60)
    print("【演示1补充】回填剩余数据源（API模拟数据）")
    print("=" * 60)

    results = system.backfill_historical_data(start_date, end_date)
    print(f"✓ 回填完成: {results['backfill_results'].get('total_records', 0)} 条原始数据")

    print("\n" + "=" * 60)
    print("【批量核算】计算所有碳排放数据")
    print("=" * 60)
    calc_results = system.calculator.process_pending_data()
    print(f"✓ 核算完成: {calc_results.get('processed', 0)} 条碳排放记录")

    print("\n" + "=" * 60)
    print("【演示2】获取系统状态")
    print("=" * 60)

    status = system.get_system_status()
    print(f"\n数据库记录:")
    print(f"  - 原始数据: {status['database']['raw_data_records']} 条")
    print(f"  - 碳排放记录: {status['database']['emission_records']} 条")
    print(f"\n年度预算:")
    print(f"  - 总预算: {status['budget']['total_budget']:.2f} tCO₂")
    print(f"  - 已使用: {status['budget']['used_budget']:.2f} tCO₂ ({status['budget'].get('usage_rate', 0)*100:.1f}%)")
    print(f"  - 状态: {status['budget']['status']}")
    print(f"\n任务统计:")
    print(f"  - 总任务数: {status['task_summary']['total_tasks']}")
    print(f"  - 预计减排: {status['task_summary']['total_expected_reduction']:.2f} tCO₂")
    print(f"  - 实际减排: {status['task_summary']['total_actual_reduction']:.2f} tCO₂")

    print("\n" + "=" * 60)
    print("【演示3】创建并运行模拟场景 - 生产排程优化")
    print("=" * 60)

    scenario = system.simulation_engine.generate_production_schedule_scenario(
        department='生产部',
        optimization_level='high',
        period='year'
    )
    print(f"\n创建场景: {scenario['name']}")
    print(f"场景ID: {scenario['id']}")

    result = system.run_simulation(scenario['id'])
    print(f"\n模拟结果:")
    print(f"  - 基准排放: {result['baseline_emission']:.2f} tCO₂")
    print(f"  - 预测排放: {result['predicted_emission']:.2f} tCO₂")
    print(f"  - 预计减排: {result['expected_reduction']:.2f} tCO₂")
    print(f"  - 减排率: {result['reduction_rate']*100:.1f}%")

    print("\n" + "=" * 60)
    print("【演示4】创建并运行模拟场景 - 更换供应商")
    print("=" * 60)

    scenario2 = system.simulation_engine.generate_supplier_change_scenario(
        department='物流部',
        new_supplier_emission_factor=0.10,
        current_supplier_emission_factor=0.156
    )
    print(f"\n创建场景: {scenario2['name']}")
    result2 = system.run_simulation(scenario2['id'])
    print(f"\n模拟结果:")
    print(f"  - 基准排放: {result2['baseline_emission']:.2f} tCO₂")
    print(f"  - 预测排放: {result2['predicted_emission']:.2f} tCO₂")
    print(f"  - 预计减排: {result2['expected_reduction']:.2f} tCO₂")
    print(f"  - 减排率: {result2['reduction_rate']*100:.1f}%")

    print("\n" + "=" * 60)
    print("【演示5】对比模拟场景并获取推荐")
    print("=" * 60)

    comparison = system.simulation_engine.compare_scenarios([scenario['id'], scenario2['id']])
    print(f"\n推荐方案: {comparison['recommendation']['recommended_scenario']}")
    print(f"最大减排率: {comparison['recommendation']['max_reduction_rate']:.1f}%")
    print(f"预计节省: {comparison['recommendation']['expected_savings']:.2f} tCO₂")
    print(f"理由: {comparison['recommendation']['reasoning']}")

    print("\n" + "=" * 60)
    print("【演示6】手动创建减排任务")
    print("=" * 60)

    task = system.create_reduction_task(
        title='优化生产车间照明系统',
        description='更换高效LED照明，预计降低照明能耗30%',
        department='生产部',
        assignee='张三',
        assignee_email='zhangsan@company.com',
        priority='high',
        expected_reduction=50.0,
        deadline=date.today() + timedelta(days=30)
    )
    print(f"\n创建任务: {task['title']}")
    print(f"任务编号: {task['task_code']}")
    print(f"状态: {task['status']}")
    print(f"预计减排: {task['expected_reduction']:.2f} tCO₂")

    print("\n" + "=" * 60)
    print("【演示7】任务状态流转（待处理→进行中→已完成）")
    print("=" * 60)

    task_started = system.start_task(task['id'], comments='已组织团队开始评估方案')
    print(f"\n任务启动后状态: {task_started['status']}")
    print(f"开始时间: {task_started['started_at']}")

    task_completed = system.complete_task(task['id'], comments='已完成LED灯具更换，共更换500盏')
    print(f"\n任务完成后状态: {task_completed['status']}")
    print(f"完成时间: {task_completed['completed_at']}")
    if 'verification' in task_completed:
        v = task_completed['verification']
        print(f"\n减排验证结果:")
        print(f"  - 整改前30天排放: {v['pre_emission']:.2f} tCO₂")
        print(f"  - 整改后排放: {v['post_emission']:.2f} tCO₂")
        print(f"  - 实际减排: {v['actual_reduction']:.2f} tCO₂")
        print(f"  - 预计减排: {v['expected_reduction']} tCO₂")
        print(f"  - 是否达标: {'✓ 是' if v['reduction_achieved'] else '✗ 否'}")

    print("\n" + "=" * 60)
    print("【演示8】数据查询与批量导出")
    print("=" * 60)

    query_result = system.query_emission_data(
        department='生产部',
        start_date=start_date,
        end_date=end_date
    )
    print(f"\n生产部近30天碳排放:")
    print(f"  - 记录数: {query_result['total_records']} 条")
    print(f"  - 总排放: {query_result['total_emission']:.2f} tCO₂")

    export_result = system.batch_export_data(
        department='生产部',
        start_date=start_date,
        end_date=end_date,
        export_format='excel'
    )
    if export_result.get('success'):
        print(f"\n✓ 导出成功:")
        print(f"  - 格式: {export_result['export_format']}")
        print(f"  - 文件: {export_result['export_path']}")
        print(f"  - 记录数: {export_result['total_records']}")
        print(f"  - 排放量: {export_result['total_emission']:.2f} tCO₂")

    print("\n" + "=" * 60)
    print("【演示9】生成月度碳排放报告")
    print("=" * 60)

    today = date.today()
    report_month = today.month - 1 if today.month > 1 else 12
    report_year = today.year if today.month > 1 else today.year - 1

    report = system.generate_monthly_report(report_year, report_month)
    print(f"\n报告标题: {report['title']}")
    print(f"报告编号: {report['report_code']}")
    print(f"本月总排放: {report['total_emission']:.2f} tCO₂")
    print(f"任务完成率: {report['task_completion_rate']*100:.1f}%")
    print(f"累计节省量: {report['total_savings']:.2f} tCO₂")
    print(f"\n报告文件:")
    print(f"  - PDF: {report['pdf_path']}")
    print(f"  - Excel: {report['excel_path']}")

    print("\n" + "=" * 60)
    print("【演示10】项目审批与预算控制")
    print("=" * 60)

    project = system.submit_project(
        project_name='新建生产线项目',
        department='生产部',
        estimated_emission=150.0,
        estimated_cost=5000000.0,
        description='新建一条自动化生产线，预计年碳排放150吨'
    )
    print(f"\n提交项目: {project['project_name']}")
    print(f"项目编号: {project['project_code']}")
    print(f"预计排放: {project['estimated_emission']:.2f} tCO₂")
    print(f"是否高排放: {'✓ 是' if project['is_high_emission'] else '✗ 否'}")
    print(f"审批状态: {project['status']}")

    if project['status'] == 'pending':
        approved = system.budget_controller.approve_project(project['id'], '总经理')
        print(f"\n审批结果: {approved['status']}")
        print(f"审批人: {approved['approved_by']}")

    print("\n" + "=" * 60)
    print("【演示11】操作日志查询")
    print("=" * 60)

    logs = system.audit_manager.query_logs(
        operation_type='export',
        limit=5
    )
    print(f"\n最近5条导出操作日志:")
    for log in logs['data']:
        print(f"  - {log['created_at'][:19]} | {log['operator']} | {log['operation_detail'][:50]}...")

    print("\n" + "=" * 60)
    print("演示完成！系统已成功运行。")
    print("=" * 60)

    print("\n📊 生成的文件:")
    for file in os.listdir('reports'):
        if file.endswith(('.pdf', '.xlsx', '.png')):
            print(f"  - reports/{file}")

    for file in os.listdir('data'):
        if file.startswith('carbon_export_'):
            print(f"  - data/{file}")

    return system


def run_scheduler():
    system = init_system()
    scheduler = SchedulerManager()
    scheduler.setup_jobs(system)
    scheduler.start()

    print("\n" + "=" * 60)
    print("定时任务调度器已启动")
    print("=" * 60)

    job_status = scheduler.get_job_status()
    print(f"\n已注册任务 ({job_status['total_jobs']}个):")
    for job in job_status['jobs']:
        print(f"  - {job['name']}")
        print(f"    下次运行: {job['next_run_time']}")

    print("\n调度器正在后台运行...")
    print("按 Ctrl+C 停止调度器")

    try:
        while True:
            import time
            time.sleep(60)
    except KeyboardInterrupt:
        print("\n正在停止调度器...")
        scheduler.stop()
        print("调度器已停止")


def show_system_status():
    system = init_system()
    status = system.get_system_status()

    print("\n" + "=" * 60)
    print("系统状态报告")
    print("=" * 60)

    print(f"\n系统信息:")
    print(f"  - 初始化状态: {'✓ 已初始化' if status['system_initialized'] else '✗ 未初始化'}")
    print(f"  - 当前日期: {status['current_date']}")
    print(f"  - 当前年度: {status['current_year']}")

    print(f"\n数据库:")
    print(f"  - 原始数据记录: {status['database']['raw_data_records']:,}")
    print(f"  - 碳排放记录: {status['database']['emission_records']:,}")

    b = status['budget']
    print(f"\n碳预算 (年度):")
    print(f"  - 总预算: {b['total_budget']:,.2f} tCO₂")
    print(f"  - 已使用: {b['used_budget']:,.2f} tCO₂ ({b.get('usage_rate', 0)*100:.1f}%)")
    print(f"  - 剩余: {b['remaining_budget']:,.2f} tCO₂")
    print(f"  - 预警状态: {'✓ 已触发' if b['warning_triggered'] else '✗ 正常'}")
    print(f"  - 审批冻结: {'✓ 已冻结' if b['approval_frozen'] else '✗ 正常'}")
    print(f"  - 状态: {b['status']}")

    t = status['target_summary']
    print(f"\n年度减排目标:")
    print(f"  - 基准排放: {t['total_baseline']:,.2f} tCO₂")
    print(f"  - 目标排放: {t['total_target']:,.2f} tCO₂")
    print(f"  - 实际排放: {t['total_actual']:,.2f} tCO₂")
    print(f"  - 目标减排: {t['total_reduction_target']:,.2f} tCO₂")
    print(f"  - 已实现减排: {t['total_achieved']:,.2f} tCO₂")
    print(f"  - 目标完成率: {t['overall_achieved_rate']*100:.1f}%")

    ts = status['task_summary']
    print(f"\n减排任务统计:")
    print(f"  - 总任务数: {ts['total_tasks']}")
    print(f"  - 按部门: {ts.get('by_department', {})}")
    print(f"  - 按状态: {ts.get('by_status', {})}")
    print(f"  - 按优先级: {ts.get('by_priority', {})}")
    print(f"  - 预计总减排: {ts['total_expected_reduction']:,.2f} tCO₂")
    print(f"  - 实际总减排: {ts['total_actual_reduction']:,.2f} tCO₂")

    print(f"\n活跃预警: {status['active_warnings_count']} 条")
    for warning in status['active_warnings']:
        print(f"  - [{warning['severity'].upper()}] {warning['department']}: {warning['title']}")
        print(f"    偏差: {warning['deviation']*100:.1f}%, 持续{warning['consecutive_weeks']}周")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description='企业级自动化碳排放核算与减排追踪系统',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例用法:
  python main.py demo              # 运行完整演示
  python main.py scheduler         # 启动定时任务调度器
  python main.py status            # 查看系统状态
  python main.py collect           # 执行每日数据采集
  python main.py report 2026 5     # 生成2026年5月报告
  python main.py init              # 仅初始化系统
        """
    )

    parser.add_argument('command', nargs='?', default='demo',
                       choices=['demo', 'scheduler', 'status', 'collect', 'report', 'init'],
                       help='执行的命令')

    parser.add_argument('report_args', nargs='*',
                       help='生成报告的参数: 年份 月份')

    args = parser.parse_args()

    if args.command == 'init':
        init_system()
        print("\n系统初始化完成！")

    elif args.command == 'demo':
        run_demo()

    elif args.command == 'scheduler':
        run_scheduler()

    elif args.command == 'status':
        show_system_status()

    elif args.command == 'collect':
        system = init_system()
        print("\n执行每日数据采集...")
        results = system.run_daily_collection()
        print(f"\n采集结果:")
        print(f"  - 成功数据源: {results['fetch_results'].get('success', 0)}")
        print(f"  - 失败数据源: {results['fetch_results'].get('failed', 0)}")
        print(f"  - 获取记录数: {results['fetch_results'].get('total_records', 0)}")
        print(f"  - 核算记录数: {results['calculation_results'].get('processed', 0)}")

    elif args.command == 'report':
        if len(args.report_args) != 2:
            print("错误: 生成报告需要指定年份和月份，如: python main.py report 2026 5")
            sys.exit(1)

        try:
            year = int(args.report_args[0])
            month = int(args.report_args[1])
        except ValueError:
            print("错误: 年份和月份必须是数字")
            sys.exit(1)

        system = init_system()
        print(f"\n生成 {year}年{month}月 碳排放报告...")
        report = system.generate_monthly_report(year, month)
        print(f"\n✓ 报告生成完成:")
        print(f"  - 标题: {report['title']}")
        print(f"  - 总排放: {report['total_emission']:.2f} tCO₂")
        print(f"  - PDF: {report['pdf_path']}")
        print(f"  - Excel: {report['excel_path']}")


if __name__ == '__main__':
    main()
