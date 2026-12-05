// Package tide parses tide gauge readings and summarizes one station's day.
package tide

import (
	"bufio"
	"fmt"
	"io"
	"strconv"
	"strings"
	"time"
)

// Header is the first line of every readings file.
const Header = "time,level_cm"

// Reading is one water level measurement.
type Reading struct {
	At      time.Time
	LevelCm int
}

// ParseReadings reads a readings file: the header, then one "time,level_cm" line per
// reading with an RFC 3339 time. Blank lines are skipped.
func ParseReadings(r io.Reader) ([]Reading, error) {
	scanner := bufio.NewScanner(r)
	var readings []Reading
	line := 0
	for scanner.Scan() {
		line++
		text := strings.TrimSpace(scanner.Text())
		if line == 1 {
			if text != Header {
				return nil, fmt.Errorf("line 1: expected header %q, found %q", Header, text)
			}
			continue
		}
		if text == "" {
			continue
		}
		timeText, levelText, ok := strings.Cut(text, ",")
		if !ok {
			return nil, fmt.Errorf("line %d: expected time,level_cm", line)
		}
		at, err := time.Parse(time.RFC3339, timeText)
		if err != nil {
			return nil, fmt.Errorf("line %d: %w", line, err)
		}
		level, err := strconv.Atoi(levelText)
		if err != nil {
			return nil, fmt.Errorf("line %d: %w", line, err)
		}
		readings = append(readings, Reading{At: at.UTC(), LevelCm: level})
	}
	if err := scanner.Err(); err != nil {
		return nil, err
	}
	return readings, nil
}

// Summary is one station's day: high and low water and the mean level.
type Summary struct {
	Station  string
	Readings int
	High     Reading
	Low      Reading
	MeanCm   float64
}

// Summarize finds the highest and lowest readings (the earliest one on a tie).
func Summarize(station string, readings []Reading) Summary {
	summary := Summary{Station: station, Readings: len(readings)}
	if len(readings) == 0 {
		return summary
	}
	summary.High, summary.Low = readings[0], readings[0]
	total := 0
	for _, reading := range readings {
		if reading.LevelCm > summary.High.LevelCm {
			summary.High = reading
		}
		if reading.LevelCm < summary.Low.LevelCm {
			summary.Low = reading
		}
		total += reading.LevelCm
	}
	summary.MeanCm = float64(total) / float64(len(readings))
	return summary
}

// RangeCm is the difference between high and low water.
func (s Summary) RangeCm() int {
	return s.High.LevelCm - s.Low.LevelCm
}
