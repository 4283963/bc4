package storage

import (
	"fmt"
	"os"
	"path/filepath"

	"gorm.io/driver/sqlite"
	"gorm.io/gorm"
)

var DB *gorm.DB

func InitDB() error {
	dbPath := filepath.Join("..", "database", "drone_analysis.db")
	os.MkdirAll(filepath.Dir(dbPath), 0755)

	var err error
	DB, err = gorm.Open(sqlite.Open(dbPath), &gorm.Config{})
	if err != nil {
		return fmt.Errorf("failed to open database: %w", err)
	}

	err = DB.AutoMigrate(&FlightLog{}, &AnalysisResult{})
	if err != nil {
		return fmt.Errorf("failed to migrate database: %w", err)
	}

	return nil
}

func SaveFlightLog(log *FlightLog) error {
	return DB.Create(log).Error
}

func GetFlightLog(flightID string) (*FlightLog, error) {
	var log FlightLog
	err := DB.Where("flight_id = ?", flightID).First(&log).Error
	if err != nil {
		return nil, err
	}
	return &log, nil
}

func UpdateFlightLogStatus(flightID, status string) error {
	return DB.Model(&FlightLog{}).Where("flight_id = ?", flightID).Update("status", status).Error
}

func SaveAnalysisResult(result *AnalysisResult) error {
	return DB.Create(result).Error
}

func GetAnalysisResult(flightID string) (*AnalysisResult, error) {
	var result AnalysisResult
	err := DB.Where("flight_id = ?", flightID).First(&result).Error
	if err != nil {
		return nil, err
	}
	return &result, nil
}
