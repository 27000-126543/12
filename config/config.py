import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass
class EmissionFactor:
    name: str
    factor: float
    unit: str
    description: str


@dataclass
class DataSourceConfig:
    source_id: str
    name: str
    department: str
    data_type: str
    api_url: Optional[str] = None
    db_connection: Optional[str] = None
    file_path: Optional[str] = None
    enabled: bool = True
    fetch_interval: str = 'daily'


@dataclass
class Settings:
    DATABASE_URL: str = f"sqlite:///{os.path.join(BASE_DIR, 'data', 'carbon_tracking.db')}"
    LOG_DIR: str = os.path.join(BASE_DIR, 'logs')
    REPORTS_DIR: str = os.path.join(BASE_DIR, 'reports')
    DATA_DIR: str = os.path.join(BASE_DIR, 'data')
    FONTS_DIR: str = os.path.join(BASE_DIR, 'fonts')

    EMISSION_FACTORS: Dict[str, EmissionFactor] = field(default_factory=lambda: {
        'electricity': EmissionFactor(
            name='电力',
            factor=0.5810,
            unit='tCO₂/MWh',
            description='中国电网平均排放因子'
        ),
        'coal': EmissionFactor(
            name='煤炭',
            factor=2.64,
            unit='tCO₂/t',
            description='原煤燃烧排放因子'
        ),
        'natural_gas': EmissionFactor(
            name='天然气',
            factor=2.1622,
            unit='tCO₂/1000m³',
            description='天然气燃烧排放因子'
        ),
        'gasoline': EmissionFactor(
            name='汽油',
            factor=2.32,
            unit='tCO₂/t',
            description='汽油燃烧排放因子'
        ),
        'diesel': EmissionFactor(
            name='柴油',
            factor=2.63,
            unit='tCO₂/t',
            description='柴油燃烧排放因子'
        ),
        'transport_road': EmissionFactor(
            name='公路运输',
            factor=0.156,
            unit='tCO₂/1000t·km',
            description='公路货运排放因子'
        ),
        'transport_rail': EmissionFactor(
            name='铁路运输',
            factor=0.034,
            unit='tCO₂/1000t·km',
            description='铁路货运排放因子'
        ),
        'transport_water': EmissionFactor(
            name='水路运输',
            factor=0.025,
            unit='tCO₂/1000t·km',
            description='水路货运排放因子'
        ),
        'steam': EmissionFactor(
            name='蒸汽',
            factor=0.11,
            unit='tCO₂/t',
            description='蒸汽消耗排放因子'
        ),
        'water_treatment': EmissionFactor(
            name='水处理',
            factor=0.0005,
            unit='tCO₂/m³',
            description='污水处理排放因子'
        ),
        'waste_incineration': EmissionFactor(
            name='垃圾焚烧',
            factor=0.25,
            unit='tCO₂/t',
            description='垃圾焚烧排放因子'
        ),
        'waste': EmissionFactor(
            name='废弃物处理',
            factor=0.35,
            unit='tCO₂/t',
            description='废弃物综合处理排放因子'
        ),
        'transport': EmissionFactor(
            name='运输',
            factor=0.156,
            unit='tCO₂/1000t·km',
            description='综合运输排放因子'
        ),
    })

    DATA_SOURCES: List[DataSourceConfig] = field(default_factory=lambda: [
        DataSourceConfig(
            source_id='prod_energy_001',
            name='生产车间用电量',
            department='生产部',
            data_type='electricity',
            file_path=os.path.join(BASE_DIR, 'data', 'production_electricity.csv'),
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='prod_fuel_001',
            name='生产锅炉燃煤消耗',
            department='生产部',
            data_type='coal',
            api_url='http://prod-system/api/fuel/daily',
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='prod_steam_001',
            name='生产蒸汽消耗',
            department='生产部',
            data_type='steam',
            file_path=os.path.join(BASE_DIR, 'data', 'production_steam.xlsx'),
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='logistics_road_001',
            name='公路运输里程',
            department='物流部',
            data_type='transport_road',
            file_path=os.path.join(BASE_DIR, 'data', 'logistics_mileage.csv'),
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='logistics_fuel_001',
            name='运输车辆柴油消耗',
            department='物流部',
            data_type='diesel',
            file_path=os.path.join(BASE_DIR, 'data', 'logistics_fuel.xlsx'),
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='energy_plant_001',
            name='能源站天然气消耗',
            department='能源部',
            data_type='coal',
            file_path=os.path.join(BASE_DIR, 'data', 'energy_plant.csv'),
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='energy_grid_001',
            name='厂区总用电量',
            department='能源部',
            data_type='electricity',
            api_url='http://energy-system/api/electricity/daily',
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='office_energy_001',
            name='办公区用电量',
            department='行政部',
            data_type='electricity',
            file_path=os.path.join(BASE_DIR, 'data', 'office_electricity.csv'),
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='env_water_001',
            name='污水处理量',
            department='环保部',
            data_type='water_treatment',
            api_url='http://env-system/api/water/daily',
            fetch_interval='daily'
        ),
        DataSourceConfig(
            source_id='env_waste_001',
            name='垃圾焚烧量',
            department='环保部',
            data_type='waste',
            file_path=os.path.join(BASE_DIR, 'data', 'env_waste.xlsx'),
            fetch_interval='daily'
        ),
    ])

    DEPARTMENTS: List[str] = field(default_factory=lambda: [
        '生产部', '物流部', '能源部', '行政部', '环保部', '采购部', '研发部', '销售部'
    ])

    PRODUCTS: List[str] = field(default_factory=lambda: [
        '产品A', '产品B', '产品C', '产品D', '产品E'
    ])

    WARNING_THRESHOLD: float = 0.05
    CONSECUTIVE_WEEKS_FOR_WARNING: int = 2
    BUDGET_WARNING_THRESHOLD: float = 0.80

    CURRENT_YEAR: int = field(default_factory=lambda: datetime.now().year)

    ANNUAL_BUDGET: float = 50000.0

    ANNUAL_REDUCTION_TARGET: Dict[str, float] = field(default_factory=lambda: {
        '生产部': 0.10,
        '物流部': 0.08,
        '能源部': 0.12,
        '行政部': 0.05,
        '环保部': 0.06,
        '采购部': 0.03,
        '研发部': 0.04,
        '销售部': 0.03,
    })

    SCHEDULER_ENABLED: bool = True
    DAILY_FETCH_HOUR: int = 2
    WEEKLY_CHECK_DAY: str = 'mon'
    WEEKLY_CHECK_HOUR: int = 9
    MONTHLY_REPORT_DAY: int = 1
    MONTHLY_REPORT_HOUR: int = 8

    HIGH_EMISSION_PROJECT_THRESHOLD: float = 100.0


settings = Settings()
