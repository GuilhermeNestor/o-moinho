# Consulta SOMENTE LEITURA (distribuicao DF-e), um lote por execucao. Nao emite, nao cancela, nao manifesta. Windows PowerShell 5.1.
param([string]$NsuInicial,[switch]$CoordenadoComRMS)
$ErrorActionPreference='Stop'
if (-not $CoordenadoComRMS) { throw 'Confirme primeiro com o RMS quem consulta distNSU e qual o ultimo NSU. Execute depois com -CoordenadoComRMS.' }
$base=if ($env:MOINHO_DADOS) {$env:MOINHO_DADOS} else {Join-Path (Split-Path $PSScriptRoot -Parent) 'dados'}
$inbox=Join-Path $base 'sefaz'
$raw=Join-Path $base 'respostas-sefaz'
New-Item -ItemType Directory -Force -Path $inbox,$raw | Out-Null
$cfgPath=Join-Path $base 'config.json'
$cfg=if (Test-Path $cfgPath) {Get-Content -Raw -Encoding UTF8 -LiteralPath $cfgPath | ConvertFrom-Json} else {$null}
$cnpj=if ($cfg -and $cfg.cnpj) {([string]$cfg.cnpj -replace '[^0-9A-Za-z]','').ToUpper()} else {throw 'Preencha o CNPJ em dados\config.json'}
$uf=if ($cfg -and $cfg.uf_codigo) {[string]$cfg.uf_codigo} else {'41'}
$thumb=if ($cfg -and $cfg.certificado_impressao_digital) {([string]$cfg.certificado_impressao_digital -replace '\s','').ToUpper()} else {throw 'Preencha certificado_impressao_digital em dados\config.json'}
if ($cnpj -notmatch '^[0-9A-Z]{12}[0-9]{2}$' -or $uf -notmatch '^\d{2}$' -or $thumb -notmatch '^[0-9A-F]{40}$') {throw 'dados/config.json com CNPJ, uf_codigo ou certificado invalido.'}
$statePath=Join-Path $base 'sefaz-state.json'
$lock=[System.IO.File]::Open((Join-Path $base 'sefaz.lock'),[System.IO.FileMode]::OpenOrCreate,[System.IO.FileAccess]::ReadWrite,[System.IO.FileShare]::None)
function Save-State($obj) {
    $tmp="$statePath.tmp"
    $obj | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath $tmp
    if (Test-Path $statePath) { [System.IO.File]::Replace($tmp,$statePath,($statePath + ".bak")) } else { Move-Item -LiteralPath $tmp -Destination $statePath }
}
try {
    $keyStatePath=Join-Path $base 'sefaz-key-state.json'
    if (Test-Path $keyStatePath) {
        $keyState=Get-Content -Raw -LiteralPath $keyStatePath | ConvertFrom-Json
        if ([datetimeoffset]::Parse($keyState.blockUntil) -gt [datetimeoffset]::UtcNow) {throw "Consulta por chave pausada ate $($keyState.blockUntil)."}
    }
    if (Test-Path $statePath) {
        $state=Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
        if ([datetimeoffset]::Parse($state.notBefore) -gt [datetimeoffset]::UtcNow) { throw "Aguarde ate $($state.notBefore). Nao repita consultas antes desse horario." }
        if ($state.review -eq $true) { throw 'Resposta anterior exige revisao manual. Leia dados/respostas-sefaz e confirme o NSU com o RMS antes de alterar o estado.' }
        if ($NsuInicial) { throw 'Ja existe estado salvo. Nao reinicialize o NSU.' }
        $nsu=[string]$state.nsu
    } else {
        if ($NsuInicial -notmatch '^\d{1,15}$') { throw 'Informe -NsuInicial com o ultimo NSU confirmado pelo RMS (0 somente se confirmado que e o primeiro acesso).' }
        $nsu=$NsuInicial.PadLeft(15,'0')
    }
    $cert=Get-Item ("Cert:\CurrentUser\My\$thumb")
    if (-not $cert.HasPrivateKey -or $cert.NotBefore -gt (Get-Date) -or $cert.NotAfter -lt (Get-Date)) { throw 'Certificado indisponivel ou fora da validade.' }
    $chain=New-Object System.Security.Cryptography.X509Certificates.X509Chain
    $chain.ChainPolicy.RevocationMode=[System.Security.Cryptography.X509Certificates.X509RevocationMode]::Online
    $chain.ChainPolicy.UrlRetrievalTimeout=[timespan]::FromSeconds(25)
    if (-not $chain.Build($cert)) { throw ('Cadeia ou revogacao nao validada: '+(($chain.ChainStatus | ForEach-Object {$_.StatusInformation}) -join '; ')) }
    [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
    $state=@{nsu=$nsu;notBefore=[datetimeoffset]::UtcNow.AddMinutes(65).ToString('o');review=$true}
    Save-State $state
    $soap=@"
<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:soap12="http://www.w3.org/2003/05/soap-envelope"><soap12:Body><nfeDistDFeInteresse xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe"><nfeDadosMsg><distDFeInt xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.01"><tpAmb>1</tpAmb><cUFAutor>$uf</cUFAutor><CNPJ>$cnpj</CNPJ><distNSU><ultNSU>$nsu</ultNSU></distNSU></distDFeInt></nfeDadosMsg></nfeDistDFeInteresse></soap12:Body></soap12:Envelope>
"@
    $response=Invoke-WebRequest -UseBasicParsing -Method Post -Uri 'https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx' -Certificate $cert -ContentType 'application/soap+xml; charset=utf-8; action="http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe/nfeDistDFeInteresse"' -Body ([Text.Encoding]::UTF8.GetBytes($soap)) -TimeoutSec 90
    $stamp=[datetime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff')
    $response.Content | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $raw "$stamp.xml")
    [xml]$xml=$response.Content
    $ret=$xml.SelectSingleNode('//*[local-name()="retDistDFeInt"]')
    if (-not $ret) { throw 'Resposta SOAP inesperada. Consulte o XML salvo antes de tentar novamente.' }
    $status=$ret.SelectSingleNode('*[local-name()="cStat"]').InnerText
    $reason=$ret.SelectSingleNode('*[local-name()="xMotivo"]').InnerText
    Write-Host "SEFAZ: $status - $reason"
    if ($status -notin @('137','138')) { throw 'Consulta nao concluida. Estado bloqueado para revisao, inclusive se consumo indevido 656.' }
    $last=$ret.SelectSingleNode('*[local-name()="ultNSU"]').InnerText
    $max=$ret.SelectSingleNode('*[local-name()="maxNSU"]').InnerText
    if ($last -notmatch '^\d{15}$' -or $max -notmatch '^\d{15}$') { throw 'NSU inesperado. Revise a resposta salva.' }
    $count=0
    foreach ($doc in $ret.SelectNodes('.//*[local-name()="docZip"]')) {
        $dn=$doc.GetAttribute('NSU'); if ($dn -notmatch '^\d{15}$') {throw 'NSU do documento invalido'}
        $ms=[IO.MemoryStream]::new([Convert]::FromBase64String($doc.InnerText))
        $gz=[IO.Compression.GZipStream]::new($ms,[IO.Compression.CompressionMode]::Decompress)
        $target=Join-Path $inbox "$dn.xml"; $tmp="$target.tmp"
        try { $out=[IO.File]::Create($tmp); try {$gz.CopyTo($out)} finally {$out.Dispose()} } finally {$gz.Dispose();$ms.Dispose()}
        if (Test-Path $target) {if ((Get-FileHash $target).Hash -ne (Get-FileHash $tmp).Hash) {throw 'Conflito de XML para o mesmo NSU'};Remove-Item $tmp} else {Move-Item $tmp $target}
        $count++
    }
    $wait=if ($status -eq '137' -or $last -eq $max) {65} else {0}
    Save-State @{nsu=$last;notBefore=[datetimeoffset]::UtcNow.AddMinutes($wait).ToString('o');review=$false}
    Write-Host "Documentos salvos: $count. Ultimo NSU: $last / $max."
    Write-Host 'Abra o programa > Lancar despesa > Importar do coletor SEFAZ.'
    if ($wait -gt 0) {Write-Host 'Nao consulte novamente durante 65 minutos.'} else {Write-Host 'Ainda ha documentos. Execute novamente sem -NsuInicial, desde que nao exista outro coletor concorrente.'}
} finally { $lock.Dispose() }
