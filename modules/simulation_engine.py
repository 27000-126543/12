from datetime import datetime, date, timedelta
from typing import List, Dict, Optional, Tuple
from collections import defaultdict
import pandas as pd
import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import PolynomialFeatures

from config import settings
from models import get_db, EmissionRecord, SimulationScenario
from utils import (
    get_logger,
    generate_code,
    get_month_range,
    SimulationError,
)
from modules.carbon_calculator import CarbonCalculator

logger = get_logger('simulation_engine')


class SimulationEngine:
    def __init__(self):
        self.calculator = CarbonCalculator()

    def create_scenario(self, name: str, description: str, parameters: Dict,
                        created_by: str = "system") -> Dict:
        with get_db() as db:
            scenario = SimulationScenario(
                scenario_code=generate_code('SCEN'),
                name=name,
                description=description,
                created_by=created_by,
                parameters=parameters,
                status='draft',
            )
            db.add(scenario)
            db.commit()
            db.refresh(scenario)

            logger.info(f"Created simulation scenario: {scenario.scenario_code}")
            return self._scenario_to_dict(scenario)

    def run_simulation(self, scenario_id: int) -> Dict:
        with get_db() as db:
            scenario = db.query(SimulationScenario).filter(SimulationScenario.id == scenario_id).first()
            if not scenario:
                raise SimulationError(f"Scenario {scenario_id} not found", scenario_id=scenario_id)

            parameters = scenario.parameters or {}
            baseline_emission = self._calculate_baseline_emission(parameters)
            predicted_emission = self._predict_emission(parameters, baseline_emission)

            expected_reduction = baseline_emission - predicted_emission
            reduction_rate = expected_reduction / baseline_emission if baseline_emission > 0 else 0

            chart_data = self._generate_chart_data(parameters, baseline_emission, predicted_emission)

            scenario.baseline_emission = round(baseline_emission, 2)
            scenario.predicted_emission = round(predicted_emission, 2)
            scenario.expected_reduction = round(expected_reduction, 2)
            scenario.reduction_rate = round(reduction_rate, 4)
            scenario.chart_data = chart_data
            scenario.status = 'completed'
            db.commit()
            db.refresh(scenario)

            logger.info(f"Simulation completed for {scenario.scenario_code}: "
                       f"baseline={baseline_emission:.2f}, predicted={predicted_emission:.2f}, "
                       f"reduction={expected_reduction:.2f} ({reduction_rate:.1%})")

            return self._scenario_to_dict(scenario)

    def _calculate_baseline_emission(self, parameters: Dict) -> float:
        period = parameters.get('period', 'year')
        department = parameters.get('department')
        end_date = date.today()

        if period == 'year':
            start_date = date(end_date.year, 1, 1)
        elif period == 'quarter':
            quarter = (end_date.month - 1) // 3
            start_date = date(end_date.year, quarter * 3 + 1, 1)
        elif period == 'month':
            start_date = date(end_date.year, end_date.month, 1)
        else:
            start_date = end_date - timedelta(days=365)

        return self.calculator._get_department_emission(department, start_date, end_date) if department \
            else self.calculator.get_total_emission_for_year(end_date.year)

    def _get_historical_monthly_data(self, department: Optional[str] = None,
                                     months: int = 6) -> pd.DataFrame:
        end_date = date.today()
        start_date = date(end_date.year - 1, end_date.month, 1)

        with get_db() as db:
            query = db.query(
                EmissionRecord.record_date,
                EmissionRecord.department,
                EmissionRecord.emission_type,
                EmissionRecord.emission_value
            ).filter(
                EmissionRecord.record_date >= start_date,
                EmissionRecord.record_date <= end_date
            )

            if department:
                query = query.filter(EmissionRecord.department == department)

            records = query.all()

        if not records:
            return pd.DataFrame()

        df = pd.DataFrame([{
            'date': pd.Timestamp(r.record_date),
            'department': r.department,
            'emission_type': r.emission_type,
            'value': r.emission_value
        } for r in records])

        df['year_month'] = df['date'].dt.to_period('M')

        monthly_data = df.groupby('year_month')['value'].sum().reset_index()
        monthly_data['year_month'] = monthly_data['year_month'].dt.to_timestamp()
        monthly_data = monthly_data.sort_values('year_month')

        return monthly_data

    def _predict_with_linear_regression(self, historical_data: pd.DataFrame,
                                        forecast_months: int = 12) -> Tuple[np.ndarray, np.ndarray]:
        if len(historical_data) < 3:
            return np.array([]), np.array([])

        X = np.arange(len(historical_data)).reshape(-1, 1)
        y = historical_data['value'].values

        model = LinearRegression()
        model.fit(X, y)

        X_forecast = np.arange(len(historical_data), len(historical_data) + forecast_months).reshape(-1, 1)
        y_forecast = model.predict(X_forecast)

        X_history = np.arange(len(historical_data)).reshape(-1, 1)
        y_history_pred = model.predict(X_history)

        return y_forecast, y_history_pred

    def _predict_with_moving_average(self, historical_data: pd.DataFrame,
                                     window: int = 3,
                                     forecast_months: int = 12) -> Tuple[np.ndarray, np.ndarray]:
        if len(historical_data) < window:
            return np.array([]), np.array([])

        values = historical_data['value'].values
        ma_history = pd.Series(values).rolling(window=window, min_periods=1).mean().values

        last_ma = ma_history[-1]
        ma_forecast = np.array([last_ma] * forecast_months)

        return ma_forecast, ma_history

    def _predict_emission(self, parameters: Dict, baseline: float) -> float:
        department = parameters.get('department')
        period = parameters.get('period', 'year')
        forecast_months = 12 if period == 'year' else (3 if period == 'quarter' else 1)

        historical_data = self._get_historical_monthly_data(department, months=6)

        if len(historical_data) >= 3:
            lr_forecast, _ = self._predict_with_linear_regression(historical_data, forecast_months)
            ma_forecast, _ = self._predict_with_moving_average(historical_data, 3, forecast_months)

            if len(lr_forecast) > 0 and len(ma_forecast) > 0:
                base_prediction = (lr_forecast.sum() * 0.6 + ma_forecast.sum() * 0.4)
            elif len(lr_forecast) > 0:
                base_prediction = lr_forecast.sum()
            elif len(ma_forecast) > 0:
                base_prediction = ma_forecast.sum()
            else:
                base_prediction = baseline
        else:
            base_prediction = baseline

        adjustments = parameters.get('adjustments', [])
        predicted = base_prediction

        for adjustment in adjustments:
            factor_type = adjustment.get('type')
            change_percent = adjustment.get('change_percent', 0) / 100
            impact_factor = adjustment.get('impact_factor', 1.0)

            impact = self._calculate_adjustment_impact(factor_type, change_percent, impact_factor, predicted)
            predicted += impact

        strategies = parameters.get('strategies', [])
        for strategy in strategies:
            strategy_type = strategy.get('type')
            reduction_rate = strategy.get('reduction_rate', 0) / 100
            target_type = strategy.get('target_type', 'overall')

            if target_type == 'overall':
                predicted *= (1 - reduction_rate)
            else:
                impact = self._calculate_strategy_impact(strategy_type, reduction_rate, predicted)
                predicted -= impact

        return max(0, predicted)

    def _calculate_adjustment_impact(self, factor_type: str, change_percent: float,
                                     impact_factor: float, baseline: float) -> float:
        factor_contribution = self._get_factor_contribution(factor_type)
        return baseline * factor_contribution * change_percent * impact_factor

    def _get_factor_contribution(self, factor_type: str) -> float:
        contributions = {
            'electricity': 0.40,
            'coal': 0.25,
            'natural_gas': 0.15,
            'diesel': 0.10,
            'transport_road': 0.05,
            'steam': 0.03,
            'water_treatment': 0.01,
            'waste_incineration': 0.01,
        }
        return contributions.get(factor_type, 0.05)

    def _calculate_strategy_impact(self, strategy_type: str, reduction_rate: float,
                                   current_emission: float) -> float:
        strategy_effectiveness = {
            'production_optimization': 0.85,
            'supplier_change': 0.70,
            'equipment_upgrade': 0.90,
            'energy_efficiency': 0.80,
            'transport_optimization': 0.75,
            'renewable_energy': 0.95,
            'process_improvement': 0.65,
            'waste_reduction': 0.60,
        }
        effectiveness = strategy_effectiveness.get(strategy_type, 0.70)
        return current_emission * reduction_rate * effectiveness

    def _generate_chart_data(self, parameters: Dict, baseline: float,
                             predicted: float) -> Dict:
        department = parameters.get('department')
        forecast_months = 12

        historical_data = self._get_historical_monthly_data(department, months=6)

        labels = []
        baseline_data = []
        predicted_data = []
        historical_labels = []
        historical_values = []

        if len(historical_data) >= 3:
            lr_forecast, lr_history = self._predict_with_linear_regression(historical_data, forecast_months)
            ma_forecast, ma_history = self._predict_with_moving_average(historical_data, 3, forecast_months)

            for i, row in historical_data.iterrows():
                month_str = row['year_month'].strftime('%Y-%m')
                historical_labels.append(month_str)
                historical_values.append(round(row['value'], 2))

            last_month = historical_data['year_month'].max()
            for i in range(forecast_months):
                forecast_date = last_month + pd.DateOffset(months=i + 1)
                labels.append(forecast_date.strftime('%Y-%m'))

                if len(lr_forecast) > 0 and len(ma_forecast) > 0:
                    monthly_baseline = lr_forecast[i] * 0.6 + ma_forecast[i] * 0.4
                elif len(lr_forecast) > 0:
                    monthly_baseline = lr_forecast[i]
                elif len(ma_forecast) > 0:
                    monthly_baseline = ma_forecast[i]
                else:
                    monthly_baseline = baseline / 12

                reduction_progress = min(1, (i + 1) / 6)
                overall_reduction_rate = 1 - predicted / baseline if baseline > 0 else 0
                monthly_predicted = monthly_baseline * (1 - overall_reduction_rate * reduction_progress)

                baseline_data.append(round(monthly_baseline, 2))
                predicted_data.append(round(monthly_predicted, 2))
        else:
            for i in range(forecast_months):
                month_date = date(date.today().year, i + 1, 1)
                labels.append(month_date.strftime('%Y-%m'))
                monthly_baseline = baseline / 12
                baseline_data.append(round(monthly_baseline, 2))
                reduction_progress = min(1, (i + 1) / 6)
                overall_reduction_rate = 1 - predicted / baseline if baseline > 0 else 0
                monthly_predicted = monthly_baseline * (1 - overall_reduction_rate * reduction_progress)
                predicted_data.append(round(monthly_predicted, 2))

        department_data = []
        for dept in settings.DEPARTMENTS:
            dept_factor = self._get_department_factor(dept)
            department_data.append({
                'department': dept,
                'baseline': round(baseline * dept_factor, 2),
                'predicted': round(predicted * dept_factor, 2),
                'reduction': round(baseline * dept_factor - predicted * dept_factor, 2),
            })

        return {
            'monthly_trend': {
                'labels': labels,
                'baseline': baseline_data,
                'predicted': predicted_data,
            },
            'historical_trend': {
                'labels': historical_labels,
                'values': historical_values,
            },
            'department_comparison': department_data,
            'summary': {
                'baseline': round(baseline, 2),
                'predicted': round(predicted, 2),
                'reduction': round(baseline - predicted, 2),
                'reduction_rate': round((1 - predicted / baseline) * 100, 2) if baseline > 0 else 0,
                'prediction_method': 'linear_regression+moving_average' if len(historical_data) >= 3 else 'baseline_average',
                'historical_months': len(historical_data),
            }
        }

    def _get_department_factor(self, department: str) -> float:
        factors = {
            '生产部': 0.35,
            '物流部': 0.20,
            '能源部': 0.25,
            '行政部': 0.05,
            '环保部': 0.05,
            '采购部': 0.03,
            '研发部': 0.04,
            '销售部': 0.03,
        }
        return factors.get(department, 0.05)

    def compare_scenarios(self, scenario_ids: List[int]) -> Dict:
        scenarios = []
        for sid in scenario_ids:
            with get_db() as db:
                scenario = db.query(SimulationScenario).filter(SimulationScenario.id == sid).first()
                if scenario and scenario.status == 'completed':
                    scenarios.append(self._scenario_to_dict(scenario))

        if not scenarios:
            raise SimulationError("No completed scenarios found for comparison")

        comparison = {
            'scenarios': scenarios,
            'comparison_chart': self._generate_comparison_chart(scenarios),
            'recommendation': self._generate_recommendation(scenarios),
        }

        return comparison

    def _generate_comparison_chart(self, scenarios: List[Dict]) -> Dict:
        labels = [s['name'] for s in scenarios]
        baseline_values = [s.get('baseline_emission', 0) for s in scenarios]
        predicted_values = [s.get('predicted_emission', 0) for s in scenarios]
        reductions = [s.get('expected_reduction', 0) for s in scenarios]
        reduction_rates = [s.get('reduction_rate', 0) * 100 for s in scenarios]

        return {
            'labels': labels,
            'baseline': baseline_values,
            'predicted': predicted_values,
            'reduction': reductions,
            'reduction_rate_percent': reduction_rates,
        }

    def _generate_recommendation(self, scenarios: List[Dict]) -> Dict:
        best_scenario = max(scenarios, key=lambda s: s.get('reduction_rate', 0))

        return {
            'recommended_scenario': best_scenario['name'],
            'recommended_scenario_id': best_scenario['id'],
            'max_reduction_rate': round(best_scenario.get('reduction_rate', 0) * 100, 2),
            'expected_savings': round(best_scenario.get('expected_reduction', 0), 2),
            'reasoning': f"方案 '{best_scenario['name']}' 预计可实现 {best_scenario.get('reduction_rate', 0) * 100:.1f}% 的减排率，"
                        f"减少碳排放 {best_scenario.get('expected_reduction', 0):.2f} tCO₂，为所有方案中最优。",
        }

    def get_scenario(self, scenario_id: int) -> Optional[Dict]:
        with get_db() as db:
            scenario = db.query(SimulationScenario).filter(SimulationScenario.id == scenario_id).first()
            return self._scenario_to_dict(scenario) if scenario else None

    def list_scenarios(self, status: Optional[str] = None) -> List[Dict]:
        with get_db() as db:
            query = db.query(SimulationScenario)
            if status:
                query = query.filter(SimulationScenario.status == status)
            scenarios = query.order_by(SimulationScenario.created_at.desc()).all()
            return [self._scenario_to_dict(s) for s in scenarios]

    def generate_production_schedule_scenario(self, department: str,
                                              optimization_level: str = 'medium',
                                              period: str = 'year') -> Dict:
        optimization_factors = {
            'low': 0.03,
            'medium': 0.08,
            'high': 0.15,
        }

        parameters = {
            'type': 'production_schedule',
            'department': department,
            'period': period,
            'optimization_level': optimization_level,
            'adjustments': [
                {
                    'type': 'electricity',
                    'change_percent': -optimization_factors[optimization_level] * 100,
                    'impact_factor': 1.0,
                    'description': '错峰用电优化',
                },
                {
                    'type': 'steam',
                    'change_percent': -optimization_factors[optimization_level] * 0.8 * 100,
                    'impact_factor': 1.0,
                    'description': '热力系统调度优化',
                },
            ],
            'strategies': [
                {
                    'type': 'production_optimization',
                    'reduction_rate': optimization_factors[optimization_level] * 100,
                    'target_type': 'department',
                    'description': '生产排程优化',
                }
            ]
        }

        name = f"生产排程优化 - {department} - {optimization_level}"
        description = f"通过调整生产排程，优化{department}的能源使用，预计实现{optimization_factors[optimization_level]*100:.0f}%的减排效果。"

        return self.create_scenario(name, description, parameters, created_by='system')

    def generate_supplier_change_scenario(self, department: str,
                                          new_supplier_emission_factor: float,
                                          current_supplier_emission_factor: float = 0.156) -> Dict:
        reduction_rate = (current_supplier_emission_factor - new_supplier_emission_factor) / current_supplier_emission_factor

        parameters = {
            'type': 'supplier_change',
            'department': department,
            'period': 'year',
            'current_factor': current_supplier_emission_factor,
            'new_factor': new_supplier_emission_factor,
            'adjustments': [
                {
                    'type': 'transport_road',
                    'change_percent': -reduction_rate * 100,
                    'impact_factor': 1.0,
                    'description': '更换低碳运输供应商',
                }
            ],
            'strategies': [
                {
                    'type': 'supplier_change',
                    'reduction_rate': reduction_rate * 100,
                    'target_type': 'department',
                    'description': '供应商更换',
                }
            ]
        }

        name = f"供应商更换 - {department}"
        description = f"将运输供应商更换为低碳排放供应商，排放因子从{current_supplier_emission_factor}降至{new_supplier_emission_factor} tCO₂/1000t·km。"

        return self.create_scenario(name, description, parameters, created_by='system')

    def _scenario_to_dict(self, scenario: SimulationScenario) -> Dict:
        return {
            'id': scenario.id,
            'scenario_code': scenario.scenario_code,
            'name': scenario.name,
            'description': scenario.description,
            'created_by': scenario.created_by,
            'parameters': scenario.parameters,
            'baseline_emission': scenario.baseline_emission,
            'predicted_emission': scenario.predicted_emission,
            'expected_reduction': scenario.expected_reduction,
            'reduction_rate': scenario.reduction_rate,
            'status': scenario.status,
            'chart_data': scenario.chart_data,
            'created_at': scenario.created_at.isoformat(),
            'updated_at': scenario.updated_at.isoformat(),
        }
