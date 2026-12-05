# Plots of the garden, read from share/garden/plots.tsv.
# Columns: id, holder, crop, watering days (comma separated). The first line is a header.

PLOTS_FILE="$GARDEN_HOME/share/garden/plots.tsv"

# each_plot FUNCTION: call FUNCTION id holder crop days for every plot.
each_plot() {
  local callback=$1 id holder crop days
  while IFS=$'\t' read -r id holder crop days; do
    [ "$id" = id ] && continue
    "$callback" "$id" "$holder" "$crop" "$days"
  done < "$PLOTS_FILE"
}

print_plot() {
  printf '%s  %s (%s), waters on %s\n' "$1" "$2" "$3" "${4//,/, }"
}

list_plots() {
  each_plot print_plot
}
