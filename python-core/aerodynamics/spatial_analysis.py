import numpy as np
import logging
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field
from enum import Enum
import json

logger = logging.getLogger('spatial_analysis')


class DangerLevel(Enum):
    SAFE = "safe"
    CAUTION = "caution"
    WARNING = "warning"
    DANGEROUS = "dangerous"
    EXTREME = "extreme"


@dataclass
class SpatialPoint:
    latitude: float
    longitude: float
    altitude: float
    timestamp: float
    drag_coefficient: float
    wind_speed_estimate: float
    danger_level: DangerLevel
    tilt_angle: float


@dataclass
class DangerZone:
    zone_id: str
    name: str
    center_lat: float
    center_lon: float
    center_alt: float
    radius_meters: float
    altitude_range: Tuple[float, float]
    max_drag_coefficient: float
    avg_drag_coefficient: float
    danger_level: DangerLevel
    point_count: int
    description: str = ""


@dataclass
class AltitudeBand:
    altitude_min: float
    altitude_max: float
    avg_drag_coefficient: float
    max_drag_coefficient: float
    min_drag_coefficient: float
    drag_volatility: float
    danger_level: DangerLevel
    flight_time_seconds: float
    point_count: int


@dataclass
class AvoidanceMap:
    bounds: Dict[str, float]
    center_point: Dict[str, float]
    altitude_bands: List[AltitudeBand]
    danger_zones: List[DangerZone]
    flight_path: List[Dict]
    grid_resolution: int = 50
    altitude_resolution: int = 10


