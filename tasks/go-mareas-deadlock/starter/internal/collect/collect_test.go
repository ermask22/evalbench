package collect

import (
	"context"
	"testing"
	"time"

	"mareas/internal/tide"
)

type memorySource map[string][]tide.Reading

func (m memorySource) Readings(ctx context.Context, station string) ([]tide.Reading, error) {
	return m[station], ctx.Err()
}

func TestCollectSummarizesEveryStation(t *testing.T) {
	at := func(hour, level int) tide.Reading {
		return tide.Reading{At: time.Date(2024, 3, 11, hour, 0, 0, 0, time.UTC), LevelCm: level}
	}
	src := memorySource{
		"VIGO":    {at(0, 212), at(6, 98), at(12, 301)},
		"CADIZ":   {at(0, 180), at(6, 320)},
		"BILBAO":  {at(0, 400)},
		"ALMERIA": {at(0, 50), at(6, 61)},
	}
	summaries, err := Collect(context.Background(), src, []string{"VIGO", "CADIZ", "BILBAO", "ALMERIA"}, 2)
	if err != nil {
		t.Fatal(err)
	}
	var stations []string
	for _, summary := range summaries {
		stations = append(stations, summary.Station)
	}
	if len(stations) != 4 || stations[0] != "ALMERIA" || stations[3] != "VIGO" {
		t.Fatalf("unexpected stations %v", stations)
	}
	if summaries[3].RangeCm() != 203 {
		t.Fatalf("unexpected VIGO summary %+v", summaries[3])
	}
}

func TestCollectNeedsAWorker(t *testing.T) {
	if _, err := Collect(context.Background(), memorySource{}, []string{"VIGO"}, 0); err == nil {
		t.Fatal("expected an error for zero workers")
	}
}

func TestDirSource(t *testing.T) {
	src := DirSource{Dir: "../../data"}
	stations, err := src.Stations()
	if err != nil {
		t.Fatal(err)
	}
	if len(stations) == 0 || stations[0] != "ALGECIRAS" {
		t.Fatalf("unexpected stations %v", stations)
	}
	readings, err := src.Readings(context.Background(), "VIGO")
	if err != nil || len(readings) != 25 {
		t.Fatalf("VIGO: %d readings, error %v", len(readings), err)
	}
}
