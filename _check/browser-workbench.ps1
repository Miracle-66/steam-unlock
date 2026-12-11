$ErrorActionPreference = 'Stop'
$edge = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
$root = $PSScriptRoot
$profile = Join-Path $env:TEMP ('su-desktop-check-' + [guid]::NewGuid().ToString('N'))
$page = ''
New-Item -ItemType Directory -Path $profile | Out-Null
$fixture = Start-Process -FilePath (Get-Command node).Source -ArgumentList (Join-Path $root 'workbench_fixture.cjs') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $profile 'fixture-port.txt')
  for($i=0;$i -lt 40;$i++){$fixturePort=Get-Content -LiteralPath (Join-Path $profile 'fixture-port.txt') -TotalCount 1 -ErrorAction SilentlyContinue;if($fixturePort){break};Start-Sleep -Milliseconds 100}
$uri = [uri] ("http://127.0.0.1:$fixturePort/")
$log = Join-Path $profile 'edge.log'

$process = Start-Process -FilePath $edge -ArgumentList '--headless=new','--disable-gpu','--disable-extensions','--no-first-run','--remote-debugging-port=0',('--user-data-dir="' + $profile + '"'),$uri.AbsoluteUri -WindowStyle Hidden -PassThru -RedirectStandardError $log
$ws = [Net.WebSockets.ClientWebSocket]::new()
$script:number = 0
$script:problems = @()
$script:network = @()
function Send-Cdp($method, $parameters = @{}) {
  $script:number++
  $id = $script:number
  $cts = [Threading.CancellationTokenSource]::new([TimeSpan]::FromSeconds(10))
  try {
    $bytes = [Text.Encoding]::UTF8.GetBytes((@{id=$id; method=$method; params=$parameters} | ConvertTo-Json -Depth 12 -Compress))
    $ws.SendAsync([ArraySegment[byte]]::new($bytes), [Net.WebSockets.WebSocketMessageType]::Text, $true, $cts.Token).GetAwaiter().GetResult() | Out-Null
    $buffer = [byte[]]::new(65536)
    while ($true) {
      $body = [IO.MemoryStream]::new()
      do {
        $chunk = $ws.ReceiveAsync([ArraySegment[byte]]::new($buffer), $cts.Token).GetAwaiter().GetResult()
        if ($chunk.MessageType -eq [Net.WebSockets.WebSocketMessageType]::Close) { throw "Edge closed during $method" }
        $body.Write($buffer,0,$chunk.Count)
      } until ($chunk.EndOfMessage)
      $data = [Text.Encoding]::UTF8.GetString($body.ToArray()) | ConvertFrom-Json -AsHashtable -Depth 60
      $body.Dispose()
      if ($data.method -eq 'Runtime.exceptionThrown') { $script:problems += $data.params }
      if ($data.method -eq 'Network.requestWillBeSent') { $script:network += $data.params.request.url }
      if ($data.id -eq $id) { if ($data.error) { throw "$method : $($data.error.message)" }; return $data.result }
    }
  } finally { $cts.Dispose() }
}
function Eval($expression) { $result = Send-Cdp 'Runtime.evaluate' @{expression=$expression;returnByValue=$true}; if ($result.exceptionDetails) {throw ($result.exceptionDetails | ConvertTo-Json -Depth 6 -Compress)}; return $result.result.value }
function Check($label,$expr) { if (-not (Eval $expr)) { throw "Failed: $label" }; Write-Output "PASS $label" }
function Wait-Ready($expr) { for($i=0;$i -lt 75;$i++) { if(Eval $expr){return};Start-Sleep -Milliseconds 75 }; throw "Not ready: $expr" }
function Click($css) { $q = ConvertTo-Json -InputObject $css -Compress; Eval "document.querySelector($q).click()" | Out-Null }
function Pointer-Click($x,$y) {
  Send-Cdp 'Input.dispatchMouseEvent' @{type='mousePressed';x=$x;y=$y;button='left';buttons=1;clickCount=1} | Out-Null
  Send-Cdp 'Input.dispatchMouseEvent' @{type='mouseReleased';x=$x;y=$y;button='left';buttons=0;clickCount=1} | Out-Null
}
function Press-Escape {
  Send-Cdp 'Input.dispatchKeyEvent' @{type='keyDown';key='Escape';code='Escape';windowsVirtualKeyCode=27} | Out-Null
  Send-Cdp 'Input.dispatchKeyEvent' @{type='keyUp';key='Escape';code='Escape';windowsVirtualKeyCode=27} | Out-Null
}
function Save-Shot($name) { if($env:SU_SHELF){$name=$name.Replace('desktop-','shelf-')}; if($env:SU_DESKTOP_SHOTS) { $r = Send-Cdp 'Page.captureScreenshot' @{format='png';captureBeyondViewport=$false};[IO.File]::WriteAllBytes((Join-Path $root ($name+'.png')),[Convert]::FromBase64String($r.data)) } }
try {
  $file=Join-Path $profile 'DevToolsActivePort'; $endpoint=$null
  for ($i=0; $i -lt 35 -and -not $endpoint; $i++) {
    if(Test-Path -LiteralPath $file){$port=Get-Content -LiteralPath $file -TotalCount 1;try{$endpoint = (Invoke-RestMethod -Uri "http://127.0.0.1:$port/json/list" -NoProxy -TimeoutSec 1 | ForEach-Object {$_} | Where-Object {$_.type -eq 'page' -and $_.url -eq $uri.AbsoluteUri} | Select-Object -First 1).webSocketDebuggerUrl}catch{}}
    if(-not $endpoint){Start-Sleep -Milliseconds 160}
  }
  if(-not $endpoint){throw ('No Edge target: '+(Get-Content -LiteralPath $log -Tail 4))}
  $ws.ConnectAsync([uri]$endpoint,[Threading.CancellationToken]::None).GetAwaiter().GetResult() | Out-Null
  foreach($d in 'Runtime','Page','Network'){ Send-Cdp "$d.enable" | Out-Null }
  Send-Cdp 'Emulation.setDeviceMetricsOverride' @{width=1160;height=760;deviceScaleFactor=1;mobile=$false} | Out-Null
  Send-Cdp 'Page.reload' | Out-Null
  Wait-Ready '!live.loading&&live.health&&library.size===1'; Check 'Real variant renders server records only' '$(''gameList'').textContent.includes("Portal fixture") && !library.has("1145350")'
  Click '[data-game="620"]'; Check 'Real client detail not built from demo snapshot' '$(''inspector'').textContent.includes("Build 777")'; Click '[data-action=manage-workshop]'; Check 'No mock data in real workshop surface' '$(''uManagerBody'').textContent.includes("尚未连接")'; Click '#uManagerClose'; Wait-Ready '!manager'
  Click '[data-action=switch-lua-mode]'; Wait-Ready '$(''uManager'').open&&!model.busy'; Click '[data-manager=save-mode]'; Wait-Ready '!$(''uManager'').open&&!model.busy'; Check 'Lua mode goes through the local API' '$(''inspector'').textContent.includes("自动选择")'; Click '#closeDialog'; Wait-Ready '!model.dialog';
  Click '#uQuick'; Eval '$(''searchGame'').value="105600";$(''globalSearch'').requestSubmit()' | Out-Null; Wait-Ready '!u.search.loading&&u.search.rows.length===1'; Check 'Real result requires selection' '$(''dialogBody'').textContent.includes("Terraria fixture") && !u.search.picked'; Click '[data-action=pick-candidate]'; Click '[data-action=add-selected]'; Wait-Ready '!model.busy&&library.has("105600")'; Check 'Real add job refreshes game list' 'model.dialog.id==="105600"&&library.size===2'; Click '#closeDialog'; Wait-Ready '!model.dialog';
  Click '[data-action=page-settings]'; Check 'Cleanup never runs a demo mutation in real UI' 'document.querySelector("[data-action=client-cleanup]").disabled'; Click '[data-action=client-downgrade]'; Click '[data-action=confirm-client-change]'; Wait-Ready '!model.busy&&model.dialog.done'; Check 'Client downgrade verified from fresh health response' 'unifiedClient.updatesBlocked&&$(''uClientState'').textContent.includes("已禁止")'
  $state=Invoke-RestMethod -Uri ($uri.AbsoluteUri+'test/state') -NoProxy
  if(-not $state.blocked -or -not $state.lua.Contains('-- setManifestid')){throw 'Expected backend fixture state changes did not occur'}
  if($script:problems.Count -or ($script:network | Where-Object {$_ -match '^https?:' -and -not $_.StartsWith($uri.AbsoluteUri)})){throw 'JavaScript error or unexpected network'}
  Write-Output 'PASS HTTP fixture-backed browser workflow'
} finally {$ws.Dispose(); if(-not $process.HasExited){Stop-Process -Id $process.Id -ErrorAction SilentlyContinue}; if(-not $fixture.HasExited){Stop-Process -Id $fixture.Id -ErrorAction SilentlyContinue}}
