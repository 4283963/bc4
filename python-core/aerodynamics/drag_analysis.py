import numpy as np
from scipy.optimize import curve_fit
from scipy import signal
from typing import Dict, Tuple, List
import json


class DragCoefficientAnalyzer:
    """
    风阻系数分析器
    
    基于无人机飞行日志数据，通过空气动力学模型拟合风阻系数
    """
    
    def __init__(self, drone_mass: float = 1.5, wing_area: float = 0.04):
        """
        初始化分析器
        
        Args:
            drone_mass: 无人机质量(kg)
            wing_area: 迎风面积(m²)
        """
        self.drone_mass = drone_mass
        self.wing_area = wing_area
        self.air_density = 1.225
        self.gravity = 9.81
    
    def quadratic_drag_model(self, velocity: np.ndarray, cd: float) -> np.ndarray:
        """
        二次风阻模型: F_drag = 0.5 * ρ * v² * Cd * A
        
        Args:
            velocity: 速度数组
            cd: 风阻系数
            
        Returns:
            风阻数组
        """
        return 0.5 * self.air_density * self.wing_area * cd * velocity ** 2
    
    def calculate_drag_coefficient(self, 
                                  accelerations: np.ndarray, 
                                  motor_thrusts: np.ndarray) -> Tuple[float, np.ndarray]:
        """
        通过加速度和推力数据拟合风阻系数
        
        基于牛顿第二定律: F_net = F_thrust - F_drag - F_gravity = ma
        
        Args:
            accelerations: 加速度数据(m/s²)
            motor_thrusts: 电机总推力(N)
            
        Returns:
            (风阻系数Cd, 拟合的风阻曲线数据)
        """
        if len(accelerations) < 10:
            return 0.5, np.array([])
        
        velocity = np.cumsum(accelerations) * (1/50)
        velocity = np.abs(velocity)
        
        net_force = self.drone_mass * accelerations
        drag_force = motor_thrusts - net_force - self.drone_mass * self.gravity
        
        valid_mask = (velocity > 0.5) & (drag_force > 0)
        if np.sum(valid_mask) < 10:
            return 0.5, np.array([])
        
        v_valid = velocity[valid_mask]
        f_valid = drag_force[valid_mask]
        
        try:
            popt, _ = curve_fit(self.quadratic_drag_model, v_valid, f_valid, p0=[0.5])
            cd = popt[0]
        except:
            cd = 0.5
        
        drag_curve = self.quadratic_drag_model(velocity, cd)
        
        return max(0.1, min(2.0, cd)), drag_curve


