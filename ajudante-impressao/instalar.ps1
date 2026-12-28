# Prepara um computador do caixa: impressora de fechamento e ligação entre o PC 1 (com O Moinho) e os outros (PC 2 a PC 9).
# Rode pelo Instalar.bat da pasta principal (pede permissão de administrador). O mesmo pacote serve em todos.
# Pode ser rodado de novo para trocar a impressora, o modo, o IP ou o código. Não mexe na impressora de verdade nem no Gourmet.
$ErrorActionPreference = 'Stop'
$virtual = 'Fechamento O Moinho'
$porta = 9177
$portaRede = 9178
$regra = 'O Moinho - fechamentos do outro caixa'
$nomePorta = "OMOINHO_$porta"
$programa = Join-Path $env:ProgramFiles 'O Moinho Fechamentos'
$pasta = Join-Path $env:SystemDrive '\Fechamentos O Moinho'
$atalho = Join-Path ([Environment]::GetFolderPath('CommonStartup')) 'O Moinho - fechamentos.lnk'
$atalhoPasta = Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Fechamentos de caixa.lnk'
$config = Join-Path $pasta 'config.txt'
$antes = @{}
if (Test-Path $config) {
    foreach ($linha in [IO.File]::ReadAllLines($config)) {
        $i = $linha.IndexOf('=')
        if ($i -gt 0) { $antes[$linha.Substring(0, $i)] = $linha.Substring($i + 1) }
    }
}

function Read-Escolha([string]$Pergunta, [int]$Maximo, [int]$Padrao) {
    while ($true) {
        $r = Read-Host "$Pergunta [Enter = $Padrao]"
        if ($r -eq '') { return $Padrao }
        $n = 0
        if ([int]::TryParse($r, [ref]$n) -and $n -ge 1 -and $n -le $Maximo) { return $n }
        Write-Host "Digite um numero de 1 a $Maximo."
    }
}

function New-Codigo {
    $letras = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'          # sem I, O, 0 e 1, que se confundem
    $b = New-Object byte[] 8
    $sorteio = [Security.Cryptography.RandomNumberGenerator]::Create()
    $sorteio.GetBytes($b)
    $c = -join ($b | ForEach-Object { $letras[$_ % 32] })
    return $c.Substring(0, 4) + '-' + $c.Substring(4)
}

function Read-Texto([string]$Pergunta, [string]$Padrao, [string]$Regra, [string]$Erro) {
    while ($true) {
        $dica = if ($Padrao) { " [Enter = $Padrao]" } else { '' }
        $r = (Read-Host "$Pergunta$dica").Trim()
        if ($r -eq '') { $r = $Padrao }
        if ($r -match $Regra) { return $r }
        Write-Host $Erro
    }
}

$passo = 'começar'
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

