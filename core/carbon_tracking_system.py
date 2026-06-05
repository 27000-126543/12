from datetime import datetime, date, timedelta
from typing import Optional, Dict, List, Any
import os

from config import settings
from models import init_db, get_db, Department, Product, EmissionFactorDB
from utils import get_logger
from modules import (
    DataCollector,
    CarbonCalculator,
    TargetTracker,
    TaskManager,
    SimulationEngine,
    ReportGenerator,
    BudgetController,
    AuditManager,
)

logger = get_logger('carbon_tracking_system')


class CarbonTrackingSystem:
    def __init__(self, use_mock_data: bool = True):
        self.use_mock_data = use_mock_data
        self.data_collector = DataCollector(use_mock_data=use_mock_data)
        self.calculator = CarbonCalculator()
        self.target_tracker = TargetTracker()
        self.task_manager = TaskManager()
        self.simulation_engine = SimulationEngine()
        self.report_generator = ReportGenerator()
        self.budget_controller = BudgetController()
        self.audit_manager = AuditManager()

        self._initialized = False

    def initialize(self):
        if self._initialized:
            logger.info("System already initialized")
            return

        logger.info("Initializing Carbon Tracking System...")

        init_db()
        logger.info("Database initialized")

        self.data_collector.initialize_data_sources()
        self.target_tracker.initialize_targets()
        self.budget_controller.initialize_budget()

        self._initialize_departments()
        self._initialize_products()
        self._initialize_emission_factors()

        self._initialized = True
        logger.info("Carbon Tracking System initialized successfully")

    def _initialize_departments(self):
        with get_db() as db:
            existing = {d.name for d in db.query(Department.name).all()}

            managers = {
                '生产部': '张三',
                '物流部': '李四',
                '能源部': '王五',
                '行政部': '赵六',
                '环保部': '钱七',
                '采购部': '孙八',
                '研发部': '周九',
                '销售部': '吴十',
            }

            for dept_name in settings.DEPARTMENTS:
                if dept_name not in existing:
                    dept = Department(
                        name=dept_name,
                        manager=managers.get(dept_name, f'{dept_name}经理'),
                        manager_email=f'{dept_name.lower()}@company.com',
                        description=f'{dept_name}碳排放管理',
                        is_active=True,
                    )
                    db.add(dept)
                    logger.info(f"Created department: {dept_name}")
            db.commit()

    def _initialize_products(self):
        with get_db() as db:
            existing = {p.name for p in db.query(Product.name).all()}

            for product_name in settings.PRODUCTS:
                if product_name not in existing:
                    product = Product(
                        name=product_name,
                        code=f'PROD_{product_name}',
                        category='主产品',
                        production_department='生产部',
                        carbon_footprint_baseline=100.0,
                        is_active=True,
                    )
                    db.add(product)
                    logger.info(f"Created product: {product_name}")
            db.commit()

    def _initialize_emission_factors(self):
        with get_db() as db:
            existing = {f.factor_type for f in db.query(EmissionFactorDB.factor_type).all()}

            for factor_type, factor_config in settings.EMISSION_FACTORS.items():
                if factor_type not in existing:
                    factor_db = EmissionFactorDB(
                        factor_type=factor_type,
                        name=factor_config.name,
                        factor=factor_config.factor,
                        unit=factor_config.unit,
                        description=factor_config.description,
                        is_active=True,
                    )
                    db.add(factor_db)
                    logger.info(f"Created emission factor: {factor_type}")
            db.commit()

    def run_daily_collection(self, target_date: Optional[date] = None) -> Dict[str, Any]:
        if not self._initialized:
            self.initialize()

        logger.info(f"Running daily data collection for {target_date or 'yesterday'}...")

        fetch_results = self.data_collector.fetch_all_sources(target_date)

        calc_results = self.calculator.process_pending_data()

        budget_status = self.budget_controller.update_used_budget()

        self.audit_manager.log_operation(
            operation_type='auto_collection',
            module='data_collection',
            operation_detail=f"自动数据采集完成：获取{fetch_results.get('total_records', 0)}条记录，计算{calc_results.get('processed', 0)}条排放记录",
        )

        return {
            'fetch_results': fetch_results,
            'calculation_results': calc_results,
            'budget_status': budget_status,
            'timestamp': datetime.now().isoformat(),
        }

    def run_weekly_check(self, reference_date: Optional[date] = None) -> List[Dict]:
        if not self._initialized:
            self.initialize()

        logger.info("Running weekly performance check...")

        warnings = self.target_tracker.check_weekly_performance(reference_date)

        self.audit_manager.log_operation(
            operation_type='weekly_check',
            module='target_tracking',
            operation_detail=f"每周绩效检查完成，生成{len(warnings)}条预警",
        )

        return warnings

    def generate_monthly_report(self, year: int, month: int,
                                generated_by: str = "system") -> Dict[str, Any]:
        if not self._initialized:
            self.initialize()

        logger.info(f"Generating monthly report for {year}-{month}...")

        report = self.report_generator.generate_monthly_report(year, month, generated_by)

        self.audit_manager.log_operation(
            operation_type='report_generation',
            module='report_generator',
            operation_detail=f"生成{year}年{month}月碳排放月报，PDF: {report.get('pdf_path')}, Excel: {report.get('excel_path')}",
        )

        return report

    def check_budget(self, year: Optional[int] = None) -> Dict[str, Any]:
        if not self._initialized:
            self.initialize()

        budget_status = self.budget_controller.check_budget_status(year)

        return budget_status

    def create_reduction_task(self, title: str, description: str, department: str,
                              assignee: str, assignee_email: str,
                              priority: str = 'medium',
                              expected_reduction: Optional[float] = None,
                              deadline: Optional[date] = None,
                              operator: str = "system") -> Dict[str, Any]:
        task = self.task_manager.create_task(
            title=title,
            description=description,
            department=department,
            assignee=assignee,
            assignee_email=assignee_email,
            priority=priority,
            expected_reduction=expected_reduction,
            deadline=deadline,
        )

        self.audit_manager.log_operation(
            operation_type='task_create',
            module='task_management',
            department=department,
            operator=operator,
            operation_detail=f"创建减排任务：{title}，分配给{assignee}",
            record_ids=[task['id']],
        )

        return task

    def start_task(self, task_id: int, operator: str = "system",
                   comments: Optional[str] = None) -> Dict[str, Any]:
        task = self.task_manager.start_task(task_id, comments)

        self.audit_manager.log_operation(
            operation_type='task_start',
            module='task_management',
            department=task.get('department'),
            operator=operator,
            operation_detail=f"开始执行任务：{task.get('title')}",
            record_ids=[task_id],
        )

        return task

    def complete_task(self, task_id: int, operator: str = "system",
                      comments: Optional[str] = None) -> Dict[str, Any]:
        result = self.task_manager.complete_task(task_id, comments)

        self.audit_manager.log_operation(
            operation_type='task_complete',
            module='task_management',
            department=result.get('department'),
            operator=operator,
            operation_detail=f"完成任务：{result.get('title')}，验证结果：{result.get('verification', {}).get('verification_result', '')}",
            record_ids=[task_id],
        )

        return result

    def create_simulation(self, name: str, description: str, parameters: Dict,
                          created_by: str = "system") -> Dict[str, Any]:
        scenario = self.simulation_engine.create_scenario(name, description, parameters, created_by)

        self.audit_manager.log_operation(
            operation_type='simulation_create',
            module='simulation',
            operator=created_by,
            operation_detail=f"创建模拟场景：{name}",
        )

        return scenario

    def run_simulation(self, scenario_id: int, operator: str = "system") -> Dict[str, Any]:
        result = self.simulation_engine.run_simulation(scenario_id)

        self.audit_manager.log_operation(
            operation_type='simulation_run',
            module='simulation',
            operator=operator,
            operation_detail=f"运行模拟场景：{result.get('name')}，预计减排{result.get('expected_reduction', 0):.2f} tCO₂",
            record_ids=[scenario_id],
        )

        return result

    def query_emission_data(self, department: Optional[str] = None,
                            emission_type: Optional[str] = None,
                            product: Optional[str] = None,
                            start_date: Optional[date] = None,
                            end_date: Optional[date] = None,
                            operator: str = "system") -> Dict[str, Any]:
        return self.audit_manager.query_emission_data(
            department=department,
            emission_type=emission_type,
            product=product,
            start_date=start_date,
            end_date=end_date,
            operator=operator,
        )

    def batch_export_data(self, department: Optional[str] = None,
                          emission_type: Optional[str] = None,
                          product: Optional[str] = None,
                          start_date: Optional[date] = None,
                          end_date: Optional[date] = None,
                          export_format: str = 'excel',
                          operator: str = "system") -> Dict[str, Any]:
        return self.audit_manager.batch_export(
            department=department,
            emission_type=emission_type,
            product=product,
            start_date=start_date,
            end_date=end_date,
            export_format=export_format,
            operator=operator,
        )

    def submit_project(self, project_name: str, department: str,
                       estimated_emission: float,
                       estimated_cost: Optional[float] = None,
                       description: str = "",
                       operator: str = "system") -> Dict[str, Any]:
        project = self.budget_controller.submit_project_approval(
            project_name=project_name,
            department=department,
            estimated_emission=estimated_emission,
            estimated_cost=estimated_cost,
            description=description,
        )

        self.audit_manager.log_operation(
            operation_type='project_submit',
            module='budget_control',
            department=department,
            operator=operator,
            operation_detail=f"提交项目审批：{project_name}，预计排放{estimated_emission:.2f} tCO₂",
            record_ids=[project['id']],
        )

        return project

    def get_system_status(self) -> Dict[str, Any]:
        today = date.today()
        year = today.year

        budget_status = self.budget_controller.check_budget_status(year)
        target_summary = self.target_tracker.get_year_to_date_summary(year)
        task_summary = self.task_manager.get_tasks_summary()
        active_warnings = self.target_tracker.get_active_warnings()

        with get_db() as db:
            from models import RawData, EmissionRecord
            raw_data_count = db.query(RawData).count()
            emission_count = db.query(EmissionRecord).count()

        return {
            'system_initialized': self._initialized,
            'current_date': today.isoformat(),
            'current_year': year,
            'database': {
                'raw_data_records': raw_data_count,
                'emission_records': emission_count,
            },
            'budget': budget_status,
            'target_summary': target_summary,
            'task_summary': task_summary,
            'active_warnings_count': len(active_warnings),
            'active_warnings': active_warnings[:5],
            'timestamp': datetime.now().isoformat(),
        }

    def backfill_historical_data(self, start_date: date, end_date: date) -> Dict[str, Any]:
        logger.info(f"Backfilling historical data from {start_date} to {end_date}...")

        results = self.data_collector.backfill_historical_data(start_date, end_date)

        calc_results = self.calculator.process_pending_data()

        self.audit_manager.log_operation(
            operation_type='backfill',
            module='data_collection',
            operation_detail=f"历史数据回填：{start_date} 至 {end_date}，共{results.get('total_records', 0)}条记录",
            start_date=start_date,
            end_date=end_date,
        )

        return {
            'backfill_results': results,
            'calculation_results': calc_results,
        }
