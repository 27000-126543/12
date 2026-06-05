class CarbonTrackingError(Exception):
    def __init__(self, message: str, code: str = "CARBON_ERROR"):
        self.message = message
        self.code = code
        super().__init__(self.message)


class DataSourceError(CarbonTrackingError):
    def __init__(self, message: str, source_id: str = None):
        self.source_id = source_id
        super().__init__(message, code="DATA_SOURCE_ERROR")


class CalculationError(CarbonTrackingError):
    def __init__(self, message: str, record_id: int = None):
        self.record_id = record_id
        super().__init__(message, code="CALCULATION_ERROR")


class TaskFlowError(CarbonTrackingError):
    def __init__(self, message: str, task_id: int = None, current_status: str = None):
        self.task_id = task_id
        self.current_status = current_status
        super().__init__(message, code="TASK_FLOW_ERROR")


class BudgetControlError(CarbonTrackingError):
    def __init__(self, message: str, budget_year: int = None):
        self.budget_year = budget_year
        super().__init__(message, code="BUDGET_CONTROL_ERROR")


class SimulationError(CarbonTrackingError):
    def __init__(self, message: str, scenario_id: int = None):
        self.scenario_id = scenario_id
        super().__init__(message, code="SIMULATION_ERROR")


class ReportGenerationError(CarbonTrackingError):
    def __init__(self, message: str, report_type: str = None):
        self.report_type = report_type
        super().__init__(message, code="REPORT_GENERATION_ERROR")
