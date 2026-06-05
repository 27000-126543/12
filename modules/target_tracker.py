from datetime import datetime, date, timedelta
from typing import List, Dict, Optional, Tuple
from collections import defaultdict
import pandas as pd
from sqlalchemy import func

from config import settings
from models import get_db, DepartmentTarget, EmissionRecord, Warning, Department
from utils import (
    get_logger,
    generate_code,
    get_week_range,
    calculate_deviation,
    get_month_range,
)

logger = get_logger('target_tracker')


class TargetTracker:
    def __init__(self):
        self.warning_threshold = settings.WARNING_THRESHOLD
        self.consecutive_weeks = settings.CONSECUTIVE_WEEKS_FOR_WARNING

    def initialize_targets(self, year: Optional[int] = None) -> None:
        if year is None:
            year = settings.CURRENT_YEAR

        baseline_year = year - 1

        with get_db() as db:
            for dept_name in settings.DEPARTMENTS:
                existing = db.query(DepartmentTarget).filter(
                    DepartmentTarget.department == dept_name,
                    DepartmentTarget.target_year == year
                ).first()

                if existing:
                    continue

                baseline_emission = self._get_yearly_emission(dept_name, baseline_year)

                if baseline_emission == 0:
                    baseline_emission = self._estimate_baseline(dept_name)

                reduction_rate = settings.ANNUAL_REDUCTION_TARGET.get(dept_name, 0.05)
                target_emission = baseline_emission * (1 - reduction_rate)

                target = DepartmentTarget(
                    department=dept_name,
                    target_year=year,
                    baseline_emission=round(baseline_emission, 2),
                    target_reduction_rate=reduction_rate,
                    target_emission=round(target_emission, 2),
                    actual_emission=0.0,
                    achieved_rate=0.0,
                )
                db.add(target)
                logger.info(f"Created target for {dept_name} {year}: baseline={baseline_emission:.2f}, target={target_emission:.2f}")

            db.commit()
        logger.info(f"Targets initialized for {year}")

    def _get_yearly_emission(self, department: str, year: int) -> float:
        with get_db() as db:
            result = db.query(
                func.sum(EmissionRecord.emission_value)
            ).filter(
                EmissionRecord.department == department,
                EmissionRecord.record_year == year
            ).scalar()
            return float(result or 0.0)

    def _estimate_baseline(self, department: str) -> float:
        estimates = {
            '生产部': 15000.0,
            '物流部': 8000.0,
            '能源部': 12000.0,
            '行政部': 2000.0,
            '环保部': 3000.0,
            '采购部': 1000.0,
            '研发部': 1500.0,
            '销售部': 1000.0,
        }
        return estimates.get(department, 5000.0)

    def get_weekly_emission(self, department: str, week_start: date, week_end: date) -> float:
        with get_db() as db:
            result = db.query(
                func.sum(EmissionRecord.emission_value)
            ).filter(
                EmissionRecord.department == department,
                EmissionRecord.record_date >= week_start,
                EmissionRecord.record_date <= week_end
            ).scalar()
            return float(result or 0.0)

    def get_target_weekly_emission(self, department: str, year: int) -> float:
        with get_db() as db:
            target = db.query(DepartmentTarget).filter(
                DepartmentTarget.department == department,
                DepartmentTarget.target_year == year
            ).first()

            if target:
                return target.target_emission / 52
            return 0.0

    def check_weekly_performance(self, reference_date: Optional[date] = None) -> List[Dict]:
        if reference_date is None:
            reference_date = date.today() - timedelta(days=1)

        current_year = settings.CURRENT_YEAR
        warnings = []

        week_start, week_end = get_week_range(reference_date)

        for dept_name in settings.DEPARTMENTS:
            weekly_data = self._get_consecutive_weeks_data(dept_name, reference_date, self.consecutive_weeks)

            if len(weekly_data) < self.consecutive_weeks:
                continue

            target_weekly = self.get_target_weekly_emission(dept_name, current_year)

            if target_weekly == 0:
                continue

            all_over_threshold = all(
                data['deviation'] > self.warning_threshold
                for data in weekly_data
            )

            if all_over_threshold:
                avg_deviation = sum(d['deviation'] for d in weekly_data) / len(weekly_data)
                avg_actual = sum(d['actual'] for d in weekly_data) / len(weekly_data)

                warning = self._create_warning(
                    dept_name,
                    target_weekly,
                    avg_actual,
                    avg_deviation,
                    self.consecutive_weeks
                )
                warnings.append(warning)
                logger.warning(f"Warning created for {dept_name}: deviation={avg_deviation:.2%}, consecutive={self.consecutive_weeks} weeks")

        return warnings

    def _get_consecutive_weeks_data(self, department: str, reference_date: date, num_weeks: int) -> List[Dict]:
        data = []
        current_date = reference_date

        for _ in range(num_weeks):
            week_start, week_end = get_week_range(current_date)
            actual = self.get_weekly_emission(department, week_start, week_end)
            target = self.get_target_weekly_emission(department, reference_date.year)

            if target > 0:
                deviation = calculate_deviation(actual, target)
                data.append({
                    'week_start': week_start,
                    'week_end': week_end,
                    'actual': actual,
                    'target': target,
                    'deviation': deviation,
                })

            current_date = week_start - timedelta(days=1)

        return data

    def _create_warning(self, department: str, threshold: float, actual_value: float,
                        deviation: float, consecutive_weeks: int) -> Dict:
        with get_db() as db:
            active_warning = db.query(Warning).filter(
                Warning.department == department,
                Warning.status == 'active',
                Warning.warning_type == 'emission_deviation'
            ).first()

            if active_warning:
                active_warning.actual_value = actual_value
                active_warning.deviation = deviation
                active_warning.consecutive_weeks = consecutive_weeks
                db.commit()

                return {
                    'id': active_warning.id,
                    'warning_code': active_warning.warning_code,
                    'department': department,
                    'type': 'emission_deviation',
                    'severity': active_warning.severity,
                    'deviation': deviation,
                    'consecutive_weeks': consecutive_weeks,
                    'is_new': False,
                }

            dept = db.query(Department).filter(Department.name == department).first()
            assignee = dept.manager if dept else f'{department}负责人'
            assignee_email = dept.manager_email if dept else f'{department}@company.com'

            severity = 'critical' if deviation > 0.15 else 'warning'

            warning = Warning(
                warning_code=generate_code('WARN'),
                warning_type='emission_deviation',
                department=department,
                title=f'{department}连续{consecutive_weeks}周排放超标',
                message=f'{department}已连续{consecutive_weeks}周碳排放超出目标值{deviation:.1%}。'
                        f'周目标排放: {threshold:.2f} tCO₂, 实际平均排放: {actual_value:.2f} tCO₂。'
                        f'请立即采取减排措施。',
                severity=severity,
                threshold=threshold,
                actual_value=actual_value,
                deviation=deviation,
                consecutive_weeks=consecutive_weeks,
                status='active',
            )
            db.add(warning)
            db.commit()
            db.refresh(warning)

            from modules.task_manager import TaskManager
            task_manager = TaskManager()
            task_manager.create_task_from_warning(warning.id, assignee, assignee_email)

            return {
                'id': warning.id,
                'warning_code': warning.warning_code,
                'department': department,
                'type': 'emission_deviation',
                'severity': severity,
                'deviation': deviation,
                'consecutive_weeks': consecutive_weeks,
                'is_new': True,
            }

    def acknowledge_warning(self, warning_id: int, acknowledged_by: str) -> Optional[Dict]:
        with get_db() as db:
            warning = db.query(Warning).filter(Warning.id == warning_id).first()
            if warning:
                warning.acknowledged = True
                warning.acknowledged_by = acknowledged_by
                warning.acknowledged_at = datetime.now()
                db.commit()

                return {
                    'id': warning.id,
                    'warning_code': warning.warning_code,
                    'acknowledged': True,
                    'acknowledged_by': acknowledged_by,
                    'acknowledged_at': warning.acknowledged_at.isoformat(),
                }
        return None

    def resolve_warning(self, warning_id: int) -> Optional[Dict]:
        with get_db() as db:
            warning = db.query(Warning).filter(Warning.id == warning_id).first()
            if warning:
                warning.status = 'resolved'
                warning.resolved_at = datetime.now()
                db.commit()

                return {
                    'id': warning.id,
                    'warning_code': warning.warning_code,
                    'status': 'resolved',
                    'resolved_at': warning.resolved_at.isoformat(),
                }
        return None

    def get_all_targets(self, year: Optional[int] = None) -> List[Dict]:
        if year is None:
            year = settings.CURRENT_YEAR

        with get_db() as db:
            targets = db.query(DepartmentTarget).filter(
                DepartmentTarget.target_year == year
            ).all()

            result = []
            for target in targets:
                remaining = target.target_emission - target.actual_emission
                remaining_percent = (remaining / target.target_emission * 100) if target.target_emission > 0 else 0

                result.append({
                    'id': target.id,
                    'department': target.department,
                    'target_year': target.target_year,
                    'baseline_emission': target.baseline_emission,
                    'target_reduction_rate': target.target_reduction_rate,
                    'target_emission': target.target_emission,
                    'actual_emission': target.actual_emission,
                    'achieved_rate': target.achieved_rate,
                    'remaining_budget': remaining,
                    'remaining_percent': remaining_percent,
                    'unit': target.unit,
                })

            return result

    def get_active_warnings(self, department: Optional[str] = None) -> List[Dict]:
        with get_db() as db:
            query = db.query(Warning).filter(Warning.status == 'active')

            if department:
                query = query.filter(Warning.department == department)

            warnings = query.order_by(Warning.created_at.desc()).all()

            return [{
                'id': w.id,
                'warning_code': w.warning_code,
                'warning_type': w.warning_type,
                'department': w.department,
                'title': w.title,
                'message': w.message,
                'severity': w.severity,
                'deviation': w.deviation,
                'consecutive_weeks': w.consecutive_weeks,
                'acknowledged': w.acknowledged,
                'acknowledged_by': w.acknowledged_by,
                'created_at': w.created_at.isoformat(),
            } for w in warnings]

    def get_year_to_date_summary(self, year: Optional[int] = None) -> Dict:
        if year is None:
            year = settings.CURRENT_YEAR

        targets = self.get_all_targets(year)

        total_baseline = sum(t['baseline_emission'] for t in targets)
        total_target = sum(t['target_emission'] for t in targets)
        total_actual = sum(t['actual_emission'] for t in targets)
        total_reduction_target = total_baseline - total_target
        total_achieved = total_baseline - total_actual
        overall_achieved_rate = total_achieved / total_reduction_target if total_reduction_target > 0 else 0

        return {
            'year': year,
            'total_baseline': round(total_baseline, 2),
            'total_target': round(total_target, 2),
            'total_actual': round(total_actual, 2),
            'total_reduction_target': round(total_reduction_target, 2),
            'total_achieved': round(total_achieved, 2),
            'overall_achieved_rate': round(overall_achieved_rate, 4),
            'department_targets': targets,
            'unit': 'tCO₂',
        }
