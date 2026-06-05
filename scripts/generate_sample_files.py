#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成示例数据文件（CSV/Excel）用于演示数据采集
"""
import os
import sys
import pandas as pd
import numpy as np
from datetime import datetime, date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings

DATA_SOURCES = {
    'production_electricity': {
        'name': '生产部用电量数据',
        'department': '生产部',
        'data_type': 'electricity',
        'unit': 'MWh',
        'base_value': 150,
        'columns': ['data_date', 'value', 'unit', 'product', 'batch_no', 'shift', 'equipment_id']
    },
    'production_steam': {
        'name': '生产部蒸汽消耗数据',
        'department': '生产部',
        'data_type': 'steam',
        'unit': 't',
        'base_value': 80,
        'columns': ['data_date', 'value', 'unit', 'product', 'batch_no', 'shift', 'equipment_id']
    },
    'logistics_fuel': {
        'name': '物流部燃料消耗数据',
        'department': '物流部',
        'data_type': 'diesel',
        'unit': 'L',
        'base_value': 500,
        'columns': ['data_date', 'value', 'unit', 'vehicle_no', 'driver', 'route', 'mileage_km']
    },
    'logistics_mileage': {
        'name': '物流部运输里程数据',
        'department': '物流部',
        'data_type': 'transport',
        'unit': 'km',
        'base_value': 3000,
        'columns': ['data_date', 'value', 'unit', 'vehicle_no', 'driver', 'route', 'cargo_type']
    },
    'energy_plant': {
        'name': '能源部发电站数据',
        'department': '能源部',
        'data_type': 'coal',
        'unit': 't',
        'base_value': 200,
        'columns': ['data_date', 'value', 'unit', 'unit_no', 'operator', 'efficiency_rate', 'output_MWh']
    },
    'office_electricity': {
        'name': '行政部办公用电数据',
        'department': '行政部',
        'data_type': 'electricity',
        'unit': 'MWh',
        'base_value': 20,
        'columns': ['data_date', 'value', 'unit', 'floor', 'area', 'occupancy_count']
    },
    'env_waste': {
        'name': '环保部废弃物处理数据',
        'department': '环保部',
        'data_type': 'waste',
        'unit': 't',
        'base_value': 5,
        'columns': ['data_date', 'value', 'unit', 'waste_type', 'disposal_method', 'recycling_rate']
    },
}


def generate_data_for_source(source_id: str, source_config: dict, start_date: date, end_date: date) -> pd.DataFrame:
    data = []
    current_date = start_date
    products = ['产品A', '产品B', '产品C', '产品D']
    shifts = ['早班', '中班', '晚班']
    vehicles = ['京A-00001', '京A-00002', '京A-00003', '京A-00004']
    drivers = ['张三', '李四', '王五', '赵六']
    routes = ['北京-上海', '北京-广州', '北京-深圳', '北京-成都']

    while current_date <= end_date:
        day_variation = 0.9 + np.random.random() * 0.2
        weekend_factor = 0.7 if current_date.weekday() >= 5 else 1.0
        value = round(source_config['base_value'] * day_variation * weekend_factor, 2)

        row = {'data_date': current_date.strftime('%Y-%m-%d'), 'value': value, 'unit': source_config['unit']}

        if source_id in ['production_electricity', 'production_steam']:
            row.update({
                'product': np.random.choice(products),
                'batch_no': f"BATCH_{current_date.strftime('%Y%m%d')}_{np.random.randint(1000, 9999)}",
                'shift': np.random.choice(shifts),
                'equipment_id': f"EQ-{np.random.randint(100, 999)}"
            })
        elif source_id in ['logistics_fuel', 'logistics_mileage']:
            row.update({
                'vehicle_no': np.random.choice(vehicles),
                'driver': np.random.choice(drivers),
                'route': np.random.choice(routes),
                'mileage_km': round(value * 6, 2) if source_id == 'logistics_fuel' else value,
                'cargo_type': np.random.choice(['原材料', '成品', '备品备件']) if source_id == 'logistics_mileage' else None
            })
        elif source_id == 'energy_plant':
            row.update({
                'unit_no': f"UNIT-{np.random.randint(1, 4)}",
                'operator': f"OP{np.random.randint(1000, 9999)}",
                'efficiency_rate': round(0.85 + np.random.random() * 0.1, 4),
                'output_MWh': round(value * 8, 2)
            })
        elif source_id == 'office_electricity':
            row.update({
                'floor': np.random.randint(1, 11),
                'area': f"{np.random.randint(500, 2000)}㎡",
                'occupancy_count': np.random.randint(50, 200)
            })
        elif source_id == 'env_waste':
            row.update({
                'waste_type': np.random.choice(['工业废渣', '生活垃圾', '危险废弃物']),
                'disposal_method': np.random.choice(['填埋', '焚烧', '回收利用']),
                'recycling_rate': round(np.random.random() * 0.5, 4)
            })

        data.append(row)
        current_date += timedelta(days=1)

    df = pd.DataFrame(data, columns=source_config['columns'])
    return df


def generate_all_files(days: int = 90):
    end_date = date.today() - timedelta(days=1)
    start_date = end_date - timedelta(days=days - 1)

    os.makedirs(settings.DATA_DIR, exist_ok=True)

    print(f"生成示例数据文件，时间范围: {start_date} 至 {end_date}")
    print(f"共 {days} 天数据\n")

    for source_id, source_config in DATA_SOURCES.items():
        df = generate_data_for_source(source_id, source_config, start_date, end_date)

        csv_path = os.path.join(settings.DATA_DIR, f"{source_id}.csv")
        excel_path = os.path.join(settings.DATA_DIR, f"{source_id}.xlsx")

        df.to_csv(csv_path, index=False, encoding='utf-8-sig')
        df.to_excel(excel_path, index=False, sheet_name=source_config['name'])

        print(f"✓ {source_config['name']}:")
        print(f"  - CSV: {csv_path}")
        print(f"  - Excel: {excel_path}")
        print(f"  - 记录数: {len(df)} 条\n")

    print("所有示例数据文件生成完成！")


if __name__ == '__main__':
    days = 180
    if len(sys.argv) > 1:
        try:
            days = int(sys.argv[1])
        except ValueError:
            pass

    generate_all_files(days)
