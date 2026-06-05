from datetime import datetime, date
from typing import Optional, Dict, List

from config import settings
from models import get_db, BudgetControl, ProjectApproval, EmissionRecord
from utils import (
    get_logger,
    generate_code,
    BudgetControlError,
)
from modules.carbon_calculator import CarbonCalculator

logger = get_logger('budget_controller')


class BudgetController:
    def __init__(self):
        self.calculator = CarbonCalculator()
        self.warning_threshold = settings.BUDGET_WARNING_THRESHOLD
        self.high_emission_threshold = settings.HIGH_EMISSION_PROJECT_THRESHOLD

    def initialize_budget(self, year: Optional[int] = None,
                          total_budget: Optional[float] = None) -> Dict:
        if year is None:
            year = settings.CURRENT_YEAR
        if total_budget is None:
            total_budget = settings.ANNUAL_BUDGET

        with get_db() as db:
            existing = db.query(BudgetControl).filter(BudgetControl.budget_year == year).first()

            if existing:
                logger.info(f"Budget already exists for {year}")
                return self._budget_to_dict(existing)

            budget = BudgetControl(
                budget_year=year,
                total_budget=total_budget,
                used_budget=0.0,
                remaining_budget=total_budget,
                warning_threshold=self.warning_threshold,
                warning_triggered=False,
                approval_frozen=False,
            )
            db.add(budget)
            db.commit()
            db.refresh(budget)

            logger.info(f"Budget initialized for {year}: {total_budget} tCO₂")
            return self._budget_to_dict(budget)

    def update_used_budget(self, year: Optional[int] = None) -> Dict:
        if year is None:
            year = settings.CURRENT_YEAR

        total_emission = self.calculator.get_total_emission_for_year(year)

        with get_db() as db:
            budget = db.query(BudgetControl).filter(BudgetControl.budget_year == year).first()
            if not budget:
                budget = self.initialize_budget(year)
                budget = db.query(BudgetControl).filter(BudgetControl.budget_year == year).first()

            budget.used_budget = round(total_emission, 2)
            budget.remaining_budget = round(budget.total_budget - total_emission, 2)

            usage_rate = total_emission / budget.total_budget if budget.total_budget > 0 else 0

            if usage_rate >= budget.warning_threshold and not budget.warning_triggered:
                budget.warning_triggered = True
                budget.warning_triggered_at = datetime.now()
                logger.warning(f"Budget warning triggered for {year}: {usage_rate:.1%} used")

            if usage_rate >= 1.0 and not budget.approval_frozen:
                budget.approval_frozen = True
                budget.approval_frozen_at = datetime.now()
                logger.critical(f"Budget exhausted for {year}, project approval frozen")

            db.commit()
            db.refresh(budget)

            result = self._budget_to_dict(budget)
            result['usage_rate'] = round(usage_rate, 4)

            return result

    def check_budget_status(self, year: Optional[int] = None) -> Dict:
        if year is None:
            year = settings.CURRENT_YEAR

        result = self.update_used_budget(year)

        status = 'normal'
        if result['approval_frozen']:
            status = 'frozen'
        elif result['warning_triggered']:
            status = 'warning'

        result['status'] = status
        return result

    def submit_project_approval(self, project_name: str, department: str,
                                estimated_emission: float, estimated_cost: Optional[float] = None,
                                description: str = "") -> Dict:
        budget_status = self.check_budget_status()

        is_high_emission = estimated_emission >= self.high_emission_threshold
        frozen = False
        frozen_reason = None

        if budget_status['status'] == 'frozen':
            frozen = True
            frozen_reason = f"年度碳预算已耗尽，所有高排放项目审批已冻结。当前已使用{budget_status['used_budget']:.2f}/{budget_status['total_budget']:.2f} tCO₂"
        elif budget_status['status'] == 'warning' and is_high_emission:
            frozen = True
            frozen_reason = f"年度碳预算已使用{budget_status['usage_rate']*100:.1f}%，超过预警阈值{self.warning_threshold*100:.0f}%，高排放项目审批已临时冻结。"

        with get_db() as db:
            project = ProjectApproval(
                project_code=generate_code('PROJ'),
                project_name=project_name,
                department=department,
                estimated_emission=estimated_emission,
                estimated_cost=estimated_cost,
                description=description,
                status='pending' if not frozen else 'frozen',
                is_high_emission=is_high_emission,
                frozen_reason=frozen_reason,
            )
            db.add(project)
            db.commit()
            db.refresh(project)

            if frozen:
                logger.warning(f"Project {project.project_code} frozen: {frozen_reason}")
            else:
                logger.info(f"Project {project.project_code} submitted for approval")

            return self._project_to_dict(project)

    def approve_project(self, project_id: int, approved_by: str) -> Optional[Dict]:
        with get_db() as db:
            project = db.query(ProjectApproval).filter(ProjectApproval.id == project_id).first()
            if not project:
                return None

            if project.status == 'frozen':
                raise BudgetControlError(
                    f"Project {project.project_code} is frozen and cannot be approved",
                    budget_year=settings.CURRENT_YEAR
                )

            project.status = 'approved'
            project.approved_by = approved_by
            project.approved_at = datetime.now()
            db.commit()
            db.refresh(project)

            logger.info(f"Project {project.project_code} approved by {approved_by}")
            return self._project_to_dict(project)

    def reject_project(self, project_id: int, rejected_by: str,
                       rejection_reason: str) -> Optional[Dict]:
        with get_db() as db:
            project = db.query(ProjectApproval).filter(ProjectApproval.id == project_id).first()
            if not project:
                return None

            project.status = 'rejected'
            project.rejected_by = rejected_by
            project.rejected_at = datetime.now()
            project.rejection_reason = rejection_reason
            db.commit()
            db.refresh(project)

            logger.info(f"Project {project.project_code} rejected by {rejected_by}")
            return self._project_to_dict(project)

    def thaw_approval(self, year: Optional[int] = None) -> Dict:
        if year is None:
            year = settings.CURRENT_YEAR

        with get_db() as db:
            budget = db.query(BudgetControl).filter(BudgetControl.budget_year == year).first()
            if not budget:
                raise BudgetControlError(f"No budget found for {year}", budget_year=year)

            budget.approval_frozen = False
            budget.warning_triggered = False
            budget.warning_triggered_at = None
            budget.approval_frozen_at = None
            db.commit()
            db.refresh(budget)

            db.query(ProjectApproval).filter(
                ProjectApproval.status == 'frozen'
            ).update({'status': 'pending', 'frozen_reason': None})
            db.commit()

            logger.info(f"Project approval thawed for {year}")
            return self._budget_to_dict(budget)

    def get_project(self, project_id: int) -> Optional[Dict]:
        with get_db() as db:
            project = db.query(ProjectApproval).filter(ProjectApproval.id == project_id).first()
            return self._project_to_dict(project) if project else None

    def list_projects(self, department: Optional[str] = None,
                      status: Optional[str] = None) -> List[Dict]:
        with get_db() as db:
            query = db.query(ProjectApproval)

            if department:
                query = query.filter(ProjectApproval.department == department)
            if status:
                query = query.filter(ProjectApproval.status == status)

            projects = query.order_by(ProjectApproval.created_at.desc()).all()
            return [self._project_to_dict(p) for p in projects]

    def get_budget_summary(self, year: Optional[int] = None) -> Dict:
        budget_status = self.check_budget_status(year)

        with get_db() as db:
            projects = db.query(ProjectApproval).filter(
                ProjectApproval.created_at >= date(budget_status.get('budget_year', settings.CURRENT_YEAR), 1, 1)
            ).all()

        total_projects = len(projects)
        approved_emission = sum(p.estimated_emission for p in projects if p.status == 'approved')

        summary = {
            **budget_status,
            'total_projects': total_projects,
            'approved_projects': sum(1 for p in projects if p.status == 'approved'),
            'pending_projects': sum(1 for p in projects if p.status == 'pending'),
            'frozen_projects': sum(1 for p in projects if p.status == 'frozen'),
            'rejected_projects': sum(1 for p in projects if p.status == 'rejected'),
            'approved_emission': round(approved_emission, 2),
            'high_emission_threshold': self.high_emission_threshold,
            'warning_threshold_percent': self.warning_threshold * 100,
        }

        return summary

    def _budget_to_dict(self, budget: BudgetControl) -> Dict:
        return {
            'id': budget.id,
            'budget_year': budget.budget_year,
            'total_budget': budget.total_budget,
            'used_budget': budget.used_budget,
            'remaining_budget': budget.remaining_budget,
            'warning_threshold': budget.warning_threshold,
            'warning_triggered': budget.warning_triggered,
            'warning_triggered_at': budget.warning_triggered_at.isoformat() if budget.warning_triggered_at else None,
            'approval_frozen': budget.approval_frozen,
            'approval_frozen_at': budget.approval_frozen_at.isoformat() if budget.approval_frozen_at else None,
            'created_at': budget.created_at.isoformat(),
            'updated_at': budget.updated_at.isoformat(),
        }

    def _project_to_dict(self, project: ProjectApproval) -> Dict:
        return {
            'id': project.id,
            'project_code': project.project_code,
            'project_name': project.project_name,
            'department': project.department,
            'estimated_emission': project.estimated_emission,
            'estimated_cost': project.estimated_cost,
            'description': project.description,
            'status': project.status,
            'is_high_emission': project.is_high_emission,
            'frozen_reason': project.frozen_reason,
            'approved_by': project.approved_by,
            'approved_at': project.approved_at.isoformat() if project.approved_at else None,
            'rejected_by': project.rejected_by,
            'rejected_at': project.rejected_at.isoformat() if project.rejected_at else None,
            'rejection_reason': project.rejection_reason,
            'created_at': project.created_at.isoformat(),
            'updated_at': project.updated_at.isoformat(),
        }
