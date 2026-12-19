# Consulta pontual, SOMENTE LEITURA (distribuicao DF-e). Nao emite, nao cancela, nao manifesta. Windows PowerShell 5.1.
param([Parameter(Mandatory=$true)][string]$Chave)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
$Chave=$Chave.ToUpper()
if ($Chave -cnotmatch '^[0-9]{6}[A-Z0-9]{12}[0-9]{26}$' -or $Chave.Substring(20,2) -ne '55') {throw 'Chave de NF-e modelo 55 invalida.'}
$sum=0; $weight=2
for ($i=42;$i -ge 0;$i--) {$sum+=([int][char]$Chave[$i]-48)*$weight; $weight++; if($weight -gt 9){$weight=2}}
$dv=11-($sum%11); if($dv -ge 10){$dv=0}; if($dv -ne [int]::Parse($Chave.Substring(43,1))){throw 'Digito verificador invalido.'}
$base=if ($env:MOINHO_DADOS) {$env:MOINHO_DADOS} else {Join-Path (Split-Path $PSScriptRoot -Parent) 'dados'}; $raw=Join-Path $base 'respostas-sefaz'
New-Item -ItemType Directory -Force -Path $raw | Out-Null
$cfgPath=Join-Path $base 'config.json'
$cfg=if (Test-Path $cfgPath) {Get-Content -Raw -Encoding UTF8 -LiteralPath $cfgPath | ConvertFrom-Json} else {$null}
$cnpj=if ($cfg -and $cfg.cnpj) {([string]$cfg.cnpj -replace '[^0-9A-Za-z]','').ToUpper()} else {throw 'Preencha o CNPJ em dados\config.json'}
$uf=if ($cfg -and $cfg.uf_codigo) {[string]$cfg.uf_codigo} else {'41'}
$thumb=if ($cfg -and $cfg.certificado_impressao_digital) {([string]$cfg.certificado_impressao_digital -replace '\s','').ToUpper()} else {throw 'Preencha certificado_impressao_digital em dados\config.json'}
if ($cnpj -notmatch '^[0-9A-Z]{12}[0-9]{2}$' -or $uf -notmatch '^\d{2}$' -or $thumb -notmatch '^[0-9A-F]{40}$') {throw 'dados/config.json com CNPJ, uf_codigo ou certificado invalido.'}
$statePath=Join-Path $base 'sefaz-key-state.json'
$batchPath=Join-Path $base 'sefaz-state.json'
$lock=[IO.File]::Open((Join-Path $base 'sefaz.lock'),[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
function Save-State($state) {
    $tmp="$statePath.tmp"
    $state | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -LiteralPath $tmp
    if (Test-Path $statePath) {[IO.File]::Replace($tmp,$statePath,($statePath + ".bak"))} else {Move-Item -LiteralPath $tmp -Destination $statePath}
}
try {
    $now=[datetimeoffset]::UtcNow
    if (Test-Path $batchPath) {
        $batch=Get-Content -Raw -LiteralPath $batchPath | ConvertFrom-Json
        if ($batch.review -eq $true) {throw 'Coletor em lote exige revisao. Nao consulte antes de resolver o estado com o RMS.'}
        if ([datetimeoffset]::Parse($batch.notBefore) -gt $now) {throw "Aguarde ate $($batch.notBefore) por seguranca do coletor."}
    }
    $attempts=@()
    if (Test-Path $statePath) {
        $old=Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
        if ([datetimeoffset]::Parse($old.blockUntil) -gt $now) {throw "Consulta pausada ate $($old.blockUntil)."}
        $attempts=@($old.attempts | Where-Object {$_ -and [datetimeoffset]::Parse($_.at) -gt $now.AddMinutes(-65)})
    }
    if ($attempts.Count -ge 10) {throw 'Limite preventivo local de 10 consultas em 65 minutos. Aguarde.'}
    if (@($attempts | Where-Object {$_.key -eq $Chave}).Count -gt 0) {throw 'Esta chave ja foi consultada nos ultimos 65 minutos. Aguarde antes de repetir.'}
    $cert=Get-Item ("Cert:\CurrentUser\My\$thumb")
    if (-not $cert.HasPrivateKey -or $cert.NotBefore -gt (Get-Date) -or $cert.NotAfter -lt (Get-Date)) {throw 'Certificado sem chave privada ou fora da validade.'}
    $chain=New-Object System.Security.Cryptography.X509Certificates.X509Chain
    $chain.ChainPolicy.RevocationMode=[System.Security.Cryptography.X509Certificates.X509RevocationMode]::Online
    $chain.ChainPolicy.UrlRetrievalTimeout=[timespan]::FromSeconds(25)
    if (-not $chain.Build($cert)) {throw ('Cadeia ou revogacao nao validada: '+(($chain.ChainStatus | ForEach-Object {$_.StatusInformation}) -join '; '))}
    [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
    $attempts+=@{key=$Chave;at=[datetimeoffset]::UtcNow.ToString('o')}
    $state=@{attempts=$attempts;blockUntil=[datetimeoffset]::UtcNow.AddMinutes(65).ToString('o')}
    Save-State $state
    $soap=@"
<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:soap12="http://www.w3.org/2003/05/soap-envelope"><soap12:Body><nfeDistDFeInteresse xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe"><nfeDadosMsg><distDFeInt xmlns="http://www.portalfiscal.inf.br/nfe" versao="1.01"><tpAmb>1</tpAmb><cUFAutor>$uf</cUFAutor><CNPJ>$cnpj</CNPJ><consChNFe><chNFe>$Chave</chNFe></consChNFe></distDFeInt></nfeDadosMsg></nfeDistDFeInteresse></soap12:Body></soap12:Envelope>
"@
    # Falha de conexão não pausa a fila: a consulta já está contada na janela de 10 a cada 65 minutos.
    try {
    $response=Invoke-WebRequest -UseBasicParsing -Method Post -Uri 'https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx' -Certificate $cert -ContentType 'application/soap+xml; charset=utf-8; action="http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe/nfeDistDFeInteresse"' -Body ([Text.Encoding]::UTF8.GetBytes($soap)) -TimeoutSec 90
    } catch {$state.blockUntil=[datetimeoffset]::UtcNow.ToString('o'); Save-State $state; throw}
    $stamp=[datetime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff'); $file="chave-$Chave-$stamp.xml"
    $response.Content | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $raw $file)
    [xml]$xml=$response.Content
    $ret=$xml.SelectSingleNode('//*[local-name()="retDistDFeInt"]')
    if (-not $ret) {throw 'Resposta SOAP inesperada. Confira o XML salvo.'}
    $status=$ret.SelectSingleNode('*[local-name()="cStat"]').InnerText
    # Só o erro 656 (consumo indevido, a própria SEFAZ mandou esperar) mantém a pausa de 65 minutos.
    if ($status -ne '656') {$state.blockUntil=[datetimeoffset]::UtcNow.ToString('o'); Save-State $state}
    @{file=$file;status=$status} | ConvertTo-Json -Compress
} finally {$lock.Dispose()}
