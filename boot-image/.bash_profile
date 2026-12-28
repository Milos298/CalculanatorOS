# Start the graphical desktop on the first console.
if [[ "$(tty 2>/dev/null)" == "/dev/tty1" ]] && [[ -z "${DISPLAY:-}" ]] && [[ -f "$HOME/CalculanatorOS_Desktop.py" ]]; then
    startx /usr/local/bin/calculanatoros-desktop -- :0
fi
