from datetime import datetime, date, timedelta
from typing import List, Dict, Optional, Tuple
from collections import defaultdict
import pandas as pd
from sqlalchemy import func

from config import settings
from models import get_db, RawData, EmissionRecord, EmissionFactorDB, DepartmentTarget
from utils import (
    get_logger,
    batch_process,
    CalculationError,
    get_month_range,
)

logger = get_logger('carbon_calculator')


class CarbonCalculator:
    SCOPE_MAPPING = {
        'electricity': 'scope2',
        'coal': 'scope1',
        'natural_gas': 'scope1',
        'gasoline': 'scope1',
        'diesel': 'scope1',
        'transport_road': 'scope3',
        'transport_rail': 'scope3',
        'transport_water': 'scope3',
        'steam': 'scope1',
        'water_treatment': 'scope3',
        'waste_incineration': 'scope1',
    }

    def __init__(self):
        self.batch_size = 500

    def get_emission_factor(self, data_type: str) -> Tuple[float, str]:
        if data_type in settings.EMISSION_FACTORS:
            factor = settings.EMISSION_FACTORS[data_type]
            return factor.factor, factor.unit

        with get_db() as db:
            factor_db = db.query(EmissionFactorDB).filter(
                EmissionFactorDB.factor_type == data_type,
                EmissionFactorDB.is_active == True
            ).first()

            if factor_db:
                return factor_db.factor, factor_db.unit

        raise CalculationError(f"No emission factor found for type: {data_type}")

    def calculate_single_emission(self, raw_data: RawData) -> EmissionRecord:
        try:
            factor, factor_unit = self.get_emission_factor(raw_data.data_type)
            emission_value = raw_data.value * factor

            record = EmissionRecord(
                raw_data_id=raw_data.id,
                department=raw_data.department,
                product=raw_data.product,
                emission_type=raw_data.data_type,
                activity_data=raw_data.value,
                activity_unit=raw_data.unit,
                emission_factor=factor,
                emission_value=round(emission_value, 6),
                emission_unit='tCO₂',
                record_date=raw_data.data_date,
                record_month=raw_data.data_date.month,
                record_year=raw_data.data_date.year,
                scope=self.SCOPE_MAPPING.get(raw_data.data_type, 'scope1'),
                calculation_method=f'活动数据×排放因子 ({raw_data.value} × {factor})',
            )

            return record

        except Exception as e:
            logger.error(f"Error calculating emission for raw data {raw_data.id}: {e}")
            raise CalculationError(f"Calculation failed: {e}", record_id=raw_data.id)

    def process_pending_data(self) -> Dict[str, int]:
        from modules.data_collector import DataCollector

        collector = DataCollector()
        pending_data = collector.get_pending_raw_data()

        if not pending_data:
            logger.info("No pending data to process")
            return {'processed': 0}

        logger.info(f"Processing {len(pending_data)} pending records")

        emission_records = []
        processed_ids = []

        for raw_data in pending_data:
            try:
                record = self.calculate_single_emission(raw_data)
                emission_records.append(record)
                processed_ids.append(raw_data.id)
            except Exception as e:
                logger.warning(f"Skipping raw data {raw_data.id}: {e}")
                continue

        def save_batch(batch):
            with get_db() as db:
                db.bulk_save_objects(batch)
                db.commit()
            return batch

        if emission_records:
            batch_process(emission_records, save_batch, self.batch_size)
            collector.mark_as_processed(processed_ids)

            logger.info(f"Processed {len(emission_records)} records into emission records")
            self._update_department_targets()

            return {'processed': len(emission_records)}

        return {'processed': 0}

    def _update_department_targets(self) -> None:
        current_year = settings.CURRENT_YEAR

        with get_db() as db:
            results = db.query(
                EmissionRecord.department,
                func.sum(EmissionRecord.emission_value)
            ).filter(
                EmissionRecord.record_year == current_year
            ).group_by(EmissionRecord.department).all()

            for dept, total_emission in results:
                target = db.query(DepartmentTarget).filter(
                    DepartmentTarget.department == dept,
                    DepartmentTarget.target_year == current_year
                ).first()

                if target and total_emission:
                    target.actual_emission = float(total_emission)
                    if target.target_emission > 0:
                        target.achieved_rate = max(0, min(1, (target.baseline_emission - total_emission) / (target.baseline_emission - target.target_emission)))
                    db.commit()

        logger.info("Updated department targets")

    def aggregate_by_department(self, start_date: date, end_date: date) -> pd.DataFrame:
        with get_db() as db:
            results = db.query(
                EmissionRecord.department,
                EmissionRecord.emission_type,
                func.sum(EmissionRecord.emission_value).label('total_emission')
            ).filter(
                EmissionRecord.record_date >= start_date,
                EmissionRecord.record_date <= end_date
            ).group_by(
                EmissionRecord.department,
                EmissionRecord.emission_type
            ).all()

        data = []
        for dept, emission_type, total in results:
            data.append({
                'department': dept,
                'emission_type': emission_type,
                'emission_type_name': settings.EMISSION_FACTORS.get(emission_type, type('obj', (object,), {'name': emission_type})).name,
                'total_emission': float(total),
                'unit': 'tCO₂',
            })

        return pd.DataFrame(data)

    def aggregate_by_product(self, start_date: date, end_date: date) -> pd.DataFrame:
        with get_db() as db:
            results = db.query(
                EmissionRecord.product,
                EmissionRecord.department,
                func.sum(EmissionRecord.emission_value).label('total_emission')
            ).filter(
                EmissionRecord.record_date >= start_date,
                EmissionRecord.record_date <= end_date,
                EmissionRecord.product != None
            ).group_by(
                EmissionRecord.product,
                EmissionRecord.department
            ).all()

        data = []
        for product, dept, total in results:
            data.append({
                'product': product,
                'department': dept,
                'total_emission': float(total),
                'unit': 'tCO₂',
            })

        return pd.DataFrame(data)

    def aggregate_by_month(self, year: int) -> pd.DataFrame:
        with get_db() as db:
            results = db.query(
                EmissionRecord.record_month,
                EmissionRecord.department,
                func.sum(EmissionRecord.emission_value).label('total_emission')
            ).filter(
                EmissionRecord.record_year == year
            ).group_by(
                EmissionRecord.record_month,
                EmissionRecord.department
            ).all()

        data = []
        for month, dept, total in results:
            data.append({
                'year': year,
                'month': month,
                'department': dept,
                'total_emission': float(total),
                'unit': 'tCO₂',
            })

        return pd.DataFrame(data)

    def get_carbon_footprint_report(self, start_date: date, end_date: date) -> Dict:
        dept_df = self.aggregate_by_department(start_date, end_date)
        product_df = self.aggregate_by_product(start_date, end_date)

        total_emission = dept_df['total_emission'].sum() if not dept_df.empty else 0

        dept_summary = defaultdict(float)
        for _, row in dept_df.iterrows():
            dept_summary[row['department']] += row['total_emission']

        dept_breakdown = []
        for dept, total in sorted(dept_summary.items(), key=lambda x: x[1], reverse=True):
            dept_breakdown.append({
                'department': dept,
                'total_emission': round(total, 2),
                'percentage': round((total / total_emission * 100) if total_emission > 0 else 0, 2),
                'emission_types': dept_df[dept_df['department'] == dept].to_dict('records')
            })

        return {
            'period': {
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
            },
            'total_emission': round(total_emission, 2),
            'unit': 'tCO₂',
            'department_breakdown': dept_breakdown,
            'product_breakdown': product_df.to_dict('records') if not product_df.empty else [],
            'generated_at': datetime.now().isoformat(),
        }

    def recalculate_after_task(self, task_id: int) -> Dict:
        from models import ReductionTask

        with get_db() as db:
            task = db.query(ReductionTask).filter(ReductionTask.id == task_id).first()
            if not task:
                raise CalculationError(f"Task not found: {task_id}")

            start_date = task.created_at.date()
            end_date = date.today()

            pre_emission = self._get_department_emission(task.department, start_date - timedelta(days=30), start_date)
            post_emission = self._get_department_emission(task.department, task.completed_at.date(), end_date)

            actual_reduction = pre_emission - post_emission
            task.actual_reduction = actual_reduction
            task.verification_result = f"减排效果验证：预计减排{task.expected_reduction:.2f} tCO₂，实际减排{actual_reduction:.2f} tCO₂"
            task.verified_at = datetime.now()
            db.commit()

            return {
                'task_id': task_id,
                'task_code': task.task_code,
                'department': task.department,
                'pre_emission': round(pre_emission, 2),
                'post_emission': round(post_emission, 2),
                'expected_reduction': round(task.expected_reduction, 2) if task.expected_reduction else None,
                'actual_reduction': round(actual_reduction, 2),
                'reduction_achieved': actual_reduction >= (task.expected_reduction or 0),
                'verified_at': task.verified_at.isoformat(),
            }

    def _get_department_emission(self, department: str, start_date: date, end_date: date) -> float:
        with get_db() as db:
            result = db.query(
                func.sum(EmissionRecord.emission_value)
            ).filter(
                EmissionRecord.department == department,
                EmissionRecord.record_date >= start_date,
                EmissionRecord.record_date <= end_date
            ).scalar()

            return float(result or 0.0)

    def get_total_emission_for_year(self, year: int) -> float:
        with get_db() as db:
            result = db.query(
                func.sum(EmissionRecord.emission_value)
            ).filter(
                EmissionRecord.record_year == year
            ).scalar()

            return float(result or 0.0)
