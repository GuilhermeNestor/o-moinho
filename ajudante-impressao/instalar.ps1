# Instala o ajudante de impressão no computador do Gourmet. Rode pelo Instalar.bat (pede permissão de administrador).
# Pode ser rodado de novo para trocar a impressora ou o modo. Não mexe na impressora de verdade nem no Gourmet.
$ErrorActionPreference = 'Stop'
$virtual = 'Fechamento O Moinho'
$porta = 9177
$nomePorta = "OMOINHO_$porta"
$programa = Join-Path $env:ProgramFiles 'O Moinho Fechamentos'
$pasta = Join-Path $env:SystemDrive '\Fechamentos O Moinho'
$atalho = Join-Path ([Environment]::GetFolderPath('CommonStartup')) 'O Moinho - fechamentos.lnk'

function Read-Escolha([string]$Pergunta, [int]$Maximo, [int]$Padrao) {
    while ($true) {
        $r = Read-Host "$Pergunta [Enter = $Padrao]"
        if ($r -eq '') { return $Padrao }
        $n = 0
        if ([int]::TryParse($r, [ref]$n) -and $n -ge 1 -and $n -le $Maximo) { return $n }
        Write-Host "Digite um numero de 1 a $Maximo."
    }
}

try {
    if (-not (Get-Command Add-Printer -ErrorAction SilentlyContinue)) {
        throw 'Este Windows não tem os comandos de impressora (precisa do Windows 8 ou mais novo).'
    }
    Write-Host "`nAjudante de impressão do O Moinho`n" -ForegroundColor Green

    # 1. impressora de verdade
    $impressoras = @(Get-Printer | Where-Object { $_.Name -ne $virtual -and $_.PortName -ne $nomePorta } | Sort-Object Name)
    if ($impressoras.Count -eq 0) { throw 'Nenhuma impressora instalada neste computador.' }
    $padrao = 1
    for ($i = 0; $i -lt $impressoras.Count; $i++) {
        if ($impressoras[$i].Name -match 'elgin|i8') { $padrao = $i + 1 }
        Write-Host ("  {0}. {1}   ({2}, porta {3})" -f ($i + 1), $impressoras[$i].Name, $impressoras[$i].DriverName, $impressoras[$i].PortName)
    }
    $real = $impressoras[(Read-Escolha "`nEm qual impressora o fechamento deve sair no papel?" $impressoras.Count $padrao) - 1]

    # 2. modo
    Write-Host "`n  1. Igual ao papel de hoje (tente este primeiro)"
    Write-Host '  2. Modo texto (use se O Moinho disser que a impressão veio como desenho)'
    $modo = @('igual', 'texto')[(Read-Escolha "`nModo" 2 1) - 1]

    # 3. programa, compilado aqui com o que já vem no Windows
    Write-Host "`nPreparando o programa..."
    $csc = @("$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $csc) { throw 'Falta o .NET Framework 4 neste Windows.' }
    New-Item -ItemType Directory -Force $programa, $pasta | Out-Null
    $exe = Join-Path $programa 'AjudanteImpressao.exe'
    Get-Process AjudanteImpressao -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } | Stop-Process -Force
    Start-Sleep -Milliseconds 500
    & $csc /nologo /codepage:65001 /target:winexe /optimize "/out:$exe" /r:System.Windows.Forms.dll /r:System.Drawing.dll (Join-Path $PSScriptRoot 'AjudanteImpressao.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível preparar o programa.' }

    # 4. pasta dos fechamentos: quem usa o computador pode gravar nela (S-1-5-32-545 = Usuários)
    & icacls $pasta /grant '*S-1-5-32-545:(OI)(CI)M' /Q | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível liberar a pasta dos fechamentos.' }
    $utf8 = New-Object Text.UTF8Encoding($false)
    $config = Join-Path $pasta 'config.txt'
    $destino = ''
    if (Test-Path $config) {
        $destino = [IO.File]::ReadAllLines($config) | Where-Object { $_ -like 'destino=*' } | Select-Object -First 1 | ForEach-Object { $_.Substring(8) }
    }
    [IO.File]::WriteAllLines($config, [string[]]@("impressora=$($real.Name)", "porta=$porta", "modo=$modo", "destino=$destino"), $utf8)
    [IO.File]::WriteAllText((Join-Path $programa 'local.txt'), $pasta, $utf8)

    # 5. abre junto com o Windows
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($atalho)
    $s.TargetPath = $exe
    $s.WorkingDirectory = $programa
    $s.Save()
    Start-Process explorer.exe "`"$atalho`""             # pelo Explorer, para abrir sem ser administrador

    # 6. impressora virtual, que entrega o trabalho ao ajudante
    Write-Host 'Criando a impressora...'
    if (-not (Get-PrinterPort -Name $nomePorta -ErrorAction SilentlyContinue)) {
        Add-PrinterPort -Name $nomePorta -PrinterHostAddress '127.0.0.1' -PortNumber $porta
    }
    $driver = $real.DriverName
    if ($modo -eq 'texto') {
        $driver = 'Generic / Text Only'
        if (-not (Get-PrinterDriver -Name $driver -ErrorAction SilentlyContinue)) { Add-PrinterDriver -Name $driver }
    }
    if (Get-Printer -Name $virtual -ErrorAction SilentlyContinue) { Set-Printer -Name $virtual -DriverName $driver -PortName $nomePorta }
    else { Add-Printer -Name $virtual -DriverName $driver -PortName $nomePorta }
    if ($modo -eq 'igual') {
        try {
            $ajustes = (Get-PrintConfiguration -PrinterName $real.Name).PrintTicketXML
            Set-PrintConfiguration -PrinterName $virtual -PrintTicketXml $ajustes
        } catch { Write-Host 'Aviso: confira o tamanho do papel e o corte nas preferências da impressora nova.' -ForegroundColor Yellow }
    }

    Write-Host "`nPronto!" -ForegroundColor Green
    Write-Host "No Gourmet, escolha a impressora '$virtual' SÓ para o relatório de fechamento de caixa."
    Write-Host "O papel continua saindo em '$($real.Name)' e a cópia fica em '$pasta'."
    Write-Host 'Teste agora: ícone azul perto do relógio, botão direito, "Imprimir um teste".'
} catch {
    Write-Host "`nNão deu certo: $($_.Exception.Message)" -ForegroundColor Red
}
Read-Host "`nEnter para fechar" | Out-Null
