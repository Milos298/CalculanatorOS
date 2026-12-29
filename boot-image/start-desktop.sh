#!/bin/sh

log_dir="$HOME/CalculanatorOS_Files"
mkdir -p "$log_dir"
exec >> "$log_dir/boot.log" 2>&1
echo "=== CalculanatorOS desktop startup: $(date -Iseconds) ==="

# startx runs this client in the active text-console session.
openbox-session &
window_manager_pid=$!
python3 "$HOME/CalculanatorOS_Desktop.py"
desktop_status=$?
kill "$window_manager_pid" 2>/dev/null || true
wait "$window_manager_pid" 2>/dev/null || true
exit "$desktop_status"