class SpatialDragAnalyzer:
    """
    空间风阻分析器
    
    分析飞行轨迹中的空间风阻变化，识别危险区域和高度层
    """
    
    def __init__(self, 
                 window_size: int = 50,
                 drag_spike_threshold: float = 1.5,
                 altitude_bin_size: float = 10.0,
                 grid_cell_size: float = 25.0):
        """
        初始化空间分析器
        
        Args:
            window_size: 滑动窗口大小用于计算局部风阻
            drag_spike_threshold: 风阻突变阈值(倍数)
            altitude_bin_size: 高度层划分大小(米)
            grid_cell_size: 危险区域网格大小(米)
        """
        self.window_size = window_size
        self.drag_spike_threshold = drag_spike_threshold
        self.altitude_bin_size = altitude_bin_size
        self.grid_cell_size = grid_cell_size
        self.air_density = 1.225
    
    def calculate_local_drag(self, 
                            accelerations: np.ndarray,
                            motor_thrusts: np.ndarray,
                            window_size: int = None) -> np.ndarray:
        """
        计算局部风阻系数序列
        
        使用滑动窗口计算每个时间点的局部风阻系数
        """
        if window_size is None:
            window_size = self.window_size
        
        n_points = len(accelerations)
        local_drags = np.zeros(n_points, dtype=np.float32)
        
        half_window = window_size // 2
        
        for i in range(n_points):
            start_idx = max(0, i - half_window)
            end_idx = min(n_points, i + half_window)
            
            window_acc = accelerations[start_idx:end_idx]
            window_thrust = motor_thrusts[start_idx:end_idx]
            
            if len(window_acc) > 10:
                velocity = np.cumsum(window_acc) * (1/50)
                velocity = np.abs(velocity)
                
                net_force = window_acc * 1.5
                drag_force = window_thrust - net_force - 1.5 * 9.81
                
                valid_mask = (velocity > 0.5) & (drag_force > 0)
                if np.sum(valid_mask) > 5:
                    v_valid = velocity[valid_mask]
                    f_valid = drag_force[valid_mask]
                    
                    cd_values = (2 * f_valid) / (1.225 * 0.04 * np.square(v_valid))
                    cd_values = np.clip(cd_values, 0.1, 2.0)
                    local_drags[i] = np.median(cd_values)
                else:
                    local_drags[i] = 0.5
            else:
                local_drags[i] = 0.5
        
        return local_drags
    
    def detect_drag_spikes(self, local_drags: np.ndarray) -> List[int]:
        """
        检测风阻突变点
        
        返回风阻突变的索引列表
        """
        spike_indices = []
        
        baseline = np.median(local_drags)
        threshold = baseline * self.drag_spike_threshold
        
        for i in range(1, len(local_drags) - 1):
            if (local_drags[i] > threshold and 
                local_drags[i] > local_drags[i-1] * 1.2 and
                local_drags[i] > local_drags[i+1] * 1.1):
                spike_indices.append(i)
        
        logger.info(f"Detected {len(spike_indices)} drag spike points")
        return spike_indices
    
    def analyze_altitude_bands(self, 
                               altitudes: np.ndarray,
                               local_drags: np.ndarray,
                               timestamps: np.ndarray = None) -> List[AltitudeBand]:
        """
        分析不同高度层的风阻特性
        
        Args:
            altitudes: 高度数据(米)
            local_drags: 局部风阻系数
            timestamps: 时间戳
            
        Returns:
            各高度层分析结果列表
        """
        if len(altitudes) == 0:
            return []
        
        min_alt = np.floor(np.min(altitudes) / self.altitude_bin_size) * self.altitude_bin_size
        max_alt = np.ceil(np.max(altitudes) / self.altitude_bin_size) * self.altitude_bin_size
        
        altitude_bands = []
        
        current_alt = min_alt
        while current_alt < max_alt:
            band_min = current_alt
            band_max = current_alt + self.altitude_bin_size
            
            mask = (altitudes >= band_min) & (altitudes < band_max)
            band_drags = local_drags[mask]
            
            if len(band_drags) > 10:
                avg_cd = float(np.mean(band_drags))
                max_cd = float(np.max(band_drags))
                min_cd = float(np.min(band_drags))
                volatility = float(np.std(band_drags) / avg_cd) if avg_cd > 0 else 0
                
                if max_cd > 1.5 or volatility > 0.5:
                    danger = DangerLevel.EXTREME
                elif max_cd > 1.2 or volatility > 0.3:
                    danger = DangerLevel.DANGEROUS
                elif max_cd > 0.9 or volatility > 0.2:
                    danger = DangerLevel.WARNING
                elif max_cd > 0.7 or volatility > 0.1:
                    danger = DangerLevel.CAUTION
                else:
                    danger = DangerLevel.SAFE
                
                flight_time = len(band_drags) * 0.02
                
                band = AltitudeBand(
                    altitude_min=float(band_min),
                    altitude_max=float(band_max),
                    avg_drag_coefficient=avg_cd,
                    max_drag_coefficient=max_cd,
                    min_drag_coefficient=min_cd,
                    drag_volatility=volatility,
                    danger_level=danger,
                    flight_time_seconds=float(flight_time),
                    point_count=int(len(band_drags))
                )
                altitude_bands.append(band)
            
            current_alt += self.altitude_bin_size
        
        logger.info(f"Analyzed {len(altitude_bands)} altitude bands")
        return altitude_bands
    
    def detect_danger_zones(self,
                           latitudes: np.ndarray,
                           longitudes: np.ndarray,
                           altitudes: np.ndarray,
                           local_drags: np.ndarray,
                           tilt_angles: np.ndarray = None) -> List[DangerZone]:
        """
        检测危险空间区域
        
        使用网格聚类方法识别风阻异常的空间区域
        """
        if len(latitudes) == 0 or len(longitudes) == 0:
            return []
        
        danger_zones = []
        
        spike_indices = self.detect_drag_spikes(local_drags)
        
        if len(spike_indices) < 3:
            logger.warning("Not enough drag spikes detected for zone analysis")
            return danger_zones
        
        spike_lats = latitudes[spike_indices]
        spike_lons = longitudes[spike_indices]
        spike_alts = altitudes[spike_indices]
        spike_drags = local_drags[spike_indices]
        
        grid_cells = {}
        
        for i, (lat, lon, alt, cd) in enumerate(zip(spike_lats, spike_lons, spike_alts, spike_drags)):
            cell_key = (
                int(lat * 10000 // self.grid_cell_size),
                int(lon * 10000 // self.grid_cell_size),
                int(alt // self.altitude_bin_size)
            )
            
            if cell_key not in grid_cells:
                grid_cells[cell_key] = {
                    'lats': [], 'lons': [], 'alts': [], 'cds': []
                }
            grid_cells[cell_key]['lats'].append(lat)
            grid_cells[cell_key]['lons'].append(lon)
            grid_cells[cell_key]['alts'].append(alt)
            grid_cells[cell_key]['cds'].append(cd)
        
        zone_id = 0
        for cell_key, data in grid_cells.items():
            if len(data['lats']) >= 3:
                center_lat = np.mean(data['lats'])
                center_lon = np.mean(data['lons'])
                center_alt = np.mean(data['alts'])
                max_cd = np.max(data['cds'])
                avg_cd = np.mean(data['cds'])
                
                lat_range = np.max(data['lats']) - np.min(data['lats'])
                lon_range = np.max(data['lons']) - np.min(data['lons'])
                radius = max(lat_range, lon_range) * 111000 / 2
                
                alt_min = np.min(data['alts'])
                alt_max = np.max(data['alts'])
                
                if max_cd > 1.5:
                    danger = DangerLevel.EXTREME
                    desc = "极端危险 - 强风切变区域"
                elif max_cd > 1.2:
                    danger = DangerLevel.DANGEROUS
                    desc = "危险 - 高风阻区域"
                elif max_cd > 0.9:
                    danger = DangerLevel.WARNING
                    desc = "警告 - 注意风阻变化"
                else:
                    danger = DangerLevel.CAUTION
                    desc = "注意 - 轻度风阻异常"
                
                zone = DangerZone(
                    zone_id=f"ZONE_{zone_id:03d}",
                    name=f"危险区域 {zone_id + 1}",
                    center_lat=float(center_lat),
                    center_lon=float(center_lon),
                    center_alt=float(center_alt),
                    radius_meters=float(max(radius, 25)),
                    altitude_range=(float(alt_min), float(alt_max)),
                    max_drag_coefficient=float(max_cd),
                    avg_drag_coefficient=float(avg_cd),
                    danger_level=danger,
                    point_count=len(data['lats']),
                    description=desc
                )
                danger_zones.append(zone)
                zone_id += 1
        
        danger_zones.sort(key=lambda z: z.max_drag_coefficient, reverse=True)
        logger.info(f"Detected {len(danger_zones)} danger zones")
        return danger_zones
    
    def generate_avoidance_map(self,
                                latitudes: np.ndarray,
                                longitudes: np.ndarray,
                                altitudes: np.ndarray,
                                local_drags: np.ndarray,
                                timestamps: np.ndarray = None) -> AvoidanceMap:
        """
        生成立体防撞避险地图
        
        Args:
            latitudes: 纬度序列
            longitudes: 经度序列  
            altitudes: 高度序列
            local_drags: 局部风阻系数
            timestamps: 时间戳
            
        Returns:
            完整的避险地图对象
        """
        logger.info("Generating 3D avoidance map...")
        
        altitude_bands = self.analyze_altitude_bands(altitudes, local_drags, timestamps)
        danger_zones = self.detect_danger_zones(latitudes, longitudes, altitudes, local_drags)
        
        min_lat, max_lat = np.min(latitudes), np.max(latitudes)
        min_lon, max_lon = np.min(longitudes), np.max(longitudes)
        min_alt, max_alt = np.min(altitudes), np.max(altitudes)
        
        center_lat = (min_lat + max_lat) / 2
        center_lon = (min_lon + max_lon) / 2
        center_alt = (min_alt + max_alt) / 2
        
        flight_path = []
        sample_rate = max(1, len(latitudes) // 200)
        
        for i in range(0, len(latitudes), sample_rate):
            point = {
                'lat': float(latitudes[i]),
                'lon': float(longitudes[i]),
                'alt': float(altitudes[i]),
                'cd': float(local_drags[i])
            }
            flight_path.append(point)
        
        avoidance_map = AvoidanceMap(
            bounds={
                'min_lat': float(min_lat), 'max_lat': float(max_lat),
                'min_lon': float(min_lon), 'max_lon': float(max_lon),
                'min_alt': float(min_alt), 'max_alt': float(max_alt)
            },
            center_point={
                'lat': float(center_lat),
                'lon': float(center_lon),
                'alt': float(center_alt)
            },
            altitude_bands=altitude_bands,
            danger_zones=danger_zones,
            flight_path=flight_path
        )
        
        logger.info(f"Avoidance map generated with {len(flight_path)} path points")
        return avoidance_map
    
    def avoidance_map_to_json(self, avoidance_map: AvoidanceMap) -> str:
        """将避险地图转换为JSON字符串"""
        data = {
            'bounds': avoidance_map.bounds,
            'center_point': avoidance_map.center_point,
            'altitude_bands': [
                {
                    'altitude_min': band.altitude_min,
                    'altitude_max': band.altitude_max,
                    'avg_drag_coefficient': band.avg_drag_coefficient,
                    'max_drag_coefficient': band.max_drag_coefficient,
                    'drag_volatility': band.drag_volatility,
                    'danger_level': band.danger_level.value,
                    'flight_time_seconds': band.flight_time_seconds,
                    'point_count': band.point_count
                }
                for band in avoidance_map.altitude_bands
            ],
            'danger_zones': [
                {
                    'zone_id': zone.zone_id,
                    'name': zone.name,
                    'center_lat': zone.center_lat,
                    'center_lon': zone.center_lon,
                    'center_alt': zone.center_alt,
                    'radius_meters': zone.radius_meters,
                    'altitude_range': list(zone.altitude_range),
                    'max_drag_coefficient': zone.max_drag_coefficient,
                    'avg_drag_coefficient': zone.avg_drag_coefficient,
                    'danger_level': zone.danger_level.value,
                    'point_count': zone.point_count,
                    'description': zone.description
                }
                for zone in avoidance_map.danger_zones
            ],
            'flight_path': avoidance_map.flight_path,
            'grid_resolution': avoidance_map.grid_resolution,
            'altitude_resolution': avoidance_map.altitude_resolution
        }
        
        return json.dumps(data, ensure_ascii=False)
