package collect

import (
	"context"
	"testing"
	"time"

	"tides/internal/tide"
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
		"TERNMOUTH": {at(0, 212), at(6, 98), at(12, 301)},
		"ELDERBY":   {at(0, 180), at(6, 320)},
		"CRAGHOLM":  {at(0, 400)},
		"BRACKNESS": {at(0, 50), at(6, 61)},
	}
	summaries, err := Collect(context.Background(), src, []string{"TERNMOUTH", "ELDERBY", "CRAGHOLM", "BRACKNESS"}, 2)
	if err != nil {
		t.Fatal(err)
	}
	var stations []string
	for _, summary := range summaries {
		stations = append(stations, summary.Station)
	}
	if len(stations) != 4 || stations[0] != "BRACKNESS" || stations[3] != "TERNMOUTH" {
		t.Fatalf("unexpected stations %v", stations)
	}
	if summaries[3].RangeCm() != 203 {
		t.Fatalf("unexpected TERNMOUTH summary %+v", summaries[3])
	}
}

func TestCollectNeedsAWorker(t *testing.T) {
	if _, err := Collect(context.Background(), memorySource{}, []string{"TERNMOUTH"}, 0); err == nil {
		t.Fatal("expected an error for zero workers")
	}
}

func TestDirSource(t *testing.T) {
	src := DirSource{Dir: "../../data"}
	stations, err := src.Stations()
	if err != nil {
		t.Fatal(err)
	}
	if len(stations) == 0 || stations[0] != "ASHMOUTH" {
		t.Fatalf("unexpected stations %v", stations)
	}
	readings, err := src.Readings(context.Background(), "TERNMOUTH")
	if err != nil || len(readings) != 25 {
		t.Fatalf("TERNMOUTH: %d readings, error %v", len(readings), err)
	}
}
