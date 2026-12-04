package collect

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"mareas/internal/tide"
)

// DirSource reads each station's readings from <Dir>/<STATION>.csv.
type DirSource struct {
	Dir string
}

// Stations lists the stations that have a readings file, sorted.
func (d DirSource) Stations() ([]string, error) {
	entries, err := os.ReadDir(d.Dir)
	if err != nil {
		return nil, err
	}
	var stations []string
	for _, entry := range entries {
		if name, ok := strings.CutSuffix(entry.Name(), ".csv"); ok && !entry.IsDir() {
			stations = append(stations, name)
		}
	}
	sort.Strings(stations)
	return stations, nil
}

// Readings parses the station's file.
func (d DirSource) Readings(ctx context.Context, station string) ([]tide.Reading, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	file, err := os.Open(filepath.Join(d.Dir, station+".csv"))
	if err != nil {
		return nil, err
	}
	defer file.Close()
	readings, err := tide.ParseReadings(file)
	if err != nil {
		return nil, fmt.Errorf("%s.csv: %w", station, err)
	}
	return readings, nil
}
