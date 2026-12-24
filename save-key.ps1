# Asks for the Sim Hours relay key and address and writes them to .env. Nothing is shown or sent anywhere.
# With -Model it asks for the Anthropic API key instead.
param([string]$File = (Join-Path $PSScriptRoot '.env'), [string]$Key, [string]$Url, [switch]$Model)
if (-not $Key) {
    $s = Read-Host "Paste the $(if ($Model) { 'Anthropic API' } else { 'relay' }) key (it stays hidden), then press Enter" -AsSecureString
    $Key = [Net.NetworkCredential]::new('', $s).Password
}
if ($Model) {
    $Key = $Key.Trim().Trim('"')
    if ($Key -notlike 'sk-ant-*') { Write-Host 'NOT saved: the key must start with sk-ant-'; exit 1 }
    $lines = [IO.File]::ReadAllLines($File) | ForEach-Object { if ($_ -like 'ANTHROPIC_API_KEY=*') { "ANTHROPIC_API_KEY=$Key" } else { $_ } }
    [IO.File]::WriteAllLines($File, [string[]]$lines)
    Write-Host 'Saved.'
    exit 0
}
if (-not $Url) { $Url = Read-Host 'Paste the relay address, then press Enter' }
$Key = $Key.Trim().Trim('"') -replace '^(Authorization:\s*)?Bearer\s+', ''
$Url = $Url.Trim().Trim('"')
if ($Key -notlike 'swrelay.v1.*') { Write-Host 'NOT saved: the key must start with swrelay.v1.'; exit 1 }
if ($Url -notmatch '^https://.+/api/mcp/relay/?$') { Write-Host 'NOT saved: the address must start with https:// and end with /api/mcp/relay'; exit 1 }
$lines = [IO.File]::ReadAllLines($File) | ForEach-Object {
    if ($_ -like 'SIMHOURS_RELAY_KEY=*') { "SIMHOURS_RELAY_KEY=$Key" } elseif ($_ -like 'SIMHOURS_RELAY_URL=*') { "SIMHOURS_RELAY_URL=$Url" } else { $_ }
}
[IO.File]::WriteAllLines($File, [string[]]$lines)
Write-Host 'Saved.'
