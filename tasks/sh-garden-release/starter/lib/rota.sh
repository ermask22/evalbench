# Watering rota and printable templates.

DAYS=(monday tuesday wednesday thursday friday saturday sunday)
TEMPLATES_DIR="$GARDEN_HOME/share/garden/templates"

is_day() {
  local day
  for day in "${DAYS[@]}"; do
    [ "$day" = "$1" ] && return 0
  done
  return 1
}

watering_rota() {
  local day=$1
  if ! is_day "$day"; then
    echo "garden: unknown day '$day'" >&2
    return 2
  fi
  ROTA_DAY=$day
  ROTA_FOUND=0
  each_plot rota_line
  if [ "$ROTA_FOUND" -eq 0 ]; then
    echo "nobody waters on $day"
  fi
}

rota_line() {
  case ",$4," in
    *",$ROTA_DAY,"*)
      echo "$1  $2 ($3)"
      ROTA_FOUND=1
      ;;
  esac
}

print_template() {
  local file="$TEMPLATES_DIR/$1.txt"
  if [ ! -f "$file" ]; then
    echo "garden: no template '$1'; available:" >&2
    ls "$TEMPLATES_DIR" | sed 's/\.txt$//; s/^/  /' >&2
    return 1
  fi
  cat "$file"
}
