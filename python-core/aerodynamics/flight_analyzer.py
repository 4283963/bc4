import numpy as np
import json
import gc
import logging
import time
import signal
from typing import Dict, Any, Tuple, Optional, Callable
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from utils.log_parser import (
    parse_blackbox_log, extract_flight_data, clean_flight_data,
    get_memory_usage_mb, logger as parser_logger
)
from aerodynamics.drag_analysis import DragCoefficientAnalyzer, TiltRiskAnalyzer
from aerodynamics.spatial_analysis import SpatialDragAnalyzer, DangerLevel

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('flight_analyzer')

ANALYSIS_TIMEOUT_SECONDS = 1800


class AnalysisTimeoutError(Exception):
    pass


class FlightAnalyzer:
    """
    无人机飞行分析主类
    
    整合日志解析、风阻系数计算、倾斜风险分析
    支持大文件处理、进度跟踪和心跳机制
    """
    
    def __init__(self, config: Dict = None):
        """
        初始化分析器
        
        Args:
            config: 配置参数
        """
        self.config = config or {}
        
        self.drone_mass = self.config.get('drone_mass', 1.5)
        self.wing_area = self.config.get('wing_area', 0.04)
        self.arm_length = self.config.get('arm_length', 0.25)
        self.max_tilt_angle = self.config.get('max_tilt_angle', 45.0)
        self.timeout = self.config.get('timeout_seconds', ANALYSIS_TIMEOUT_SECONDS)
        
        self.drag_analyzer = DragCoefficientAnalyzer(
            drone_mass=self.drone_mass,
            wing_area=self.wing_area
        )
        
        self.tilt_analyzer = TiltRiskAnalyzer(
            max_tilt_angle=self.max_tilt_angle
        )
        
        self.spatial_analyzer = SpatialDragAnalyzer(
            window_size=self.config.get('spatial_window_size', 50),
            drag_spike_threshold=self.config.get('drag_spike_threshold', 1.5),
            altitude_bin_size=self.config.get('altitude_bin_size', 10.0),
            grid_cell_size=self.config.get('grid_cell_size', 25.0)
        )
        
        self._start_time = None
        self._progress_callback = None
        self._heartbeat_callback = None
        self._flight_id = None
    
    def _setup_timeout_handler(self):
        """设置超时处理"""
        def timeout_handler(signum, frame):
            raise AnalysisTimeoutError(
                f"Analysis timed out after {self.timeout} seconds"
            )
        
        try:
            signal.signal(signal.SIGALRM, timeout_handler)
            signal.alarm(self.timeout)
        except (ValueError, OSError) as e:
            logger.warning(f"Could not set signal alarm: {e}")
    
    def _clear_timeout_handler(self):
        """清除超时处理"""
        try:
            signal.alarm(0)
        except (ValueError, OSError):
            pass
    
    def set_progress_callback(self, callback: Callable[[str, int, int], None]):
        """
        设置进度回调函数
        
        Args:
            callback: 回调函数(step_name, current, total)
        """
        self._progress_callback = callback
    
    def set_heartbeat_callback(self, callback: Callable[[str, str, Optional[float]], None]):
        """
        设置心跳回调函数
        
        Args:
            callback: 回调函数(flight_id, status, progress)
        """
        self._heartbeat_callback = callback
    
    def _send_heartbeat(self, status: str, progress: Optional[float] = None):
        """发送心跳"""
        if self._heartbeat_callback and self._flight_id:
            try:
                self._heartbeat_callback(self._flight_id, status, progress)
            except Exception as e:
                logger.warning(f"Failed to send heartbeat: {e}")
    
    def _report_progress(self, step: str, current: int = 0, total: int = 100):
        """报告进度"""
        if self._progress_callback:
            try:
                self._progress_callback(step, current, total)
            except Exception as e:
                logger.warning(f"Failed to report progress: {e}")
        
        if total > 0:
            progress_pct = (current / total) * 100
            logger.info(f"Progress: {step} - {current}/{total} ({progress_pct:.1f}%)")
            self._send_heartbeat("processing", progress_pct)
    
    def _check_timeout(self):
        """检查是否超时"""
        if self._start_time:
            elapsed = time.time() - self._start_time
            if elapsed > self.timeout:
                raise AnalysisTimeoutError(
                    f"Analysis timed out after {elapsed:.1f} seconds (limit: {self.timeout}s)"
                )
    
    def analyze_flight_log(self, 
                          file_path: str, 
                          flight_id: str = None) -> Dict[str, Any]:
        """
        分析飞行日志文件
        
        Args:
            file_path: 日志文件路径
            flight_id: 飞行ID，用于心跳跟踪
            
        Returns:
            完整分析结果
        """
        self._start_time = time.time()
        self._flight_id = flight_id
        
        logger.info("=" * 60)
        logger.info(f"Starting analysis for flight: {flight_id or 'unknown'}")
        logger.info(f"File: {file_path}")
        logger.info("=" * 60)
        
        mem_start = get_memory_usage_mb()
        logger.info(f"Memory at start: {mem_start:.1f}MB")
        
        try:
            self._setup_timeout_handler()
            self._send_heartbeat("parsing", 0.0)
            
            def parse_progress(processed, total):
                self._check_timeout()
                self._report_progress("parsing", processed, max(total, 1))
                self._check_timeout()
            
            df = parse_blackbox_log(file_path, progress_callback=parse_progress)
            
            if df.empty:
                raise ValueError(f"Failed to parse log file: {file_path}")
            
            logger.info(f"Parsed {len(df):,} data rows")
            mem_after_parse = get_memory_usage_mb()
            logger.info(f"Memory after parsing: {mem_after_parse:.1f}MB")
            
            self._check_timeout()
            self._send_heartbeat("extracting", 25.0)
            
            def extract_progress(step):
                self._check_timeout()
                logger.info(f"Extraction step: {step}")
            
            flight_data = extract_flight_data(df, progress_callback=extract_progress)
            
            del df
            gc.collect()
            mem_after_extract = get_memory_usage_mb()
            logger.info(f"Memory after extraction: {mem_after_extract:.1f}MB")
            
            self._check_timeout()
            self._send_heartbeat("cleaning", 40.0)
            
            def clean_progress(step):
                self._check_timeout()
                logger.info(f"Cleaning step: {step}")
            
            flight_data = clean_flight_data(flight_data, progress_callback=clean_progress)
            gc.collect()
            
            self._check_timeout()
            self._send_heartbeat("analyzing", 50.0)
            
            result = self._analyze_flight_data(flight_data)
            
            del flight_data
            gc.collect()
            
            mem_end = get_memory_usage_mb()
            elapsed = time.time() - self._start_time
            
            logger.info("=" * 60)
            logger.info(f"Analysis completed in {elapsed:.1f} seconds")
            logger.info(f"Memory at end: {mem_end:.1f}MB")
            logger.info(f"Peak memory usage: {max(mem_start, mem_after_parse, mem_after_extract, mem_end):.1f}MB")
            logger.info("=" * 60)
            
            self._send_heartbeat("completed", 100.0)
            
            return result
            
        except AnalysisTimeoutError as e:
            logger.error(f"Analysis timeout: {e}", exc_info=True)
            self._send_heartbeat("timeout", None)
            raise
        except MemoryError as e:
            logger.error(f"Memory error during analysis: {e}", exc_info=True)
            self._send_heartbeat("memory_error", None)
            raise
        except Exception as e:
            logger.error(f"Error during analysis: {e}", exc_info=True)
            self._send_heartbeat("failed", None)
            raise
        finally:
            self._clear_timeout_handler()
    
    def _analyze_flight_data(self, flight_data: Dict) -> Dict[str, Any]:
        """
        分析飞行数据
        
        Args:
            flight_data: 提取后的飞行数据
            
        Returns:
            分析结果
        """
        logger.info("Analyzing flight data...")
        
        accelerations = self._get_accelerations(flight_data)
        motor_thrusts = self._get_motor_thrusts(flight_data)
        
        self._check_timeout()
        self._report_progress("calculating_drag", 55, 100)
        
        cd, drag_curve = self.drag_analyzer.calculate_drag_coefficient(
            accelerations, motor_thrusts
        )
        
        logger.info(f"Drag coefficient: {cd:.4f}")
        
        roll_angles = flight_data.get('roll', np.array([0]))
        pitch_angles = flight_data.get('pitch', np.array([0]))
        time_data = flight_data.get('time', None)
        
        self._check_timeout()
        self._report_progress("analyzing_tilt", 65, 100)
        
        tilt_analysis = self.tilt_analyzer.analyze_tilt_trend(
            roll_angles, pitch_angles, time_data
        )
        
        logger.info(f"Tilt analysis complete. Max tilt: {tilt_analysis.get('max_tilt', 0):.1f}°")
        
        self._check_timeout()
        self._report_progress("calculating_critical_speed", 75, 100)
        
        critical_speed, wind_level, tilt_curve = self.tilt_analyzer.calculate_critical_wind_speed(
            cd=cd,
            tilt_analysis=tilt_analysis,
            drone_mass=self.drone_mass,
            wing_area=self.wing_area,
            arm_length=self.arm_length
        )
        
        logger.info(f"Critical wind speed: {critical_speed:.1f}m/s (Level {wind_level})")
        
        self._check_timeout()
        self._report_progress("spatial_analysis", 82, 100)
        
        spatial_analysis = self._analyze_spatial_data(flight_data, accelerations, motor_thrusts)
        
        self._check_timeout()
        self._report_progress("generating_curves", 90, 100)
        
        drag_curve_json = self._create_drag_curve_data(cd)
        tilt_trend_json = self._create_tilt_trend_data(tilt_curve)
        
        confidence = self._calculate_confidence(flight_data, tilt_analysis, cd, spatial_analysis)
        
        result = {
            'drag_coefficient': float(cd),
            'critical_wind_speed': float(critical_speed),
            'wind_level': int(wind_level),
            'tilt_analysis': tilt_analysis,
            'drag_curve_data': drag_curve_json,
            'tilt_trend_data': tilt_trend_json,
            'spatial_analysis': spatial_analysis,
            'confidence': float(confidence),
            'summary': self._generate_summary(cd, critical_speed, wind_level, tilt_analysis, spatial_analysis)
        }
        
        logger.info(f"Analysis confidence: {confidence:.2%}")
        self._report_progress("complete", 100, 100)
        
        return result
    
    def _analyze_spatial_data(self, flight_data: Dict, 
                               accelerations: np.ndarray, 
                               motor_thrusts: np.ndarray) -> Dict[str, Any]:
        """
        分析空间风阻数据，生成避险地图
        
        Args:
            flight_data: 飞行数据
            accelerations: 加速度数据
            motor_thrusts: 电机推力数据
            
        Returns:
            空间分析结果
        """
        has_gps = flight_data.get('has_gps', False)
        has_altitude = flight_data.get('has_altitude', False)
        
        result = {
            'has_gps': has_gps,
            'has_altitude': has_altitude,
            'altitude_bands': [],
            'danger_zones': [],
            'avoidance_map': None,
            'flight_path': []
        }
        
        if not (has_gps and has_altitude):
            logger.info("GPS or altitude data not available, skipping spatial analysis")
            result['warning'] = "缺少GPS或高度数据，无法进行空间风阻分析"
            return result
        
        latitudes = flight_data.get('latitude')
        longitudes = flight_data.get('longitude')
        altitudes = flight_data.get('altitude')
        timestamps = flight_data.get('time')
        
        min_length = min(len(accelerations), len(motor_thrusts), len(latitudes))
        
        if min_length < 100:
            logger.warning("Not enough data points for spatial analysis")
            result['warning'] = "数据点不足，无法进行空间分析"
            return result
        
        accelerations = accelerations[:min_length]
        motor_thrusts = motor_thrusts[:min_length]
        latitudes = latitudes[:min_length]
        longitudes = longitudes[:min_length]
        altitudes = altitudes[:min_length]
        if timestamps is not None and len(timestamps) >= min_length:
            timestamps = timestamps[:min_length]
        
        logger.info("Calculating local drag coefficients...")
        local_drags = self.spatial_analyzer.calculate_local_drag(accelerations, motor_thrusts)
        
        logger.info("Generating avoidance map...")
        avoidance_map = self.spatial_analyzer.generate_avoidance_map(
            latitudes, longitudes, altitudes, local_drags, timestamps
        )
        
        result['avoidance_map_json'] = self.spatial_analyzer.avoidance_map_to_json(avoidance_map)
        
        result['altitude_bands'] = [
            {
                'altitude_range': f"{band.altitude_min:.0f}-{band.altitude_max:.0f}m",
                'altitude_min': band.altitude_min,
                'altitude_max': band.altitude_max,
                'avg_cd': band.avg_drag_coefficient,
                'max_cd': band.max_drag_coefficient,
                'volatility': band.drag_volatility,
                'danger_level': band.danger_level.value,
                'flight_time': band.flight_time_seconds
            }
            for band in avoidance_map.altitude_bands
        ]
        
        result['danger_zones'] = [
            {
                'zone_id': zone.zone_id,
                'name': zone.name,
                'center': {'lat': zone.center_lat, 'lon': zone.center_lon, 'alt': zone.center_alt},
                'radius_meters': zone.radius_meters,
                'altitude_range': list(zone.altitude_range),
                'max_cd': zone.max_drag_coefficient,
                'avg_cd': zone.avg_drag_coefficient,
                'danger_level': zone.danger_level.value,
                'description': zone.description
            }
            for zone in avoidance_map.danger_zones
        ]
        
        result['flight_path'] = avoidance_map.flight_path
        result['bounds'] = avoidance_map.bounds
        result['center_point'] = avoidance_map.center_point
        
        logger.info(f"Spatial analysis complete: {len(avoidance_map.altitude_bands)} altitude bands, "
                   f"{len(avoidance_map.danger_zones)} danger zones")
        
        return result
    
    def _calculate_confidence(self, flight_data: Dict, tilt_analysis: Dict, cd: float,
                             spatial_analysis: Dict = None) -> float:
        """计算分析结果置信度"""
        score = 0.5
        
        data_quality = min(1.0, len(flight_data.get('roll', [])) / 10000)
        score += data_quality * 0.2
        
        if tilt_analysis.get('trend') == 'stable':
            score += 0.1
        elif tilt_analysis.get('trend') == 'moderate_risk':
            score += 0.05
        
        if 0.3 <= cd <= 1.0:
            score += 0.1
        
        if spatial_analysis and spatial_analysis.get('has_gps') and spatial_analysis.get('has_altitude'):
            score += 0.1
        
        return min(1.0, score)
    
    def _generate_summary(self, cd: float, critical_speed: float, 
                          wind_level: int, tilt_analysis: Dict,
                          spatial_analysis: Dict = None) -> str:
        """生成分析摘要"""
        risk_levels = ['无风险', '低风险', '中风险', '高风险', '极高风险']
        
        if wind_level <= 3:
            risk_idx = 0
        elif wind_level <= 5:
            risk_idx = 1
        elif wind_level <= 7:
            risk_idx = 2
        elif wind_level <= 9:
            risk_idx = 3
        else:
            risk_idx = 4
        
        summary = (
            f"风阻系数: {cd:.3f}, "
            f"临界侧翻风速: {critical_speed:.1f}m/s ({wind_level}级风), "
            f"侧翻风险等级: {risk_levels[risk_idx]}, "
            f"飞行稳定性: {tilt_analysis.get('trend', 'unknown')}"
        )
        
        if spatial_analysis and spatial_analysis.get('danger_zones'):
            zone_count = len(spatial_analysis['danger_zones'])
            extreme_zones = len([z for z in spatial_analysis['danger_zones'] 
                                if z['danger_level'] in ['extreme', 'dangerous']])
            summary += f", 检测到 {zone_count} 个危险区域(其中{extreme_zones}个高风险)"
        
        if spatial_analysis and spatial_analysis.get('altitude_bands'):
            dangerous_bands = len([b for b in spatial_analysis['altitude_bands'] 
                                  if b['danger_level'] in ['extreme', 'dangerous']])
            if dangerous_bands > 0:
                summary += f", {dangerous_bands}个高度层高风险"
        
        return summary
    
    def _get_accelerations(self, flight_data: Dict) -> np.ndarray:
        """获取总加速度，使用内存高效的计算"""
        acc_x = flight_data.get('acc_x', np.array([0], dtype=np.float32))
        acc_y = flight_data.get('acc_y', np.array([0], dtype=np.float32))
        acc_z = flight_data.get('acc_z', np.array([9.81], dtype=np.float32))
        
        if len(acc_x) == len(acc_y) == len(acc_z):
            total_acc = np.sqrt(
                np.square(acc_x, dtype=np.float32) + 
                np.square(acc_y, dtype=np.float32) + 
                np.square(acc_z, dtype=np.float32),
                dtype=np.float32
            )
        else:
            max_len = max(len(acc_x), len(acc_y), len(acc_z))
            total_acc = np.ones(max_len, dtype=np.float32) * 9.81
        
        return total_acc
    
    def _get_motor_thrusts(self, flight_data: Dict) -> np.ndarray:
        """估算电机总推力，内存高效版本"""
        motor_count = flight_data.get('motor_count', 4)
        max_thrust_per_motor = 5.0
        
        motor_cols = [k for k in flight_data.keys() if k.startswith('motor')]
        
        if motor_cols:
            motor_values = []
            expected_len = None
            for col in motor_cols:
                val = flight_data[col]
                if isinstance(val, np.ndarray):
                    if expected_len is None:
                        expected_len = len(val)
                    if len(val) == expected_len:
                        motor_values.append(val)
            
            if motor_values:
                try:
                    motor_stack = np.vstack(motor_values)
                    avg_motor = np.mean(motor_stack, axis=0, dtype=np.float32)
                    
                    max_val = np.max(avg_motor)
                    if max_val > 1000:
                        normalized = (avg_motor - 1000) / 1000
                    else:
                        normalized = avg_motor / 100
                    
                    total_thrust = normalized * len(motor_values) * max_thrust_per_motor
                    total_thrust = total_thrust.astype(np.float32)
                    
                    del motor_stack, avg_motor, normalized
                    gc.collect()
                except Exception as e:
                    logger.warning(f"Error calculating motor thrust: {e}")
                    total_thrust = np.ones(100, dtype=np.float32) * self.drone_mass * 9.81 * 1.2
            else:
                total_thrust = np.ones(100, dtype=np.float32) * self.drone_mass * 9.81 * 1.2
        else:
            total_thrust = np.ones(100, dtype=np.float32) * self.drone_mass * 9.81 * 1.2
        
        return total_thrust
    
    def _create_drag_curve_data(self, cd: float) -> str:
        """创建风阻曲线JSON数据"""
        wind_speeds = np.linspace(0, 30, 50, dtype=np.float32)
        drag_forces = 0.5 * 1.225 * self.wing_area * cd * np.square(wind_speeds, dtype=np.float32)
        
        curve_data = [
            {'wind_speed': float(v), 'drag_force': float(f)}
            for v, f in zip(wind_speeds, drag_forces)
        ]
        
        del wind_speeds, drag_forces
        return json.dumps(curve_data)
    
    def _create_tilt_trend_data(self, tilt_curve: np.ndarray) -> str:
        """创建倾斜趋势JSON数据"""
        wind_speeds = np.linspace(0, 30, len(tilt_curve), dtype=np.float32)
        
        curve_data = [
            {'wind_speed': float(v), 'tilt_angle': float(t)}
            for v, t in zip(wind_speeds, tilt_curve)
        ]
        
        del wind_speeds
        return json.dumps(curve_data)
