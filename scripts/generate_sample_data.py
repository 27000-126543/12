#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
样本数据生成脚本
用于生成大量测试数据以验证系统性能
"""
import os
import sys
import random
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import get_logger
from core import CarbonTrackingSystem

logger = get_logger('sample_data_generator')


def generate_large_dataset(days: int = 90):
    """生成大量历史数据用于性能测试"""
    print("=" * 60)
    print("样本数据生成器")
    print("=" * 60)

    system = CarbonTrackingSystem(use_mock_data=True)
    system.initialize()

    end_date = date.today() - timedelta(days=1)
    start_date = end_date - timedelta(days=days - 1)

    print(f"\n生成时间范围: {start_date} 至 {end_date}")
    print(f"共计: {days} 天")
    print(f"预计记录数: {days * 15:,} 条原始数据")
    print()

    results = system.backfill_historical_data(start_date, end_date)

    print("\n" + "=" * 60)
    print("生成完成")
    print("=" * 60)

    print(f"\n统计信息:")
    print(f"  - 原始数据记录: {results['backfill_results'].get('total_records', 0):,} 条")
    print(f"  - 碳排放记录: {results['calculation_results'].get('processed', 0):,} 条")

    status = system.get_system_status()
    print(f"  - 数据库总原始数据: {status['database']['raw_data_records']:,} 条")
    print(f"  - 数据库总碳排放: {status['database']['emission_records']:,} 条")

    print(f"\n年度排放汇总:")
    year = date.today().year
    total = system.calculator.get_total_emission_for_year(year)
    print(f"  - {year}年总排放: {total:,.2f} tCO₂")

    dept_summary = system.target_tracker.get_year_to_date_summary(year)
    print(f"\n各部门年度排放:")
    for target in dept_summary['department_targets']:
        print(f"  - {target['department']}: {target['actual_emission']:,.2f} tCO₂ "
              f"(目标: {target['target_emission']:,.2f}, 完成度: {target['achieved_rate']*100:.1f}%)")

    print("\n✓ 样本数据生成完成！")


def generate_specific_scenarios():
    """生成特定场景的测试数据"""
    system = CarbonTrackingSystem(use_mock_data=True)
    system.initialize()

    print("\n生成高排放预警场景数据...")

    high_emission_days = 14
    end_date = date.today() - timedelta(days=1)

    for i in range(high_emission_days):
        target_date = end_date - timedelta(days=i)
        results = system.run_daily_collection(target_date)
        print(f"  {target_date}: {results['fetch_results'].get('total_records', 0)} 条记录")

    print("\n✓ 预警场景数据生成完成！")
    print("现在可以运行周检查来测试预警功能:")
    print("  system.run_weekly_check()")


def generate_edge_cases():
    """生成边界情况测试数据"""
    print("\n生成边界情况测试数据...")

    system = CarbonTrackingSystem(use_mock_data=True)
    system.initialize()

    system.create_reduction_task(
        title='测试任务 - 低排放项目',
        description='用于测试边界情况的任务',
        department='行政部',
        assignee='测试人员',
        assignee_email='test@company.com',
        priority='low',
        expected_reduction=0.5,
        deadline=date.today() + timedelta(days=7)
    )

    high_emission_project = system.submit_project(
        project_name='高排放测试项目',
        department='生产部',
        estimated_emission=500.0,
        estimated_cost=1000000.0,
        description='用于测试高排放项目审批冻结功能'
    )
    print(f"  提交高排放项目: {high_emission_project['project_name']}")
    print(f"  状态: {high_emission_project['status']}")

    print("\n✓ 边界情况数据生成完成！")


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='样本数据生成工具')
    parser.add_argument('--days', type=int, default=90, help='生成历史数据的天数')
    parser.add_argument('--scenarios', action='store_true', help='生成特定场景数据')
    parser.add_argument('--edge', action='store_true', help='生成边界情况数据')

    args = parser.parse_args()

    if args.scenarios:
        generate_specific_scenarios()
    elif args.edge:
        generate_edge_cases()
    else:
        generate_large_dataset(args.days)
