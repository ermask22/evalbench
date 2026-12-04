# mareas

Nightly summary of the tide gauges along the coast. Each gauge uploads one day of
hourly water levels as `data/<STATION>.csv`; the job reads every station concurrently
and prints the day's high and low water per station for the harbour masters.

```
go test ./...
go run ./cmd/mareas -data data -workers 4
```

## Input

```
time,level_cm
2024-03-11T00:00:00Z,88
2024-03-11T01:00:00Z,124
```

Times are RFC 3339 in UTC; levels are integer centimetres above chart datum.

## Packages

- `internal/tide`: parsing readings and summarizing one station's day.
- `internal/collect`: fetching every station with a pool of workers (`Collect`), and
  `DirSource`, which reads the CSV files.
- `cmd/mareas`: the command the nightly job runs. It gives up after `-timeout`.
