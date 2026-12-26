# Writes one Sim Hours or model key to .env. It is never shown and never sent anywhere.
#   save-key.ps1 -Signing                 the signing secret of an https endpoint (whsec_...)
#   save-key.ps1 -Model                   an Anthropic API key (sk-ant-...)
#   save-key.ps1 -Model -From other.env   the same, copied from MODEL_API_KEY or ANTHROPIC_API_KEY in that file
#   save-key.ps1 -Url https://...         a relay key (swrelay.v1....) and its address
param([string]$File = (Join-Path $PSScriptRoot '.env'), [string]$Key, [string]$Url, [string]$From, [switch]$Model, [switch]$Signing)
function Stop-Unsaved($why) { Write-Host "NOT saved: $why"; exit 1 }
$name, $label, $start = if ($Model) { 'ANTHROPIC_API_KEY', 'Anthropic API key', 'sk-ant-' } elseif ($Signing) { 'SIMHOURS_SIGNING_SECRET', 'signing secret', 'whsec_' } else { 'SIMHOURS_RELAY_KEY', 'relay key', 'swrelay.v1.' }
if ($From) {
    $line = [IO.File]::ReadAllLines($From) | Where-Object { $_ -match '^(MODEL_API_KEY|ANTHROPIC_API_KEY)=.' } | Select-Object -First 1
    if ($line) { $Key = $line.Substring($line.IndexOf('=') + 1) } else { Stop-Unsaved 'that file holds no model key' }
}
if (-not $Key) {
    $s = Read-Host "Paste the $label (it stays hidden), then press Enter" -AsSecureString
    $Key = [Net.NetworkCredential]::new('', $s).Password
}
$Key = $Key.Trim().Trim('"', "'") -replace '^(Authorization:\s*)?Bearer\s+', ''
if (-not $Key.StartsWith($start)) { Stop-Unsaved "the $label must start with $start" }
$new = @{ $name = $Key }
if ($name -eq 'SIMHOURS_RELAY_KEY') {
    if (-not $Url) { $Url = Read-Host 'Paste the relay address, then press Enter' }
    $Url = $Url.Trim().Trim('"')
    if ($Url -notmatch '^https://.+/api/mcp/relay/?$') { Stop-Unsaved 'the address must start with https:// and end with /api/mcp/relay' }
    $new['SIMHOURS_RELAY_URL'] = $Url
}
$lines = [IO.File]::ReadAllLines($File) | ForEach-Object { $k = $_.Split('=')[0]; if ($new.ContainsKey($k)) { "$k=$($new[$k])" } else { $_ } }
[IO.File]::WriteAllLines($File, [string[]]$lines)
Write-Host 'Saved.'
