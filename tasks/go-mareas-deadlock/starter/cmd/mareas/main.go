// Command mareas prints the day's high and low water for every tide gauge.
package main

import (
	"context"
	"flag"
	"fmt"
	"io"
	"os"
	"text/tabwriter"
	"time"

	"mareas/internal/collect"
	"mareas/internal/tide"
)

func main() {
	os.Exit(run(os.Args[1:], os.Stdout, os.Stderr))
}

func run(args []string, stdout, stderr io.Writer) int {
	flags := flag.NewFlagSet("mareas", flag.ContinueOnError)
	flags.SetOutput(stderr)
	dir := flags.String("data", "data", "directory with one <STATION>.csv per gauge")
	workers := flags.Int("workers", 4, "stations read at the same time")
	timeout := flags.Duration("timeout", time.Minute, "give up after this long")
	if err := flags.Parse(args); err != nil {
		return 2
	}

	src := collect.DirSource{Dir: *dir}
	stations, err := src.Stations()
	if err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}
	ctx, cancel := context.WithTimeout(context.Background(), *timeout)
	defer cancel()
	summaries, err := collect.Collect(ctx, src, stations, *workers)
	writeReport(stdout, summaries)
	if err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}
	return 0
}

func writeReport(w io.Writer, summaries []tide.Summary) {
	table := tabwriter.NewWriter(w, 0, 0, 2, ' ', tabwriter.AlignRight)
	fmt.Fprintln(table, "STATION\tREADINGS\tHIGH\tAT\tLOW\tAT\tRANGE\t")
	for _, s := range summaries {
		fmt.Fprintf(table, "%s\t%d\t%d cm\t%s\t%d cm\t%s\t%d cm\t\n",
			s.Station, s.Readings, s.High.LevelCm, s.High.At.Format("15:04"),
			s.Low.LevelCm, s.Low.At.Format("15:04"), s.RangeCm())
	}
	table.Flush()
}
