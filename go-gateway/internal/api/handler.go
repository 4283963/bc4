package api

import (
	"io"
	"net/http"
	"os"
	"path/filepath"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/google/uuid"

	"drone-analysis/gateway/internal/queue"
	"drone-analysis/gateway/internal/storage"
)

type UploadResponse struct {
	FlightID string `json:"flight_id"`
	Status   string `json:"status"`
	Message  string `json:"message"`
}

type AnalysisResponse struct {
	FlightID          string  `json:"flight_id"`
	DragCoefficient   float64 `json:"drag_coefficient"`
	CriticalWindSpeed float64 `json:"critical_wind_speed"`
	WindLevel         int     `json:"wind_level"`
	Status            string  `json:"status"`
}

type StatusResponse struct {
	FlightID     string  `json:"flight_id"`
	Status       string  `json:"status"`
	Progress     float64 `json:"progress"`
	ErrorMessage string  `json:"error_message,omitempty"`
	LastHeartbeat string `json:"last_heartbeat,omitempty"`
	ProcessedAt  string  `json:"processed_at,omitempty"`
}

func UploadFlightLog(c *gin.Context) {
	file, header, err := c.Request.FormFile("logfile")
	if err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "Failed to get file: " + err.Error()})
		return
	}
	defer file.Close()

	droneID := c.PostForm("drone_id")
	if droneID == "" {
		droneID = "unknown"
	}

	flightID := uuid.New().String()
	fileName := flightID + "_" + header.Filename
	rawDataDir := filepath.Join("..", "data", "raw")
	os.MkdirAll(rawDataDir, 0755)
	filePath := filepath.Join(rawDataDir, fileName)

	dst, err := os.Create(filePath)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "Failed to create file: " + err.Error()})
		return
	}
	defer dst.Close()

	_, err = io.Copy(dst, file)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "Failed to save file: " + err.Error()})
		return
	}

	flightLog := &storage.FlightLog{
		FlightID:   flightID,
		FileName:   fileName,
		FileSize:   header.Size,
		FilePath:   filePath,
		DroneID:    droneID,
		UploadedAt: time.Now(),
		Status:     "uploaded",
	}

	if err := storage.SaveFlightLog(flightLog); err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "Failed to save log metadata: " + err.Error()})
		return
	}

	event := &queue.FlightUploadedEvent{
		FlightID: flightID,
		FilePath: filePath,
		DroneID:  droneID,
	}
	if err := queue.PublishFlightUploaded(event); err != nil {
		storage.UpdateFlightLogStatus(flightID, "queue_failed")
	} else {
		storage.UpdateFlightLogStatus(flightID, "queued")
	}

	c.JSON(http.StatusOK, UploadResponse{
		FlightID: flightID,
		Status:   "success",
		Message:  "File uploaded successfully, analysis in progress",
	})
}

func GetAnalysisStatus(c *gin.Context) {
	flightID := c.Param("flight_id")

	result, err := storage.GetAnalysisResult(flightID)
	if err == nil {
		c.JSON(http.StatusOK, AnalysisResponse{
			FlightID:          result.FlightID,
			DragCoefficient:   result.DragCoefficient,
			CriticalWindSpeed: result.CriticalWindSpeed,
			WindLevel:         result.WindLevel,
			Status:            "completed",
		})
		return
	}

	log, err := storage.GetFlightLog(flightID)
	if err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": "Flight not found"})
		return
	}

	response := StatusResponse{
		FlightID: flightID,
		Status:   log.Status,
		Progress: log.Progress,
	}

	if log.ErrorMessage != "" {
		response.ErrorMessage = log.ErrorMessage
	}

	if !log.LastHeartbeat.IsZero() {
		response.LastHeartbeat = log.LastHeartbeat.Format(time.RFC3339)
	}

	if !log.ProcessedAt.IsZero() {
		response.ProcessedAt = log.ProcessedAt.Format(time.RFC3339)
	}

	c.JSON(http.StatusOK, response)
}

func RetryAnalysis(c *gin.Context) {
	flightID := c.Param("flight_id")

	log, err := storage.GetFlightLog(flightID)
	if err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": "Flight not found"})
		return
	}

	log.Status = "queued"
	log.Progress = 0
	log.ErrorMessage = ""
	log.ProcessedAt = time.Time{}

	if err := storage.DB.Save(log).Error; err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "Failed to update status"})
		return
	}

	c.JSON(http.StatusOK, gin.H{
		"flight_id": flightID,
		"status":    "queued",
		"message":   "Analysis retry scheduled",
	})
}

func CleanupStuckTasks(c *gin.Context) {
	threshold := time.Now().Add(-30 * time.Minute)

	var stuckTasks []storage.FlightLog
	if err := storage.DB.Where("status IN ? AND last_heartbeat < ?",
		[]string{"processing", "queued"}, threshold).
		Find(&stuckTasks).Error; err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": err.Error()})
		return
	}

	for i := range stuckTasks {
		stuckTasks[i].Status = "failed"
		stuckTasks[i].ErrorMessage = "Task timed out - no heartbeat for 30 minutes"
		stuckTasks[i].ProcessedAt = time.Now()
		storage.DB.Save(&stuckTasks[i])
	}

	c.JSON(http.StatusOK, gin.H{
		"cleaned_count": len(stuckTasks),
		"message":       "Stuck tasks cleaned up",
	})
}

func GetAnalysisResult(c *gin.Context) {
	flightID := c.Param("flight_id")

	result, err := storage.GetAnalysisResult(flightID)
	if err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": "Analysis result not found"})
		return
	}

	c.JSON(http.StatusOK, result)
}
