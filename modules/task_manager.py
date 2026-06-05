from datetime import datetime, date, timedelta
from typing import List, Dict, Optional
from enum import Enum

from config import settings
from models import get_db, ReductionTask, Warning
from utils import (
    get_logger,
    generate_code,
    TaskFlowError,
)

logger = get_logger('task_manager')


class TaskStatus(str, Enum):
    PENDING = 'pending'
    IN_PROGRESS = 'in_progress'
    COMPLETED = 'completed'
    VERIFIED = 'verified'


class TaskPriority(str, Enum):
    LOW = 'low'
    MEDIUM = 'medium'
    HIGH = 'high'
    CRITICAL = 'critical'


class TaskManager:
    VALID_TRANSITIONS = {
        TaskStatus.PENDING: [TaskStatus.IN_PROGRESS],
        TaskStatus.IN_PROGRESS: [TaskStatus.COMPLETED, TaskStatus.PENDING],
        TaskStatus.COMPLETED: [TaskStatus.VERIFIED],
        TaskStatus.VERIFIED: [],
    }

    def create_task(self, title: str, description: str, department: str,
                    assignee: str, assignee_email: str,
                    priority: str = TaskPriority.MEDIUM,
                    expected_reduction: Optional[float] = None,
                    deadline: Optional[date] = None,
                    warning_id: Optional[int] = None) -> Dict:
        if deadline is None:
            deadline = date.today() + timedelta(days=14)

        with get_db() as db:
            task = ReductionTask(
                task_code=generate_code('TASK'),
                title=title,
                description=description,
                department=department,
                assignee=assignee,
                assignee_email=assignee_email,
                status=TaskStatus.PENDING,
                priority=priority,
                warning_id=warning_id,
                expected_reduction=expected_reduction,
                deadline=deadline,
            )
            db.add(task)
            db.commit()
            db.refresh(task)

            logger.info(f"Created task {task.task_code} for {department}")
            return self._task_to_dict(task)

    def create_task_from_warning(self, warning_id: int, assignee: str, assignee_email: str) -> Optional[Dict]:
        with get_db() as db:
            warning = db.query(Warning).filter(Warning.id == warning_id).first()
            if not warning:
                logger.error(f"Warning {warning_id} not found")
                return None

            expected_reduction = warning.actual_value * 0.1
            deadline = date.today() + timedelta(days=14)

            priority_map = {
                'warning': TaskPriority.HIGH,
                'critical': TaskPriority.CRITICAL,
            }
            priority = priority_map.get(warning.severity, TaskPriority.MEDIUM)

            return self.create_task(
                title=f'减排整改：{warning.title}',
                description=f'{warning.message}\n\n请制定并实施减排措施，确保碳排放回归目标范围内。'
                            f'完成后系统将自动验证减排效果。',
                department=warning.department,
                assignee=assignee,
                assignee_email=assignee_email,
                priority=priority,
                expected_reduction=round(expected_reduction, 2),
                deadline=deadline,
                warning_id=warning_id,
            )

    def get_task(self, task_id: int) -> Optional[Dict]:
        with get_db() as db:
            task = db.query(ReductionTask).filter(ReductionTask.id == task_id).first()
            return self._task_to_dict(task) if task else None

    def get_tasks_by_department(self, department: str, status: Optional[str] = None) -> List[Dict]:
        with get_db() as db:
            query = db.query(ReductionTask).filter(ReductionTask.department == department)

            if status:
                query = query.filter(ReductionTask.status == status)

            tasks = query.order_by(ReductionTask.created_at.desc()).all()
            return [self._task_to_dict(t) for t in tasks]

    def get_tasks_by_assignee(self, assignee: str, status: Optional[str] = None) -> List[Dict]:
        with get_db() as db:
            query = db.query(ReductionTask).filter(ReductionTask.assignee == assignee)

            if status:
                query = query.filter(ReductionTask.status == status)

            tasks = query.order_by(ReductionTask.created_at.desc()).all()
            return [self._task_to_dict(t) for t in tasks]

    def start_task(self, task_id: int, comments: Optional[str] = None) -> Dict:
        return self._transition_status(task_id, TaskStatus.IN_PROGRESS, comments)

    def complete_task(self, task_id: int, comments: Optional[str] = None) -> Dict:
        result = self._transition_status(task_id, TaskStatus.COMPLETED, comments)

        from modules.carbon_calculator import CarbonCalculator
        calculator = CarbonCalculator()
        verification = calculator.recalculate_after_task(task_id)

        self._transition_status(task_id, TaskStatus.VERIFIED, "系统自动验证完成")

        result['verification'] = verification
        return result

    def _transition_status(self, task_id: int, new_status: str, comments: Optional[str] = None) -> Dict:
        with get_db() as db:
            task = db.query(ReductionTask).filter(ReductionTask.id == task_id).first()

            if not task:
                raise TaskFlowError(f"Task {task_id} not found", task_id=task_id)

            if new_status not in self.VALID_TRANSITIONS.get(task.status, []):
                raise TaskFlowError(
                    f"Invalid transition from {task.status} to {new_status}",
                    task_id=task_id,
                    current_status=task.status
                )

            task.status = new_status

            now = datetime.now()
            if new_status == TaskStatus.IN_PROGRESS:
                task.started_at = now
            elif new_status == TaskStatus.COMPLETED:
                task.completed_at = now

            if comments:
                if task.comments:
                    task.comments = f"{task.comments}\n\n{now.isoformat()}: {comments}"
                else:
                    task.comments = f"{now.isoformat()}: {comments}"

            db.commit()
            db.refresh(task)

            logger.info(f"Task {task.task_code} transitioned to {new_status}")
            return self._task_to_dict(task)

    def update_task(self, task_id: int, **kwargs) -> Optional[Dict]:
        with get_db() as db:
            task = db.query(ReductionTask).filter(ReductionTask.id == task_id).first()
            if not task:
                return None

            for key, value in kwargs.items():
                if hasattr(task, key):
                    setattr(task, key, value)

            db.commit()
            db.refresh(task)
            return self._task_to_dict(task)

    def get_task_completion_rate(self, department: Optional[str] = None,
                                 start_date: Optional[date] = None,
                                 end_date: Optional[date] = None) -> Dict:
        with get_db() as db:
            query = db.query(ReductionTask)

            if department:
                query = query.filter(ReductionTask.department == department)

            if start_date:
                query = query.filter(ReductionTask.created_at >= start_date)

            if end_date:
                query = query.filter(ReductionTask.created_at <= end_date)

            tasks = query.all()

            if not tasks:
                return {
                    'total': 0,
                    'completed': 0,
                    'in_progress': 0,
                    'pending': 0,
                    'completion_rate': 0.0,
                }

            total = len(tasks)
            completed = sum(1 for t in tasks if t.status in [TaskStatus.COMPLETED, TaskStatus.VERIFIED])
            rate = completed / total if total > 0 else 0

            return {
                'total': total,
                'completed': completed,
                'in_progress': sum(1 for t in tasks if t.status == TaskStatus.IN_PROGRESS),
                'pending': sum(1 for t in tasks if t.status == TaskStatus.PENDING),
                'completion_rate': round(rate, 4),
            }

    def get_overdue_tasks(self) -> List[Dict]:
        today = date.today()
        with get_db() as db:
            tasks = db.query(ReductionTask).filter(
                ReductionTask.deadline < today,
                ReductionTask.status.notin_([TaskStatus.COMPLETED, TaskStatus.VERIFIED])
            ).all()

            return [self._task_to_dict(t) for t in tasks]

    def get_tasks_summary(self, start_date: Optional[date] = None,
                          end_date: Optional[date] = None) -> Dict:
        with get_db() as db:
            query = db.query(ReductionTask)

            if start_date:
                query = query.filter(ReductionTask.created_at >= start_date)
            if end_date:
                query = query.filter(ReductionTask.created_at <= end_date)

            tasks = query.all()

            by_department = {}
            by_status = {}
            by_priority = {}
            total_expected_reduction = 0.0
            total_actual_reduction = 0.0

            for task in tasks:
                dept = task.department
                status = task.status
                priority = task.priority

                by_department[dept] = by_department.get(dept, 0) + 1
                by_status[status] = by_status.get(status, 0) + 1
                by_priority[priority] = by_priority.get(priority, 0) + 1

                if task.expected_reduction:
                    total_expected_reduction += task.expected_reduction
                if task.actual_reduction:
                    total_actual_reduction += task.actual_reduction

            return {
                'total_tasks': len(tasks),
                'by_department': by_department,
                'by_status': by_status,
                'by_priority': by_priority,
                'total_expected_reduction': round(total_expected_reduction, 2),
                'total_actual_reduction': round(total_actual_reduction, 2),
                'unit': 'tCO₂',
            }

    def _task_to_dict(self, task: ReductionTask) -> Dict:
        return {
            'id': task.id,
            'task_code': task.task_code,
            'title': task.title,
            'description': task.description,
            'department': task.department,
            'assignee': task.assignee,
            'assignee_email': task.assignee_email,
            'status': task.status,
            'priority': task.priority,
            'warning_id': task.warning_id,
            'expected_reduction': task.expected_reduction,
            'actual_reduction': task.actual_reduction,
            'deadline': task.deadline.isoformat() if task.deadline else None,
            'started_at': task.started_at.isoformat() if task.started_at else None,
            'completed_at': task.completed_at.isoformat() if task.completed_at else None,
            'verified_at': task.verified_at.isoformat() if task.verified_at else None,
            'verification_result': task.verification_result,
            'comments': task.comments,
            'created_at': task.created_at.isoformat(),
            'updated_at': task.updated_at.isoformat(),
        }
