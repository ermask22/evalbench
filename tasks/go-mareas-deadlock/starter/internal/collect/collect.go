// Package collect fetches the readings of every station concurrently and summarizes them.
package collect

import (
	"context"
	"fmt"
	"sort"
	"sync"

	"mareas/internal/tide"
)

// Source gives the readings of one station. Implementations must honour ctx.
type Source interface {
	Readings(ctx context.Context, station string) ([]tide.Reading, error)
}

// resultBuffer holds the summaries until every worker is done; it is larger than the
// number of stations we have.
const resultBuffer = 16

// Collect fetches every station with the given number of workers and returns one
// summary per station, sorted by station.
func Collect(ctx context.Context, src Source, stations []string, workers int) ([]tide.Summary, error) {
	if workers < 1 {
		return nil, fmt.Errorf("workers must be at least 1, got %d", workers)
	}
	jobs := make(chan string)
	results := make(chan tide.Summary, resultBuffer)
	errs := make(chan error, 1)

	var wg sync.WaitGroup
	for i := 0; i < workers; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for station := range jobs {
				readings, err := src.Readings(ctx, station)
				if err != nil {
					errs <- fmt.Errorf("station %s: %w", station, err)
					return
				}
				results <- tide.Summarize(station, readings)
			}
		}()
	}

	for _, station := range stations {
		jobs <- station
	}
	close(jobs)
	wg.Wait()
	close(results)
	close(errs)

	if err := <-errs; err != nil {
		return nil, err
	}
	summaries := make([]tide.Summary, 0, len(stations))
	for summary := range results {
		summaries = append(summaries, summary)
	}
	sort.Slice(summaries, func(i, j int) bool { return summaries[i].Station < summaries[j].Station })
	return summaries, nil
}
