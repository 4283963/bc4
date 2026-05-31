package main

import (
	"log"
	"time"

	"github.com/gin-gonic/gin"

	"drone-analysis/gateway/internal/api"
	"drone-analysis/gateway/internal/queue"
	"drone-analysis/gateway/internal/storage"
)

func main() {
	if err := storage.InitDB(); err != nil {
		log.Fatalf("Failed to initialize database: %v", err)
	}
	log.Println("Database initialized")

	if err := queue.InitNATS("nats://localhost:4222"); err != nil {
		log.Printf("Warning: Failed to connect to NATS: %v", err)
		log.Println("Continuing without message queue...")
	} else {
		defer queue.CloseNATS()
		log.Println("NATS connected")
	}

	queue.SubscribeAnalysisComplete(func(event *queue.AnalysisCompleteEvent) {
		log.Printf("Received analysis complete for flight %s", event.FlightID)

		if event.Success {
			storage.UpdateFlightLogStatus(event.FlightID, "completed")
		} else {
			storage.UpdateFlightLogStatus(event.FlightID, "failed")
		}
	})

	r := gin.Default()

	r.Use(func(c *gin.Context) {
		c.Writer.Header().Set("Access-Control-Allow-Origin", "*")
		c.Writer.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
		c.Writer.Header().Set("Access-Control-Allow-Headers", "Content-Type")
		if c.Request.Method == "OPTIONS" {
			c.AbortWithStatus(204)
			return
		}
		c.Next()
	})

	r.POST("/api/upload", api.UploadFlightLog)
	r.GET("/api/status/:flight_id", api.GetAnalysisStatus)
	r.GET("/api/result/:flight_id", api.GetAnalysisResult)
	r.POST("/api/retry/:flight_id", api.RetryAnalysis)
	r.POST("/api/cleanup", api.CleanupStuckTasks)

	r.GET("/api/health", func(c *gin.Context) {
		c.JSON(200, gin.H{
			"status": "ok",
			"time":   time.Now().Format(time.RFC3339),
		})
	})

	log.Println("Server starting on :8080")
	if err := r.Run(":8080"); err != nil {
		log.Fatalf("Failed to start server: %v", err)
	}
}