class TiltRiskAnalyzer:
    """
    倾斜风险分析器
    
    分析无人机倾斜趋势，计算临界侧翻风速
    """
    
    def __init__(self, max_tilt_angle: float = 45.0):
        """
        初始化分析器
        
        Args:
            max_tilt_angle: 最大安全倾斜角(度)
        """
        self.max_tilt_angle = max_tilt_angle
        self.air_density = 1.225
    
    def analyze_tilt_trend(self, 
                          roll_angles: np.ndarray, 
                          pitch_angles: np.ndarray,
                          time: np.ndarray = None) -> Dict:
        """
        分析倾斜趋势
        
        Args:
            roll_angles: 横滚角(度)
            pitch_angles: 俯仰角(度)
            time: 时间序列
            
        Returns:
            倾斜趋势分析结果
        """
        if len(roll_angles) < 10 or len(pitch_angles) < 10:
            return {'stability_score': 0.5, 'trend': 'unknown'}
        
        tilt_magnitude = np.sqrt(roll_angles ** 2 + pitch_angles ** 2)
        
        mean_tilt = np.mean(tilt_magnitude)
        std_tilt = np.std(tilt_magnitude)
        max_tilt = np.max(tilt_magnitude)
        
        roll_rate = np.diff(roll_angles) if len(roll_angles) > 1 else np.array([0])
        pitch_rate = np.diff(pitch_angles) if len(pitch_angles) > 1 else np.array([0])
        
        max_roll_rate = np.max(np.abs(roll_rate)) if len(roll_rate) > 0 else 0
        max_pitch_rate = np.max(np.abs(pitch_rate)) if len(pitch_rate) > 0 else 0
        
        if time is not None and len(time) == len(tilt_magnitude):
            dt = np.diff(time)
            dt = np.mean(dt[dt > 0]) if np.any(dt > 0) else 0.02
        else:
            dt = 0.02
        
        tilt_velocity = np.abs(np.diff(tilt_magnitude)) / dt if len(tilt_magnitude) > 1 else np.array([0])
        max_tilt_velocity = np.max(tilt_velocity) if len(tilt_velocity) > 0 else 0
        
        tilt_stability_score = max(0, 1 - (max_tilt / self.max_tilt_angle))
        
        if max_tilt_velocity > 50 or max_roll_rate > 10:
            trend = 'rapid_deterioration'
        elif max_tilt > self.max_tilt_angle * 0.8:
            trend = 'high_risk'
        elif max_tilt > self.max_tilt_angle * 0.5:
            trend = 'moderate_risk'
        else:
            trend = 'stable'
        
        return {
            'mean_tilt': float(mean_tilt),
            'std_tilt': float(std_tilt),
            'max_tilt': float(max_tilt),
            'max_roll_rate': float(max_roll_rate),
            'max_pitch_rate': float(max_pitch_rate),
            'max_tilt_velocity': float(max_tilt_velocity),
            'stability_score': float(tilt_stability_score),
            'trend': trend
        }
    
    def calculate_critical_wind_speed(self, 
                                      cd: float, 
                                      tilt_analysis: Dict,
                                      drone_mass: float = 1.5,
                                      wing_area: float = 0.04,
                                      arm_length: float = 0.25) -> Tuple[float, int, np.ndarray]:
        """
        计算临界侧翻风速
        
        基于力矩平衡模型计算:
        - 升力力矩 = 重力力矩
        - 风力矩 = 风压力 * 力臂
        
        Args:
            cd: 风阻系数
            tilt_analysis: 倾斜分析结果
            drone_mass: 无人机质量(kg)
            wing_area: 迎风面积(m²)
            arm_length: 机臂长度(m)
            
        Returns:
            (临界风速m/s, 蒲福风级, 风速-倾角曲线)
        """
        gravity = 9.81
        air_density = 1.225
        
        weight = drone_mass * gravity
        
        restoring_moment = weight * arm_length
        
        wind_speeds = np.linspace(0, 30, 100)
        
        wind_forces = 0.5 * air_density * wind_speeds ** 2 * cd * wing_area
        
        wind_moments = wind_forces * arm_length
        
        tilt_angles = np.degrees(np.arctan2(wind_moments, restoring_moment))
        
        max_safe_tilt = self.max_tilt_angle
        
        critical_idx = np.where(tilt_angles >= max_safe_tilt)[0]
        if len(critical_idx) > 0:
            critical_speed = wind_speeds[critical_idx[0]]
        else:
            critical_speed = 30.0
        
        wind_level = self.beaufort_scale(critical_speed)
        
        return critical_speed, wind_level, tilt_angles
    
    def beaufort_scale(self, wind_speed: float) -> int:
        """
        将风速转换为蒲福风级
        
        Args:
            wind_speed: 风速(m/s)
            
        Returns:
            蒲福风级(0-12)
        """
        if wind_speed < 0.3:
            return 0
        elif wind_speed < 1.6:
            return 1
        elif wind_speed < 3.4:
            return 2
        elif wind_speed < 5.5:
            return 3
        elif wind_speed < 8.0:
            return 4
        elif wind_speed < 10.8:
            return 5
        elif wind_speed < 13.9:
            return 6
        elif wind_speed < 17.2:
            return 7
        elif wind_speed < 20.8:
            return 8
        elif wind_speed < 24.5:
            return 9
        elif wind_speed < 28.5:
            return 10
        elif wind_speed < 32.7:
            return 11
        else:
            return 12
