$ErrorActionPreference = 'Stop'
$linuxRoot = (& wsl.exe -d Debian -- wslpath -a $PSScriptRoot).Trim()
if ($LASTEXITCODE -ne 0 -or -not $linuxRoot) {
    throw 'Could not resolve the project path in Debian WSL.'
}
& wsl.exe -d Debian -u root -- bash "$linuxRoot/build-wsl.sh"
exit $LASTEXITCODE
