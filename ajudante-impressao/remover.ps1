# Remove o ajudante de impressão e a impressora virtual. Os fechamentos já guardados ficam na pasta.
$ErrorActionPreference = 'Continue'
$programa = Join-Path $env:ProgramFiles 'O Moinho Fechamentos'
$exe = Join-Path $programa 'AjudanteImpressao.exe'
Write-Host "Antes de continuar, volte o fechamento do Gourmet para a impressora de verdade.`n"
if ((Read-Host 'Remover o ajudante? (S/N)') -match '^[sS]') {
    if (Get-Printer -Name 'Fechamento O Moinho' -ErrorAction SilentlyContinue) { Remove-Printer -Name 'Fechamento O Moinho' }
    if (Get-PrinterPort -Name 'OMOINHO_9177' -ErrorAction SilentlyContinue) { Remove-PrinterPort -Name 'OMOINHO_9177' }
    Get-NetFirewallRule -DisplayName 'O Moinho - fechamentos do outro caixa' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Get-Process AjudanteImpressao -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } | Stop-Process -Force
    Start-Sleep -Milliseconds 500
    foreach ($arquivo in $exe, (Join-Path $programa 'local.txt'),
        (Join-Path ([Environment]::GetFolderPath('CommonStartup')) 'O Moinho - fechamentos.lnk'),
        (Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Fechamentos de caixa.lnk')) {
        if (Test-Path $arquivo) { Remove-Item $arquivo }
    }
    if ((Test-Path $programa) -and -not (Get-ChildItem $programa)) { Remove-Item $programa }
    Write-Host "Removido. Os fechamentos continuam em $env:SystemDrive\Fechamentos O Moinho."
}
Read-Host "`nEnter para fechar" | Out-Null
