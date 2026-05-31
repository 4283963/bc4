package storage

import (
	"time"
)

type FlightLog struct {
	ID            uint      `gorm:"primaryKey" json:"id"`
	FlightID      string    `gorm:"uniqueIndex;size:36" json:"flight_id"`
	FileName      string    `json:"file_name"`
	FileSize      int64     `json:"file_size"`
	FilePath      string    `json:"file_path"`
	DroneID       string    `json:"drone_id"`
	UploadedAt    time.Time `json:"uploaded_at"`
	Status        string    `gorm:"index" json:"status"`
	ProcessedAt   time.Time `json:"processed_at,omitempty"`
	Progress      float64   `json:"progress"`
	ErrorMessage  string    `gorm:"type:text" json:"error_message,omitempty"`
	LastHeartbeat time.Time `json:"last_heartbeat,omitempty"`
}

type AnalysisResult struct {
	ID               uint      `gorm:"primaryKey" json:"id"`
	FlightID         string    `gorm:"uniqueIndex;size:36" json:"flight_id"`
	DragCoefficient  float64   `json:"drag_coefficient"`
	CriticalWindSpeed float64  `json:"critical_wind_speed"`
	WindLevel        int       `json:"wind_level"`
	TiltTrendData    string    `gorm:"type:text" json:"tilt_trend_data"`
	DragCurveData    string    `gorm:"type:text" json:"drag_curve_data"`
	AnalyzedAt       time.Time `json:"analyzed_at"`
	Confidence       float64   `json:"confidence"`
	HasSpatialData   bool      `json:"has_spatial_data"`
	AltitudeBands    string    `gorm:"type:text" json:"altitude_bands,omitempty"`
	DangerZones      string    `gorm:"type:text" json:"danger_zones,omitempty"`
	AvoidanceMap     string    `gorm:"type:text" json:"avoidance_map,omitempty"`
	FlightPath       string    `gorm:"type:text" json:"flight_path,omitempty"`
	SpatialBounds    string    `gorm:"type:text" json:"spatial_bounds,omitempty"`
	CenterPoint      string    `gorm:"type:text" json:"center_point,omitempty"`
}
