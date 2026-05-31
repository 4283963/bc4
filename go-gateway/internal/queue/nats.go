package queue

import (
	"encoding/json"
	"fmt"

	"github.com/nats-io/nats.go"
)

const (
	SubjectFlightUploaded = "flight.uploaded"
	SubjectAnalysisDone   = "flight.analyzed"
)

type FlightUploadedEvent struct {
	FlightID string `json:"flight_id"`
	FilePath string `json:"file_path"`
	DroneID  string `json:"drone_id"`
}

type AnalysisCompleteEvent struct {
	FlightID         string  `json:"flight_id"`
	DragCoefficient  float64 `json:"drag_coefficient"`
	CriticalWindSpeed float64 `json:"critical_wind_speed"`
	WindLevel        int     `json:"wind_level"`
	Success          bool    `json:"success"`
	Error            string  `json:"error,omitempty"`
}

var nc *nats.Conn

func InitNATS(url string) error {
	var err error
	nc, err = nats.Connect(url)
	if err != nil {
		return fmt.Errorf("failed to connect to NATS: %w", err)
	}
	return nil
}

func CloseNATS() {
	if nc != nil {
		nc.Close()
	}
}

func PublishFlightUploaded(event *FlightUploadedEvent) error {
	if nc == nil {
		return fmt.Errorf("NATS connection not initialized")
	}

	data, err := json.Marshal(event)
	if err != nil {
		return fmt.Errorf("failed to marshal event: %w", err)
	}

	return nc.Publish(SubjectFlightUploaded, data)
}

func SubscribeAnalysisComplete(handler func(*AnalysisCompleteEvent)) error {
	if nc == nil {
		return fmt.Errorf("NATS connection not initialized")
	}

	_, err := nc.Subscribe(SubjectAnalysisDone, func(msg *nats.Msg) {
		var event AnalysisCompleteEvent
		if err := json.Unmarshal(msg.Data, &event); err != nil {
			return
		}
		handler(&event)
	})

	return err
}