try {
    if (-not $admin) {
        throw 'o Windows não deu permissão de administrador. Clique com o botão direito no Instalar.bat, "Executar como administrador", e use uma conta administradora deste computador.'
    }
    if (-not (Get-Command Add-Printer -ErrorAction SilentlyContinue)) {
        throw 'Este Windows não tem os comandos de impressora (precisa do Windows 8 ou mais novo).'
    }
    Write-Host "`nO Moinho - fechamentos de caixa`n" -ForegroundColor Green

    # 0. qual computador é este
    Write-Host '  1. Principal (PC 1): tem O Moinho e recebe os fechamentos dos outros'
    Write-Host '  2. Outro caixa: só fecha caixa e envia para o principal'
    $padrao = if ($antes['papel'] -eq 'caixa') { 2 } else { 1 }
    $pc = Read-Escolha "`nQual é este computador?" 2 $padrao
    $papel = @('principal', 'caixa')[$pc - 1]
    if ($pc -eq 2) {
        $padrao = if ($antes['papel'] -eq 'caixa' -and $antes['pc'] -match '^PC ([2-9])$') { $Matches[1] } else { '2' }
        $pc = [int](Read-Texto 'Número deste caixa, de 2 a 9 (cada computador tem o seu)' $padrao '^[2-9]$' 'Digite um número de 2 a 9.')
    }
    Write-Host ''

    $passo = 'ver as impressoras'
    # 1. impressora de verdade
    $impressoras = @(Get-Printer | Where-Object { $_.Name -ne $virtual -and $_.PortName -ne $nomePorta } | Sort-Object Name)
    if ($impressoras.Count -eq 0 -and $pc -ne 1) { throw 'Nenhuma impressora instalada neste computador.' }
    # sugestão: a da última vez; senão, uma térmica pelo nome; senão, a padrão do Windows
    $doWindows = (Get-CimInstance Win32_Printer -Filter 'Default=TRUE' | Select-Object -First 1).Name
    $sugestao = @($impressoras | Where-Object { $_.Name -eq $antes['impressora'] }) +
        @($impressoras | Where-Object { $_.Name -match 'elgin|epson tm|tm-t|bematech|mp-\d|daruma|sweda|tanca|t[eé]rmica|thermal|\bpos|80 ?mm|58 ?mm' }) +
        @($impressoras | Where-Object { $_.Name -eq $doWindows }) | Select-Object -First 1
    $padrao = 1
    for ($i = 0; $i -lt $impressoras.Count; $i++) {
        if ($sugestao -and $impressoras[$i].Name -eq $sugestao.Name) { $padrao = $i + 1 }
        Write-Host ("  {0}. {1}   ({2}, porta {3})" -f ($i + 1), $impressoras[$i].Name, $impressoras[$i].DriverName, $impressoras[$i].PortName)
    }
    $opcoes = $impressoras.Count
    if ($pc -eq 1) {                                     # o principal pode ficar num escritório, sem caixa
        $opcoes++
        Write-Host "  $opcoes. Nenhuma: este computador não fecha caixa, só recebe"
        if ($antes['papel'] -eq 'principal' -and -not $antes['impressora']) { $padrao = $opcoes }
    }
    $escolha = Read-Escolha "`nEm qual impressora o fechamento DESTE computador deve sair no papel?" $opcoes $padrao
    $real = if ($escolha -le $impressoras.Count) { $impressoras[$escolha - 1] } else { $null }

    # 2. modo
    $modo = 'igual'
    if ($real) {
        Write-Host "`n  1. Igual ao papel de hoje (tente este primeiro)"
        Write-Host '  2. Modo texto (use se O Moinho disser que a impressão veio como desenho)'
        $modo = @('igual', 'texto')[(Read-Escolha "`nModo" 2 $(if ($antes['modo'] -eq 'texto') { 2 } else { 1 })) - 1]
    }

    # 2b. ligação entre os computadores
    $codigo = $antes['codigo']
    $servidor = ''
    if ($pc -eq 1) {
        if (-not $codigo -or $antes['papel'] -ne 'principal') { $codigo = New-Codigo }
    } else {
        if ($antes['papel'] -ne 'caixa') { $codigo = '' }
        Write-Host "`nLigação com o PC 1 (o instalador do PC 1 mostra estes dois dados no fim):"
        $servidor = Read-Texto 'IP do PC 1' $antes['servidor'] '^[A-Za-z0-9][A-Za-z0-9.\-]{0,62}$' 'Digite o IP do PC 1, por exemplo 192.168.0.10.'
        $codigo = Read-Texto 'Código de ligação' $codigo '^\s*[A-Za-z0-9]{4}[\s\-]?[A-Za-z0-9]{4}\s*$' 'O código tem 8 letras e números, por exemplo ABCD-2345.'
    }

    $passo = 'criar as pastas do programa'
    # 3. programa, compilado aqui com o que já vem no Windows
    Write-Host "`nPreparando o programa..."
    $csc = @("$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $csc) { throw 'Falta o .NET Framework 4 neste Windows.' }
    New-Item -ItemType Directory -Force $programa, $pasta | Out-Null
    $exe = Join-Path $programa 'AjudanteImpressao.exe'
    Get-Process AjudanteImpressao -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } | Stop-Process -Force
    Start-Sleep -Milliseconds 500
    $passo = 'preparar o programa (o antivírus pode ter bloqueado)'
    & $csc /nologo /codepage:65001 /target:winexe /optimize "/out:$exe" /r:System.Windows.Forms.dll /r:System.Drawing.dll (Join-Path $PSScriptRoot 'AjudanteImpressao.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível preparar o programa.' }

    $passo = 'liberar a pasta dos fechamentos'
    # 4. pasta dos fechamentos: quem usa o computador pode gravar nela (S-1-5-32-545 = Usuários)
    & icacls $pasta /grant '*S-1-5-32-545:(OI)(CI)M' /Q | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível liberar a pasta dos fechamentos.' }
    $utf8 = New-Object Text.UTF8Encoding($false)
    [IO.File]::WriteAllLines($config, [string[]]@("impressora=$($real.Name)", "porta=$porta", "modo=$modo", "destino=$($antes['destino'])",
        "papel=$papel", "pc=PC $pc", "servidor=$servidor", "codigo=$codigo", "porta_rede=$portaRede"), $utf8)
    [IO.File]::WriteAllText((Join-Path $programa 'local.txt'), $pasta, $utf8)

    $passo = 'liberar a porta no firewall'
    # 4b. só o PC 1 recebe: uma porta, só para este programa e só para a rede local
    Get-NetFirewallRule -DisplayName $regra -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    if ($pc -eq 1) {
        New-NetFirewallRule -DisplayName $regra -Direction Inbound -Action Allow -Protocol TCP -LocalPort $portaRede `
            -RemoteAddress LocalSubnet -Program $exe -Profile Any | Out-Null
    }

    $passo = 'criar os atalhos'
    # 5. abre junto com o Windows; na Área de Trabalho, um atalho para a pasta
    $shell = New-Object -ComObject WScript.Shell
    $s = $shell.CreateShortcut($atalhoPasta)
    $s.TargetPath = $pasta
    $s.Save()
    $s = $shell.CreateShortcut($atalho)
    $s.TargetPath = $exe
    $s.WorkingDirectory = $programa
    $s.Save()
    $passo = 'abrir o ajudante'
    Start-Process explorer.exe "`"$atalho`""             # pelo Explorer, para abrir sem ser administrador

    $passo = 'criar a porta da impressora'
    # 6. impressora virtual, que entrega o trabalho ao ajudante
    if ($real) {
        Write-Host 'Criando a impressora...'
        if (-not (Get-PrinterPort -Name $nomePorta -ErrorAction SilentlyContinue)) {
            Add-PrinterPort -Name $nomePorta -PrinterHostAddress '127.0.0.1' -PortNumber $porta
        }
        $driver = $real.DriverName
        if ($modo -eq 'texto') {
            $driver = 'Generic / Text Only'
            if (-not (Get-PrinterDriver -Name $driver -ErrorAction SilentlyContinue)) { Add-PrinterDriver -Name $driver }
        }
        $passo = 'criar a impressora "Fechamento O Moinho"'
        if (Get-Printer -Name $virtual -ErrorAction SilentlyContinue) { Set-Printer -Name $virtual -DriverName $driver -PortName $nomePorta }
        else { Add-Printer -Name $virtual -DriverName $driver -PortName $nomePorta }
        if ($modo -eq 'igual') {
            try {
                $ajustes = (Get-PrintConfiguration -PrinterName $real.Name).PrintTicketXML
                Set-PrintConfiguration -PrinterName $virtual -PrintTicketXml $ajustes
            } catch { Write-Host 'Aviso: confira o tamanho do papel e o corte nas preferências da impressora nova.' -ForegroundColor Yellow }
        }
    } elseif (Get-Printer -Name $virtual -ErrorAction SilentlyContinue) { Remove-Printer -Name $virtual }

    $passo = 'testar a ligação'
    # 7. confere a ligação
    if ($pc -ne 1) {
        while ($true) {
            Write-Host "`nTestando a ligação com o PC 1..."
            $t = Start-Process $exe -ArgumentList "`"$config`"", '--testar-ligacao' -Wait -PassThru
            if ($t.ExitCode -eq 0) { Write-Host 'Ligação funcionando.' -ForegroundColor Green; break }
            if ($t.ExitCode -eq 3) { Write-Host 'O PC 1 respondeu, mas o código está errado. Rode este instalador de novo com o código certo.' -ForegroundColor Yellow }
            else { Write-Host "Não consegui falar com o PC 1 ($servidor). Veja se ele já foi instalado, está ligado e na mesma rede." -ForegroundColor Yellow }
            if ((Read-Host 'Testar de novo? (S/N)') -notmatch '^[sS]') {
                Write-Host 'Tudo bem: os fechamentos ficam guardados aqui e vão sozinhos quando a ligação funcionar.'
                break
            }
        }
    }

    Write-Host "`nPronto!" -ForegroundColor Green
    if ($pc -eq 1) {
        $ips = @(Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | ForEach-Object { $_.IPv4Address.IPAddress })
        Write-Host "`nAnote para instalar nos outros caixas:" -ForegroundColor Cyan
        Write-Host "   IP do PC 1:         $($ips -join ' ou ')"
        Write-Host "   Código de ligação:  $codigo`n"
    }
    if ($real) {
        Write-Host "No Gourmet, escolha a impressora '$virtual' SÓ para o relatório de fechamento de caixa."
        Write-Host "O papel continua saindo em '$($real.Name)' e a cópia fica em '$pasta' (atalho na Área de Trabalho)."
        Write-Host 'Teste agora: ícone azul perto do relógio, botão direito, "Imprimir um teste".'
    } else { Write-Host "Os fechamentos dos outros caixas chegam em '$pasta' (atalho na Área de Trabalho)." }
} catch {
    Write-Host "`nNão deu certo: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Parou em: $passo (linha $($_.InvocationInfo.ScriptLineNumber))" -ForegroundColor Yellow
    Write-Host 'Mande uma foto desta tela.'
}
Read-Host "`nEnter para fechar" | Out-Null
