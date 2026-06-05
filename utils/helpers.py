import uuid
import math
from datetime import datetime, date, timedelta
from dateutil.relativedelta import relativedelta
from typing import List, Callable, Any, Optional, Tuple
import logging

logger = logging.getLogger(__name__)


def generate_code(prefix: str) -> str:
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    unique = str(uuid.uuid4().hex)[:8].upper()
    return f"{prefix}_{timestamp}_{unique}"


def get_month_range(year: int, month: int) -> Tuple[date, date]:
    start_date = date(year, month, 1)
    if month == 12:
        end_date = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        end_date = date(year, month + 1, 1) - timedelta(days=1)
    return start_date, end_date


def get_week_range(reference_date: Optional[date] = None) -> Tuple[date, date]:
    if reference_date is None:
        reference_date = date.today()
    start_date = reference_date - timedelta(days=reference_date.weekday())
    end_date = start_date + timedelta(days=6)
    return start_date, end_date


def parse_date_safe(date_str: Any, fmt: str = '%Y-%m-%d') -> Optional[date]:
    if date_str is None:
        return None
    if isinstance(date_str, date):
        return date_str
    if isinstance(date_str, datetime):
        return date_str.date()
    try:
        return datetime.strptime(str(date_str), fmt).date()
    except (ValueError, TypeError):
        logger.warning(f"Failed to parse date: {date_str}")
        return None


def convert_to_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        logger.warning(f"Failed to convert to float: {value}")
        return default


def batch_process(items: List[Any], process_func: Callable, batch_size: int = 100) -> List[Any]:
    results = []
    total = len(items)
    for i in range(0, total, batch_size):
        batch = items[i:i + batch_size]
        try:
            batch_results = process_func(batch)
            if batch_results:
                results.extend(batch_results)
            logger.info(f"Processed batch {i // batch_size + 1}/{math.ceil(total / batch_size)}, items: {len(batch)}")
        except Exception as e:
            logger.error(f"Error processing batch {i // batch_size + 1}: {e}")
            raise
    return results


def calculate_deviation(actual: float, target: float) -> float:
    if target == 0:
        return 0.0 if actual == 0 else float('inf')
    return (actual - target) / abs(target)


def get_previous_n_months(n: int, end_date: Optional[date] = None) -> List[Tuple[int, int]]:
    if end_date is None:
        end_date = date.today()
    months = []
    current = end_date
    for _ in range(n):
        months.append((current.year, current.month))
        current = current - relativedelta(months=1)
    return months
